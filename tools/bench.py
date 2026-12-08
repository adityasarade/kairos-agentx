#!/usr/bin/env python3
"""Measure offline Kairos latency, capacity and catalogue scaling using only the stdlib."""
import argparse
import json
import math
import os
import platform
import random
import resource
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from threading import Barrier
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kairos.agent import Agent, AmbiguityModel, CommitGate, load_catalogue  # noqa: E402
from kairos.service import OfflineSearch  # noqa: E402
from evaluate import Tools  # noqa: E402
from search import search  # noqa: E402

SCALE = (10_000, 100_000, 1_000_000)
QUERY_ROUNDS = 100


def percentiles(values):
    ordered = sorted(values)
    return tuple(ordered[math.ceil(p * len(ordered)) - 1] for p in (0.50, 0.95, 0.99))


def timings(values):
    return " / ".join(f"{value:.3f}" for value in percentiles(values))


def peak_mib():
    # getrusage reports bytes on macOS and KiB on Linux.
    divisor = 1024 ** (2 if sys.platform == "darwin" else 1)
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / divisor


def load_workloads():
    paths = [ROOT / "starter_kit" / "dev.jsonl", *sorted((ROOT / "data/synthetic").glob("*.jsonl"))]
    return {p.stem: [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines()
                     if line.strip()] for p in paths}


def make_agent(model, gate):
    return Agent(Tools(), model=model, gate=gate, rezolve=OfflineSearch())


def play(agent, requests, samples=None):
    words = 0
    for request in requests:
        agent.start(request["id"])
        for word in request["words"]:
            if samples is None:
                agent.observe(word)
            else:
                started = perf_counter()
                agent.observe(word)
                samples.append((perf_counter() - started) * 1000)
        agent.finish()
        words += len(request["words"])
    return words


def throughput(requests, model, gate, workers, repeats):
    words = sum(len(request["words"]) for request in requests) * repeats
    workload = requests * repeats
    agents = [make_agent(model, gate) for _ in range(workers)]
    if workers == 1:
        started = perf_counter()
        processed = play(agents[0], workload)
        elapsed = perf_counter() - started
    else:
        ready = Barrier(workers + 1)

        def worker(index):
            ready.wait()
            return play(agents[index], workload[index::workers])

        with ThreadPoolExecutor(max_workers=workers) as pool:
            jobs = [pool.submit(worker, index) for index in range(workers)]
            started = perf_counter()
            ready.wait()
            processed = sum(job.result() for job in jobs)
            elapsed = perf_counter() - started
    if processed != words:
        raise RuntimeError("incomplete throughput workload")
    return words / elapsed


def cold_worker():
    agent = make_agent(AmbiguityModel(load_catalogue()), CommitGate.load())
    search(k=0)
    play(agent, [{"id": "cold", "words": ["black", "running", "shoes"]}])
    return {"peak_mib": peak_mib()}


def measured_worker(kind, *args):
    started = perf_counter()
    output = subprocess.check_output([sys.executable, str(Path(__file__).resolve()),
                                      "--worker", kind, *map(str, args)], text=True)
    return perf_counter() - started, json.loads(output) if output else None


def generated_rows(seed_rows, count, rng):
    by_category = {}
    for row in seed_rows:
        by_category.setdefault(row["category"], []).append(row)
    for index in range(count):
        original = seed_rows[index % len(seed_rows)]
        variants = by_category[original["category"]]
        yield {
            "category": original["category"],
            "colour": rng.choice(variants)["colour"],
            "size": original["size"],
            "brand": rng.choice(variants)["brand"],
            "price": max(1, original["price"] + rng.randint(-250, 250)),
        }


