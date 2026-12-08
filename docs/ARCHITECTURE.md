# Kairos: architecture note

**Problem framing.** The score rewards earliness (+0.6 × share of the request still to come) and punishes a wrong commit
(−1.0). So the hard part is *when* to act, not reading filters. Three observations drive the design:
1. **Late constraints can't hurt a correct commit.** If the words so far pin exactly one item, a later filter can only
   narrow to that same item.
2. **Only two things make a commit wrong:** a correction the shopper hasn't voiced yet, and a value still mid-utterance
   ("under two… thousand").
3. **The catalogue's ambiguity decides how early is possible.** "olive Urbanyx size 6 UK" is already unique before the
   category is said.

```
            ┌───────────── per word, 0.08 ms mean / 0.28 ms p95 ─────────────┐
 word ─────►│ Parser      → Reading: field→Mention(value, span, open, weak)  │
            │               + correction markers, late markers               │
            │ Ambiguity   → |{items consistent with CLOSED filters}|          │  price-ordered attribute bitsets,
            │   model        (capped at ten)                                 │  no product IDs
            │ CommitGate  → P(wrong | features)  vs  λ·E[remaining share]    │  gate.json (fitted)
            │ if unique ∧ gate open ∧ no pending correction:                 │
            │     tools.search(filters, k=2)  ──► commit product              │  counted search
            └──────────────────────────────────────────────────────────────────┘
 finish() ─► committed item still fits final filters? keep it (0 searches)
             else search(final filters), relaxing least-reliable first
             category unknown? ──► relax filters; optional semantic-search hook (off in all scored runs)
```

**Parser.** Every word, it re-reads the whole prefix with a longest-match lexicon. It covers 16 categories and ~150
surface forms, including English synonyms, Hinglish (kaala/gulabi/safed, "das number", "tak", "milega") and common
misspellings. Numbers are parsed compositionally across words and digit forms: "forty five hundred", "two thousand five
hundred", "1.1k", "₹2,000/-", "saadhe teen hazaar", "paune do hazaar". Size and price are told apart by cue words
("size/UK/waist/number" vs "under/within/budget/tak/₹") and by magnitude. For each field the last mention wins, which
resolves corrections and "or rather". Negated mentions are ignored. Brand typos are caught by one-edit fuzzy matching.

**Commit gate.** Each prefix gets a discrete feature key built from five things:
- words since the filters last changed (0–3+)
- the last word is a value
- a correction has been heard
- a value is still open
- the prefix ends on a word that often starts a correction or awaits a value ("I", "make", "within", …)

Each key holds Beta-smoothed counts, backed off hierarchically to coarser keys when evidence is thin, of wrong vs right unique states, measured on training requests. Kairos commits
iff `P(wrong) < λ · rem/(t+rem)`. Here `rem` is the mean number of words still to come given how many fields have been
mentioned, and λ is chosen by simulated score on the training sets only. That rule is the score's own trade-off: gain
0.6 × share against a loss of about 1. The model finds that committing on the very word that pins the item is several
times riskier than waiting one more word. One hard rule needs no learning: never commit while a correction marker is
waiting for its replacement value.

**Search economy.** Searches run only when the ambiguity model says the filters are unique: one search finds and commits
the item. Results are cached per filter set. `finish()` reuses the commit when it still fits. Result: 1.02 searches per
request (wasted 0.02), against the baseline's 1.53. `max_searches` caps the count (stretch goal).

**Search.** Every search goes through the kit's `tools.search` and is counted. An optional semantic-search hook
(`kairos/rezolve.py`) exists for out-of-vocabulary categories but is disabled in every reported result; all numbers
here come from the offline agent.

**Robustness evidence.** An independent generator produces hidden-like sets with dev-like wording (Pool A) and
deliberately unseen wording (Pool B). The baseline collapses on B (11.1); Kairos holds at 43.2 with 100% accuracy. Two later independent pools: D 42.4 vs 24.8, E 40.5 vs 19.0 (first untouched runs 36.8 and 29.7).

**Cost and scale.**
- **Per request:** about 1 ms of CPU (13 words × 0.08 ms) and 1.02 catalogue searches, with no LLM call on the hot path.
- **At 1M requests/day:** about 0.6 vCPU-hours/day of parsing, under $0.05/day on a small cloud instance. Search cost
  scales with 1.02 searches/request.
- **Comparison:** an LLM re-reading the prefix every word needs about 13 calls/request, roughly 100× the latency and
  orders of magnitude more cost.
- **Production path:** the gate is a ~90-entry table, so it can be refitted nightly from real logs: shopper corrections
  and abandoned commits become labels.

**Limits and next steps.** Corrections that arrive after the request sounds finished ("…, no, change that to large") are
unpredictable from the prefix. They account for every wrong commit on dev, so the gate trades them off rather than
avoiding them. The next step is an LLM-distilled lexicon: offline paraphrase mining that grows the vocabulary without putting a model
on the hot path.
