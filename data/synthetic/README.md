# Anticipatory Commerce synthetic sets

These sets sample the starter catalogue using dev's category frequencies and joint tag and filter-omission rates. Every request has exactly one match in the starter search. Budgets use round rupee amounts that cover the target and stay below the next matching row's price. All synthetic files have distinct request texts, including when compared with dev.

| File | Seed | Wording | Requests | Mean words | Correction | Late constraint | Code-mixed | Plain |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| dev.jsonl | — | Starter dev | 300 | 13.29 | 55 | 50 | 25 | 177 |
| [synth_A.jsonl](synth_A.jsonl) | 1 | A | 600 | 13.34 | 110 | 100 | 50 | 354 |
| [synth_B.jsonl](synth_B.jsonl) | 2 | B | 600 | 13.65 | 110 | 100 | 50 | 354 |
| [synth_C.jsonl](synth_C.jsonl) | 4 | C | 600 | 17.97 | 110 | 100 | 50 | 354 |
| [synth_mixed.jsonl](synth_mixed.jsonl) | 3 | 150 A and 150 B | 300 | 13.50 | 55 | 50 | 25 | 177 |

Each synthetic set has **18.3% corrections, 16.7% late constraints, 8.3% code-mixed requests, and 59.0% plain requests**. Code-mixed tags can overlap the other tags. Brand, size, and budget are omitted in 11.3%, 12.7%, and 21.3% of requests respectively.

Pool A uses dev-style wording such as “can you find me,” “floaters,” “navy blue,” “size nine,” and “make that.” Pool B uses fresh phrases such as “any stock of,” “running trainers,” “UK nine,” “upto 2k,” “dedh hazaar,” and “almost forgot.” It also uses price-first and brand-last requests, distinct Hinglish frames, and occasional “sneekers” and “hodie” typos. The novelty check found 95 distinctive B phrases absent from dev after case and punctuation normalization. Some proposed examples already occur in dev, including “joggers,” “matlab,” and “dhai hazaar,” so those are reserved for A.

## Pool C

Pool C mixes short catalogue queries with conversational Indian English and Hinglish. “Shoes for running” and “sneakers for casual wear” keep the two footwear categories distinct. Occasional typos, lowercase, and missing punctuation reflect casual typing.

- “Pls help me find green-coloured casual-wear sneakers, UK-7 fitting ₹6.5k max, make: Pacevo”
- “zara options dikhana pair of denim jeans to fit a 34 waist, navy for the colour, urbanyx ka hi hona chahiye, do hazaar ke andar”
- “Black-coloured frock, label size: XS, within a 2.7k budget, Loomsy is the brand. Not black — pink”
- “Blue-coloured shoes for running, make: Kudova, UK-9 fitting. Forgot to mention, not above 2250”

**Novelty** — All **474 of 474** distinct phrases emitted in the 600 requests were absent from `dev.jsonl`, `synth_A.jsonl`, and `synth_B.jsonl`. The check matches contiguous whole tokens after folding case and removing punctuation, including digit-grouping commas. It counts rendered phrases with their actual catalogue values.

**Starter baseline** — Score **27.7** with accuracy **0.693**, **1.00** searches per request, and **9.6%** best possible earliness.

```sh
python tools/gen_synthetic.py --n 600 --seed 4 --pool C --out data/synthetic/synth_C.jsonl
python starter_kit/evaluate.py --data data/synthetic/synth_C.jsonl
```

## Earliest word

The [generator](../../tools/gen_synthetic.py) records the 1-based end of each final filter phrase in `text.split()`. At each recorded end it searches using the final filters available so far. The first prefix whose only hit is the target becomes `earliest`. A corrected field enters the search at the end of its replacement phrase. Other unchanged fields can pin down the target before an unrelated correction or late constraint.

Dev appears to count the whole written filter phrase. In `dev-0002`, “size 6 UK” completes at word 7, and in `dev-0020`, “navy blue” completes at word 17. The audit uses dev's gold values and phrase alignments derived from dev text. It reproduced **300/300** offsets with whole phrases and **284/300** when counting “navy blue,” “olive green,” and trailing “UK” earlier.

```sh
python tools/gen_synthetic.py --check-dev
python tools/gen_synthetic.py --n 600 --seed 1 --pool A --out data/synthetic/synth_A.jsonl
python tools/gen_synthetic.py --n 600 --seed 2 --pool B --out data/synthetic/synth_B.jsonl
python tools/gen_synthetic.py --n 300 --seed 3 --pool both --out data/synthetic/synth_mixed.jsonl
```

## Starter baseline

