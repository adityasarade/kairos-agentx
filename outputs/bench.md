# Kairos offline benchmark

Measured 2026-12-08 UTC on Darwin 27.2.0 arm64 with 10 logical CPUs and Python 3.15.0. Reproduce with `python3 tools/bench.py`.

## Agent latency and throughput

Per-word latency times `Agent.observe`, including any counted search triggered by that word. The catalogue and gate are warm. Throughput includes start, all words and finish. Both throughput runs process the same ordered corpus 3 times with one agent per worker and a shared ambiguity model and gate.

| Dataset | Requests | Words | p50 / p95 / p99 (ms) |
|---|---:|---:|---:|
| dev | 300 | 3,987 | 0.036 / 0.215 / 0.248 |
| synth_A | 600 | 8,002 | 0.035 / 0.215 / 0.248 |
| synth_B | 600 | 8,189 | 0.039 / 0.105 / 0.254 |
| synth_C | 600 | 10,779 | 0.044 / 0.102 / 0.262 |
| synth_D | 300 | 6,654 | 0.054 / 0.120 / 0.283 |
| synth_E | 400 | 7,181 | 0.053 / 0.191 / 0.308 |
| synth_mixed | 300 | 4,049 | 0.039 / 0.127 / 0.255 |
| **All** | **3,100** | **48,841** | **0.042 / 0.135 / 0.266** |

- **Single worker (one CPU-bound thread, no CPU pinning)** — 15,725 words/s.
- **4 threads** — 16,433 words/s.
- **Benchmark process peak RSS** — 43.9 MiB with datasets, agents and samples in memory. Scale workers are separate processes.
- **Standalone agent peak RSS** — 32.9 MiB median across the five cold runs.
- **Cold start** — median 90.4 ms across five fresh processes (123.0, 105.3, 84.9, 88.5, 90.4 ms). Timing includes interpreter startup, imports, model and gate setup, search-index warmup and one three-word request. The filesystem cache was warm.

## Catalogue scale

Each size runs in a fresh process. Seed 19 cycles through the kit catalogue, resamples colours and brands within each category, preserves sizes, and jitters prices by up to ₹250. Build time includes generating attributes in memory. RSS is the process high-water mark at build end. RSS increase is the change from the high-water mark after imports and loading the original catalogue.

Each query mix contains 100 category hits, 100 hits with all five filters, 100 misses at an impossible price and 100 misses on an absent category. Queries are shuffled. Timing covers the ambiguity count only.

| Rows | Build (s) | Peak RSS (MiB) | RSS increase (MiB) | Query p50 / p95 / p99 (ms) | Price miss p95 (ms) |
|---:|---:|---:|---:|---:|---:|
| 10,000 | 0.007 | 32.2 | 1.4 | 0.076 / 0.100 / 0.108 | 0.104 |
| 100,000 | 0.063 | 43.3 | 12.6 | 0.746 / 1.052 / 1.330 | 1.319 |
| 1,000,000 | 0.616 | 156.3 | 125.8 | 4.894 / 10.039 / 10.586 | 10.512 |

The current model keeps a flat list of attribute tuples and sets of distinct values for parsing. Counting stops after ten matches. Sparse hits and misses can scan the whole list, so worst-case query time and row storage grow linearly. A production index could group rows by category, colour, size and brand, keep sorted prices per group, and use binary search for the price ceiling. Postings for the categorical fields would let partial queries examine only relevant groups. The scale measurements cover the current ambiguity model. Product retrieval through the kit's separate counted search is outside this scale test.

## Compute cost model

Assume a 2-vCPU VM at a hypothetical on-demand rate of **$0.025/hour**, and provision for 50% of measured single-worker throughput (7,862 words/s) as a planning allowance for deployment overhead. The host and discount are assumptions, and HTTP throughput and VM performance were outside this run.

For an LLM called once per word, assume 200 input tokens per call (instructions, schema and rolling prefix) at $0.15/M and 30 output tokens at $0.60/M. Prices are illustrative. The measured corpus averaged 15.76 words per shopping request.

| Volume | Kairos VM compute | LLM per word |
|---|---:|---:|
| 1M streamed words | $0.0009 | $48.00 |
| 1M complete shopping requests | $0.0139 | $756.25 |

Kairos formula: words ÷ provisioned words/s ÷ 3,600 × hourly rate. LLM formula: words × token cost per call. The estimates cover active compute or token charges. A VM running 730 hours/month costs $18.25/month at the stated rate. Both estimates exclude external search, storage, load balancers, network and taxes.
