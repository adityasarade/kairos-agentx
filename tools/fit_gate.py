"""Fit the commit gate's risk table on training requests, choose the threshold, report held-out.

    python tools/fit_gate.py --train data/synthetic/synth_A.jsonl --eval starter_kit/dev.jsonl [--save]

For every word of every training request where the closed filters pin exactly one catalogue item,
record the gate features and whether that item is the target. The table is Beta-smoothed counts
per feature key. Threshold selection uses the training set only. With a positive score
slack, prefer fewer wrong commits among thresholds within that many score points of the best.
"""
import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "starter_kit"))

import evaluate  # noqa: E402
from kairos.agent import Agent, matches  # noqa: E402
from kairos.policy import CommitGate, features, key_of  # noqa: E402
from search import load_catalogue  # noqa: E402

CAT = {p["product_id"]: p for p in load_catalogue()}


def load(paths):
    out = []
    for p in paths:
        out += [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]
    return out


def collect(requests):
    probe = Agent(evaluate.Tools(), gate=CommitGate(threshold=-1))
    table, rem = {}, {}
    for req in requests:
        target = CAT[req["target"]]
        hist = []
        for t in range(1, len(req["words"]) + 1):
            r = probe.parser.read(req["words"][:t])
            closed = r.values()
            n = probe.model.count(closed)
            f = features(r, closed, hist, n)
            hist.append(closed)
            if n != 1:
                continue
            rem.setdefault(str(min(f["mentioned"], 5)), []).append(len(req["words"]) - t)
            wrong = not matches(target, closed)
            w, tot = table.get(key_of(f), (0, 0))
            table[key_of(f)] = [w + wrong, tot + 1]
    return table, {k: sum(v) / len(v) for k, v in rem.items()}


def score(requests, gate):
    cls = lambda tools: Agent(tools, gate=gate)  # noqa: E731
    results, _ = evaluate.run(cls, requests)
    return evaluate.summarise(results), results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--train", nargs="+", required=True)
    ap.add_argument("--eval", nargs="*", default=[])
    ap.add_argument("--save", action="store_true")
    ap.add_argument("--score-slack", type=float, default=0.0,
                    help="training score points to trade for fewer wrong commits")
    args = ap.parse_args()
    if not math.isfinite(args.score_slack) or args.score_slack < 0:
        ap.error("--score-slack must be finite and nonnegative")

    train = load(args.train)
    table, rem = collect(train)
    print("mean words remaining by fields mentioned:", {k: round(v, 2) for k, v in sorted(rem.items())})
    print("risk table (key: wrong/total):")
    for k, (w, n) in sorted(table.items(), key=lambda kv: -kv[1][1]):
        print(f"  {k:14} {w:4}/{n:<5} {w / n:.3f}")
    trials = []
    for th in (0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.7):
        s, _ = score(train, CommitGate(table, th, remaining=rem))
        print(f"threshold {th:.2f}: train score {s['score']:.2f}  wrong {s['wrong_commits']}  early {s['early_share']:.3f}  acc {s['accuracy']:.3f}")
        trials.append((th, s["score"], s["wrong_commits"]))

    best_score = max(score for _, score, _ in trials)
    eligible = (trial for trial in trials if trial[1] >= best_score - args.score_slack)
    threshold, _, _ = min(eligible, key=lambda trial: (trial[2], -trial[1]))
    gate = CommitGate(table, threshold, remaining=rem)
    print(f"chosen threshold {threshold}")
    for path in args.eval:
        s, res = score(load([path]), gate)
        print(f"HELD-OUT {Path(path).name}: score {s['score']:.2f} acc {s['accuracy']:.3f} wrong {s['wrong_commits']} "
              f"early {s['early_share']:.3f} (oracle {s['oracle_share']}) searches {s['searches']:.2f}")
    if args.save:
        gate.save(meta={"train": [Path(p).name for p in args.train], "n_train": len(train),
                        "score_slack": args.score_slack})
        print("saved", "kairos/gate.json")


if __name__ == "__main__":
    main()