| Set | Score | Accuracy | Searches per request | Best possible earliness |
| --- | ---: | ---: | ---: | ---: |
| Dev | 20.0 | 0.527 | 1.53 | 16.3% |
| A | 22.4 | 0.588 | 1.59 | 16.9% |
| B | 11.1 | 0.305 | 1.56 | 9.4% |
| Mixed | 17.7 | 0.470 | 1.54 | 13.0% |

Output of `python starter_kit/evaluate.py --data data/synthetic/synth_B.jsonl` on Python 3.9.18 follows.

```text
agent               baseline
requests            600   (synth_B.jsonl)
accuracy            0.305
wrong commits       0 in 0 requests
earliness           0.00 words before the end (0.0% of the request, best possible 9.4%)
searches/request    1.56   (wasted 0.56)
latency             0.00 ms/word, p95 0.00 ms
SCORE               11.1

by tag              n    accuracy  wrong  earliness  score
  code_mixed          50    0.200      0      0.0%     6.0
  correction         110    0.282      0      0.0%     9.9
  late_constraint    100    0.300      0      0.0%    11.2
  plain              354    0.331      0      0.0%    12.1
```

## Pool D

[synth_D.jsonl](synth_D.jsonl) contains 300 held-out requests (seed 5) across all 16 catalogue categories. It uses the same tag proportions as Pool C, with 177 plain requests, 55 corrections, 50 late constraints, and 25 Hinglish requests. The Hinglish tag overlaps with four corrections and three late constraints.

- Category aliases include “run-training shoes,” “streetwear trainers,” and “day rucksack.” Colour wording includes “midnight navy,” “ash grey,” and “doodh jaisa safed.”
- Size and budget phrases include “my waist measures 30,” “I take 7 in UK sizing,” “can't stretch past ₹1,200,” and “sawa hazaar se upar nahi jaunga.” Shopping frames include “help me pick out” and “ek option bata dena.”
- Corrections appear inline or at the end, with cues such as “swap that out,” “quick change from my side,” and “yeh wala hatao.” Late constraints use cues such as “before you shortlist,” “filter lagate waqt,” and “rukna zara, ek shart hai.”

The generator checked all 367 distinct rendered phrases against dev and pools A, B, and C as contiguous whole tokens after normalizing case and punctuation. All 300 requests have exactly one catalogue match. The starter baseline scored **24.8** with **62.0% accuracy**.

```sh
python3 tools/gen_synthetic.py --pool D --out data/synthetic/synth_D.jsonl
python3 starter_kit/evaluate.py --agent baseline --data data/synthetic/synth_D.jsonl
```
# Pool E held-out shopping requests

Pool E contains 400 synthetic Indian English and Hinglish requests over the starter catalogue, using seed 6. It follows dev's joint tag mix, category mix, and filter-omission rates, rounded to whole requests. It covers all 16 dev categories. Requests average 17.95 words, compared with 13.29 in dev.

| Slice | Requests | Starter baseline score |
| --- | ---: | ---: |
| Plain | 236 | 20.5 |
| Correction | 73 | 16.9 |
| Late constraint | 67 | 17.5 |
| Code-mixed | 33 | 15.8 |
| All requests | 400 | 19.0 |

The code-mixed slice includes five corrections and four late constraints. Overall baseline accuracy was 0.482, with 1.14 searches per request and 11.8% best possible earliness.

## Wording checks

All 668 distinct rendered phrases and tracked category, colour, and number forms were absent from the 2,700 requests in dev and all five prior synthetic JSONLs (A, B, C, D, and mixed). The audit folds case, removes punctuation and digit-grouping commas, and matches contiguous whole tokens within each request. All 400 normalized request texts are unique and have zero reference matches.

Examples from the pool

- “Summer chappals, only from Urbanyx, the muted olive one, UK10 fit”
- “Casual kicks, in grass green, I take 8UK, only from Loomsy. Just changing this bit: I take 9UK. For regular use”
- “Everyday trainers, the deep navy one, only from Kudova, up to INR 3,800. Nearly left this out, 9UK fit”
- “Aap search karoge zara? Collared shirt, Loomsy ka piece, gehra navy shade mein, fit: L, atharah sau se upar nahin”

## Labels and reproduction

Every row uses dev's schema and has one catalogue match for its gold filters. `earliest` is the 1-based end of the first complete final-filter phrase that makes the target unique. A corrected value becomes available when its replacement phrase ends. The dev audit reproduced all 300 earliest offsets.

Run these commands from the temporary copy or from the repository root with the updated generator in `tools/`.

```sh
python3 tools/gen_synthetic.py --pool E --out synth_E.jsonl
python3 starter_kit/evaluate.py --agent baseline --data synth_E.jsonl
```
