"""Fit and evaluate the commit gate.

    python tools/fit_gate.py --train starter_kit/dev.jsonl data/synthetic/synth_A.jsonl --save
    python tools/fit_gate.py --train starter_kit/dev.jsonl --cross-fit

Risk counts come from prefixes with a unique candidate and no pending correction.
The threshold is selected out of fold on the supplied training requests, then the
risk counts and remaining-length estimates are refitted on all training requests.
"""
import argparse
import json
import math
import sys
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "starter_kit"))

import evaluate  # noqa: E402
from kairos.agent import Agent, matches  # noqa: E402
from kairos.policy import CommitGate, features, learnable, risk_keys  # noqa: E402
from search import load_catalogue  # noqa: E402

CAT = {p["product_id"]: p for p in load_catalogue()}
THRESHOLDS = (0.06, 0.08, 0.10, 0.12, 0.14, 0.16, 0.18, 0.20, 0.22, 0.24,
              0.26, 0.28, 0.30, 0.35, 0.40, 0.50, 0.60)
BACKOFF_STRENGTH = 15


def load(paths):
    out = []
    for path in paths:
        with open(path, encoding="utf-8") as fh:
            out.extend(json.loads(line) for line in fh if line.strip())
    return out


def fit(requests):
    probe = Agent(evaluate.Tools(), gate=CommitGate(threshold=-1))
    table, rem, fractions = {}, {}, {}
    for req in requests:
        target = CAT[req["target"]]
        words = req["words"]
        history = []
        for t in range(1, len(words) + 1):
            reading = probe.parser.read(words[:t])
            closed = reading.values()
            n = probe.model.count_for_commit(reading, closed)
            f = features(reading, closed, history, n, probe.model.size_optional)
            history.append(closed)
            if not learnable(f):
                continue
            key = str(min(f["mentioned"], 5))
            remaining = len(words) - t
            rem.setdefault(key, []).append(remaining)
            fractions.setdefault(key, []).append(remaining / len(words))
            wrong = not matches(target, closed)
            for key in risk_keys(f):
                w, total = table.get(key, (0, 0))
                table[key] = [w + wrong, total + 1]
    return CommitGate(table, remaining={k: mean(v) for k, v in rem.items()},
                      backoff_strength=BACKOFF_STRENGTH,
                      remaining_fractions={k: mean(v) for k, v in fractions.items()})


def run(requests, gate):
    results, _ = evaluate.run(lambda tools: Agent(tools, gate=gate), requests)
    return results


def select_threshold(folds, score_slack, verbose=False):
    gates = [fit(fold) for fold in folds]
    trials = []
    for threshold in THRESHOLDS:
        results = []
        for gate, validation in zip(gates, reversed(folds)):
            gate.threshold = threshold
            results.extend(run(validation, gate))
        s = evaluate.summarise(results)
        if verbose:
            print(f"threshold {threshold:.2f}: CV score {s['score']:.2f}  wrong {s['wrong_commits']}"
                  f"  early {s['early_share']:.3f}  acc {s['accuracy']:.3f}", flush=True)
        trials.append((threshold, s["score"], s["wrong_commits"]))

    best_score = max(score for _, score, _ in trials)
    within_slack = (trial for trial in trials if trial[1] >= best_score - score_slack)
    threshold, _, _ = min(within_slack, key=lambda trial: (trial[2], -trial[1], trial[0]))
    return threshold


def report(label, results):
    s = evaluate.summarise(results)
    print(f"{label}: score {s['score']:.2f} acc {s['accuracy']:.3f} wrong {s['wrong_commits']} "
          f"early {s['early_share']:.3%} searches {s['searches']:.3f}", flush=True)


def cross_fit(requests, score_slack):
    half = len(requests) // 2
    halves = (requests[:half], requests[half:])
    all_results = []
    for i, validation in enumerate(halves):
        train = halves[1 - i]
        gate = fit(train)
        gate.threshold = select_threshold((train[::2], train[1::2]), score_slack)
        results = run(validation, gate)
        report(f"half {i + 1} (threshold {gate.threshold:.2f})", results)
        all_results.extend(results)
    report("combined out of fold", all_results)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", nargs="+", required=True)
    ap.add_argument("--eval", nargs="*", default=[])
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--cross-fit", action="store_true", help="score two halves of a single training file")
    ap.add_argument("--score-slack", type=float, default=0.25,
                    help="CV score points to trade for fewer wrong commits")
    args = ap.parse_args()
    if not math.isfinite(args.score_slack) or args.score_slack < 0:
        ap.error("--score-slack must be finite and nonnegative")

    sources = [load([path]) for path in args.train]
    if args.cross_fit:
        if len(sources) != 1 or len(sources[0]) < 4 or args.save or args.eval:
            ap.error("--cross-fit needs one file with at least four requests and runs on its own")
        cross_fit(sources[0], args.score_slack)
        return
    folds = tuple([req for source in sources for req in source[i::2]] for i in (0, 1))
    if not all(folds):
        ap.error("threshold selection needs at least one request per fold")
    threshold = select_threshold(folds, args.score_slack, verbose=True)
    train = [req for source in sources for req in source]
    gate = fit(train)
    gate.threshold = threshold
    print(f"chosen threshold {threshold:.2f}")
    for path in args.eval:
        report(f"HELD-OUT {Path(path).name}", run(load([path]), gate))
    if args.save:
        gate.save(meta={"train": [Path(path).name for path in args.train], "n_train": len(train),
                        "threshold_selection": "two-fold CV, alternating rows within each file",
                        "score_slack": args.score_slack})
        print("saved kairos/gate.json")


if __name__ == "__main__":
    main()