def scale_worker(count):
    seed_rows = load_catalogue()
    rng = random.Random(19)
    baseline_mib = peak_mib()
    started = perf_counter()
    model = AmbiguityModel(generated_rows(seed_rows, count, rng))
    build_s = perf_counter() - started
    built_mib = peak_mib()
    cases = []
    for row in rng.sample(model.rows, QUERY_ROUNDS):
        category, colour, size, brand, price = row
        full = dict(category=category, colour=colour, size=size, brand=brand)
        cases.extend((
            ("category", {"category": category}),
            ("full_hit", dict(full, max_price=price)),
            ("price_miss", dict(full, max_price=0)),
            ("category_miss", {"category": "__absent__"}),
        ))
    samples = {name: [] for name, _ in cases}
    rng.shuffle(cases)
    for name, filters in cases:
        started = perf_counter()
        hits = model.count(filters)
        samples[name].append((perf_counter() - started) * 1000)
        if bool(hits) != (name in ("category", "full_hit")):
            raise RuntimeError(f"unexpected count for {name}")
    return {
        "build_s": build_s, "peak_mib": built_mib, "delta_mib": built_mib - baseline_mib,
        "mixed_ms": timings([ms for group in samples.values() for ms in group]),
        "miss_p95": percentiles(samples["price_miss"])[1],
    }


