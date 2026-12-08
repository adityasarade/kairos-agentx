# Finals benchmark

Kairos was scored with the vendored evaluator on all eight sets. The before run used the
untouched `finals` agent at `569637a`. Pool F was generated and scored before the first
Kairos edit. D and E are prior held-out proxies. F adds live-typing stress cases and its
baseline logs informed the parser work. Only dev and A were used to fit or cross-validate
the commit gate.

| Set | Requests | Before | After | Change | Wrong commits before → after |
|---|---:|---:|---:|---:|---:|
| dev | 300 | 46.29 | 46.57 | +0.28 | 5 → 5 |
| A | 600 | 45.67 | 45.59 | -0.08 | 13 → 14 |
| B | 600 | 43.21 | 42.76 | -0.45 | 12 → 15 |
| mixed | 300 | 45.02 | 44.60 | -0.42 | 4 → 5 |
| C | 600 | 43.71 | 43.41 | -0.30 | 11 → 14 |
| D | 300 | 42.38 | 42.67 | +0.30 | 7 → 5 |
| E | 400 | 40.51 | 42.68 | +2.17 | 14 → 6 |
| F | 400 | 39.78 | 48.13 | +8.35 | 12 → 12 |

Scores use the official per-request logs and are averaged before rounding.

## Correction requests

| Set | Before | After |
|---|---:|---:|
| dev | 38.02 | 38.02 |
| D | 32.14 | 35.57 |
| E | 23.12 | 35.21 |
| F | 33.19 | 43.80 |

Pool F's baseline had 46 category and 58 colour mismatches in the last-word reports. Final-answer accuracy went from 339/400 to 399/400.

A second 400-request draw from the same generator (seed 48) was evaluated after the
implementation was fixed. It scored 43.0 before and 49.7 after, with final accuracy
rising from 350 to 399 correct results and wrong early commits going from 6 to 8.

## What changed

- Unambiguous one-edit spelling recovery now covers catalogue category, colour, and brand names. A fuzzy value needs a revision cue to replace an exact one.
- Quantity parsing keeps adjacent sizes and prices separate, accepts compact and spoken rupee amounts, and reads UK, waist, and letter sizes in reordered input.
- The parser recognises short English and Hinglish repair cues, repeated revisions, and trailing prompts for a constraint. The gate waits while a prompt or correction is unresolved and checks open filters before an early commit.
- Known infeasible filters block early commits. At finish the search relaxes the fewest fields it can, preserving the parsed category and using counted searches for products.
- Empty, non-string, and unusually large inputs can reach a final answer. Streams longer than 128 words switch to finish-time parsing for the remainder.

Early decisions are based on the received prefix. A correction or impossible filter that arrives after an earlier commit can still make that commit wrong.

## Reproduce

Pool F contains 400 requests across all 16 categories. It starts with the catalogue CSV
and computes the unique target and earliest complete final-filter prefix independently
of Kairos. It includes 139 correction, 86 late-constraint, and 110 code-mixed requests
(tags can overlap). Seed 47 reproduced the checked-in JSONL byte for byte, and no
normalized request text matched dev or the earlier pools.

```sh
python3 tools/gen_jury.py
python3 tools/fit_gate.py --train starter_kit/dev.jsonl data/synthetic/synth_A.jsonl --score-slack 0.20 --save
python3 starter_kit/evaluate.py --agent agent.py --data data/synthetic/synth_F.jsonl --log outputs/finals_bench/after-F.jsonl
python3 -m unittest
git diff --exit-code finals -- starter_kit/
```

The [benchmark logs](finals_bench/) contain the official before and after summaries,
per-request JSONL logs, and the [gate fit](finals_bench/gate-fit.txt).
