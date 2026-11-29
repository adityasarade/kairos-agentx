# Kairos: an anticipatory shopping agent that knows when to act

**Challenge 1: Anticipatory Commerce** · Rezolve AI × Techfest IIT Bombay 2026–27

**Idea.** A good salesperson walks to the shelf before the shopper finishes. The hard part is timing, not parsing:
showing the wrong product costs more than showing the right one late. Kairos treats every word as a decision, asking
whether a commit now is worth its risk.

**How it works.** Three stages run per word, in 0.08 ms on a laptop CPU.
1. **Incremental parser.** It reads category, colour, size, brand and budget from the words so far. It handles English
   and Hinglish ("kaala", "das number", "saadhe teen hazaar"), number words ("forty five hundred", "1.1k", "₹2,000/-")
   and synonyms ("floaters", "joggers"). The latest mention of a filter wins, which resolves corrections and "or rather".
   Values still being spoken ("under two…") are marked *open*.
2. **Ambiguity model.** It counts how many catalogue items the confirmed filters still allow. It holds attribute tuples
   only and no product IDs, so products come only from counted searches.
3. **Commit gate.** Key insight: once the words pin exactly one item, a late constraint can only confirm it. Only an
   unspoken correction or a half-said number can make a commit wrong. A calibrated risk table estimates P(wrong) from
   what the prefix looks like: how fresh the last value is, whether a correction was heard, and whether the last word
   usually opens one ("I | mean"). Kairos commits only when P(wrong) is below λ × the expected share of the request still
   to come, which is the score's own trade-off. Hard rule: never commit while a correction is mid-air.

**Searches.** Early searches use the kit's catalogue search, are counted, and are re-checked against the full request
before the answer is final; a configurable cap limits wasted searches.

**Results** (dev.jsonl, official evaluate.py):

| | Score | Accuracy | Wrong commits | Earliness (best 16.3%) | Searches |
|---|---|---|---|---|---|
| Baseline | 20.0 | 0.527 | 0 | 0% | 1.53 |
| **Kairos** | **46.3** | **1.000** | 5 | **13.3%** | **1.02** |

That is 91% of the best achievable dev score. On an independently generated set with deliberately unseen wording, the
baseline falls to 11.1 while Kairos holds 43.2; on two later independent sets Kairos scores 42.4 and 40.5 vs 24.8 and 19.0.

**Innovation.**
- Commit timing as expected-value control with an auditable learned risk table, not a fixed confidence cut-off.
- An "open value" state for speech still in progress.
- Catalogue ambiguity as the safety signal.
- An independent hidden-set generator, so we measure generalisation rather than dev fit.

**Impact.** Faster correct results in voice and chat commerce, trust kept, and native Hinglish for India's shoppers.

**Cost.**
- **Per request:** about 1 ms of CPU and 1.02 searches, with no LLM on the hot path.
- **At 1M requests/day:** under $0.05/day of compute.
- **Comparison:** an LLM-per-word design needs about 13 calls and 100× the latency.

**Build.** Python standard library only: parser, gate fitter, synthetic-set generator, and a live
word-by-word demo with en-IN voice input. Reproduce with `python starter_kit/evaluate.py --agent agent.py`.
