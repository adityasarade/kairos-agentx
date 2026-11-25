# Anticipatory Commerce synthetic sets

These sets sample the starter catalogue using dev's category frequencies and joint tag and filter-omission rates. Every request has exactly one match in the starter search. Budgets use round rupee amounts that cover the target and stay below the next matching row's price. All three files have distinct request texts, including when compared with dev.

| File | Seed | Wording | Requests | Mean words | Correction | Late constraint | Code-mixed | Plain |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| dev.jsonl | — | Starter dev | 300 | 13.29 | 55 | 50 | 25 | 177 |
| [synth_A.jsonl](synth_A.jsonl) | 1 | A | 600 | 13.34 | 110 | 100 | 50 | 354 |
| [synth_B.jsonl](synth_B.jsonl) | 2 | B | 600 | 13.65 | 110 | 100 | 50 | 354 |
| [synth_mixed.jsonl](synth_mixed.jsonl) | 3 | 150 A and 150 B | 300 | 13.50 | 55 | 50 | 25 | 177 |

Each synthetic set has **18.3% corrections, 16.7% late constraints, 8.3% code-mixed requests, and 59.0% plain requests**. Code-mixed tags can overlap the other tags. Brand, size, and budget are omitted in 11.3%, 12.7%, and 21.3% of requests respectively.

Pool A uses dev-style wording such as “can you find me,” “floaters,” “navy blue,” “size nine,” and “make that.” Pool B uses fresh phrases such as “any stock of,” “running trainers,” “UK nine,” “upto 2k,” “dedh hazaar,” and “almost forgot.” It also uses price-first and brand-last requests, distinct Hinglish frames, and occasional “sneekers” and “hodie” typos. The novelty check found 95 distinctive B phrases absent from dev after case and punctuation normalization. Some proposed examples already occur in dev, including “joggers,” “matlab,” and “dhai hazaar,” so those are reserved for A.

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