def benchmark(args):
    workloads = load_workloads()
    requests = [request for workload in workloads.values() for request in workload]
    word_count = sum(len(request["words"]) for request in requests)
    mean_words = word_count / len(requests)
    cold_runs = [measured_worker("cold") for _ in range(5)]
    cold_times = [elapsed * 1000 for elapsed, _ in cold_runs]
    ready_mib = sorted(result["peak_mib"] for _, result in cold_runs)[2]
    model = AmbiguityModel(load_catalogue())
    gate = CommitGate.load()
    search(k=0)
    agent = make_agent(model, gate)
    latency_rows = []
    aggregate = []
    for name, workload in workloads.items():
        samples = []
        words = play(agent, workload, samples)
        aggregate.extend(samples)
        latency_rows.append(f"| {name} | {len(workload):,} | {words:,} | {timings(samples)} |")
    latency_rows.append(f"| **All** | **{len(requests):,}** | **{word_count:,}** | **{timings(aggregate)}** |")
    single = throughput(requests, model, gate, 1, args.repeats)
    threaded = throughput(requests, model, gate, args.threads, args.repeats)
    benchmark_mib = peak_mib()
    scale_rows = []
    for count in SCALE:
        _, result = measured_worker("scale", count)
        scale_rows.append(f"| {count:,} | {result['build_s']:.3f} | {result['peak_mib']:.1f} | "
                          f"{result['delta_mib']:.1f} | {result['mixed_ms']} | {result['miss_p95']:.3f} |")

    vm_hour = 0.025
    vm_word_rate = single * 0.5
    kairos_word_cost = 1_000_000 / vm_word_rate / 3600 * vm_hour
    input_tokens, output_tokens = 200, 30
    input_price, output_price = 0.15, 0.60
    llm_word_cost = input_tokens * input_price + output_tokens * output_price
    body = [
        "# Kairos offline benchmark",
        "",
        f"Measured {datetime.now(timezone.utc):%Y-%m-%d UTC} on {platform.system()} "
        f"{platform.release()} {platform.machine()} with {os.cpu_count()} logical CPUs "
        f"and Python {platform.python_version()}. Reproduce with `python3 tools/bench.py`.",
        "",
        "## Agent latency and throughput",
        "",
        "Per-word latency times `Agent.observe`, including any counted search triggered by that word. "
        "The catalogue and gate are warm. Throughput includes start, all words and finish. "
        "Both throughput runs process the same ordered corpus "
        f"{args.repeats} times with one agent per worker and a shared ambiguity model and gate.",
        "",
        "| Dataset | Requests | Words | p50 / p95 / p99 (ms) |",
        "|---|---:|---:|---:|",
        *latency_rows,
        "",
        f"- **Single worker (one CPU-bound thread, no CPU pinning)** — {single:,.0f} words/s.",
        f"- **{args.threads} threads** — {threaded:,.0f} words/s.",
        f"- **Benchmark process peak RSS** — {benchmark_mib:.1f} MiB with datasets, agents and samples in memory. Scale workers are separate processes.",
        f"- **Standalone agent peak RSS** — {ready_mib:.1f} MiB median across the five cold runs.",
        f"- **Cold start** — median {sorted(cold_times)[2]:.1f} ms across five fresh processes "
        f"({', '.join(f'{value:.1f}' for value in cold_times)} ms). Timing includes interpreter startup, "
        "imports, model and gate setup, search-index warmup and one three-word request. The filesystem cache was warm.",
        "",
        "## Catalogue scale",
        "",
        "Each size runs in a fresh process. Seed 19 cycles through the kit catalogue, resamples colours and brands "
        "within each category, preserves sizes, and jitters prices by up to ₹250. Build time includes "
        "generating attributes in memory. RSS is the process high-water mark at build end. RSS increase is the "
        "change from the high-water mark after imports and loading the original catalogue.",
        "",
        "Each query mix contains 100 category hits, 100 hits with all five filters, "
        "100 misses at an impossible price and 100 misses on an absent category. Queries are shuffled. "
        "Timing covers the ambiguity count only.",
        "",
        "| Rows | Build (s) | Peak RSS (MiB) | RSS increase (MiB) | Query p50 / p95 / p99 (ms) | Price miss p95 (ms) |",
        "|---:|---:|---:|---:|---:|---:|",
        *scale_rows,
        "",
        "The current model keeps a flat list of attribute tuples and sets of distinct values for parsing. "
        "Counting stops after ten matches. Sparse hits and misses can scan the whole list, so worst-case "
        "query time and row storage grow linearly. A production index could group rows by category, colour, "
        "size and brand, keep sorted prices per group, and use binary search for the price ceiling. "
        "Postings for the categorical fields would let partial queries examine only relevant groups. "
        "The scale measurements cover the current ambiguity model. Product retrieval through the kit's "
        "separate counted search is outside this scale test.",
        "",
        "## Compute cost model",
        "",
        f"Assume a 2-vCPU VM at a hypothetical on-demand rate of **${vm_hour:.3f}/hour**, "
        f"and provision for 50% of measured single-worker throughput ({vm_word_rate:,.0f} words/s) "
        "as a planning allowance for deployment overhead. The host and discount are assumptions, "
        "and HTTP throughput and VM performance were outside this run.",
        "",
        f"For an LLM called once per word, assume {input_tokens} input tokens per call "
        f"(instructions, schema and rolling prefix) at ${input_price:.2f}/M and {output_tokens} output tokens "
        f"at ${output_price:.2f}/M. Prices are illustrative. The measured corpus averaged {mean_words:.2f} words per shopping request.",
        "",
        "| Volume | Kairos VM compute | LLM per word |",
        "|---|---:|---:|",
        f"| 1M streamed words | ${kairos_word_cost:.4f} | ${llm_word_cost:,.2f} |",
        f"| 1M complete shopping requests | ${kairos_word_cost * mean_words:.4f} | ${llm_word_cost * mean_words:,.2f} |",
        "",
        "Kairos formula: words ÷ provisioned words/s ÷ 3,600 × hourly rate. "
        "LLM formula: words × token cost per call. The estimates cover active compute or token charges. "
        f"A VM running 730 hours/month costs ${730 * vm_hour:.2f}/month at the stated rate. "
        "Both estimates exclude external search, storage, load balancers, network and taxes.",
        "",
    ]
    output = ROOT / "outputs" / "bench.md"
    output.write_text("\n".join(body), encoding="utf-8")
    print(f"Wrote {output.relative_to(ROOT)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--worker", choices=("cold", "scale"), help=argparse.SUPPRESS)
    parser.add_argument("rows", nargs="?", type=int, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.threads < 2 or args.repeats < 1:
        parser.error("--threads must be at least 2 and --repeats must be positive")
    if args.worker == "cold":
        print(json.dumps(cold_worker()))
    elif args.worker == "scale":
        print(json.dumps(scale_worker(args.rows)))
    else:
        benchmark(args)


if __name__ == "__main__":
    main()
