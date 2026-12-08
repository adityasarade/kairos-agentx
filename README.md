# Kairos — knowing *when* to show the product

**AgentX: The Agentic Commerce Challenge · Challenge 1, Anticipatory Commerce** (Rezolve AI × Techfest IIT Bombay 2026–27)

**Demo video and submission folder:** https://drive.google.com/drive/folders/1KP7bJGWn7ytso10dmoEIzj0-4fwU3n2N

A good salesperson is already walking to the shelf halfway through *"black running shoes, size nine, under two thousand…"*.
Kairos does the same with a request that arrives one word at a time. It reads the shopper's filters from the words so far
and tracks how many catalogue items are still possible. It commits to a product as soon as being wrong costs less than
waiting, and never while a correction is still being spoken.

| `dev.jsonl` (300) | Accuracy | Wrong commits | Earliness (of best possible) | Searches / request | Latency / word | **Score** |
|---|---|---|---|---|---|---|
| Baseline (kit) | 0.527 | 0 | 0.0% (16.3%) | 1.53 | <0.01 ms | **20.0** |
| **Kairos** | **1.000** | 5 | **13.3%** (16.3%) | **1.02** | 0.08 ms (p95 0.28) | **46.3** |

The best possible score on dev is about 49.8 (every answer right, every commit at the oracle word). Kairos gets 93% of it.
Results on held-out sets with wording *not* in dev are under [Evaluation](#evaluation).

```bash
python starter_kit/evaluate.py --agent agent.py                 # score on dev.jsonl, with the baseline
python starter_kit/evaluate.py --agent agent.py --log outputs/dev_results.jsonl
python demo/server.py                                           # live demo at http://localhost:8777
```

Python 3.9+, standard library only, nothing to install. The starter kit in `starter_kit/` is vendored unmodified.

## Jury mode

Run `make demo` and open `http://localhost:8777`. Type any shopping request into **Jury mode**.
Each space sends a completed word. Press **Finish** to send the last word and reveal the starter-kit baseline,
which waits for the full request. To watch the same text word by word, click **Replay** and adjust **Replay speed**.
The comparison shows each product, the word it was selected on, and how many words Kairos saved when its early
pick survives the final check.

**Challenge me** cycles through a double correction, a late constraint, Hinglish, a brand typo, and a no-match request.
When the final request has no exact match on the understood constraints, the demo labels the nearest alternatives
and withholds the final pick. The parser recognizes the catalogue's supported categories and attributes.

## Production

Run `python3 -m kairos.service --port 8080` or `make serve`. Send one word per request in transcript order.
All POST bodies use JSON. Session creation and finish also accept an empty body.

| Endpoint | Result |
|---|---|
| `POST /v1/sessions` | `201` with `session_id` |
| `POST /v1/sessions/{id}/words` | Send `{"word":"headphones"}`. Receive `action` (`wait` or `commit`), `product` (object on commit, otherwise null), `filters`, `p_wrong`, `candidates` (capped at 10), and `latency_ms` |
| `POST /v1/sessions/{id}/finish` | Receive `product_id`, `product`, `words`, and `searches`. Repeating finish returns the cached result |
| `GET /healthz` | Service readiness |
| `GET /metrics` | Prometheus request, early commit and catalogue search counters, plus p50 and p95 for the last 4,096 word decisions |

The service runs offline and logs structured JSON without transcript text. It serializes operations per session
and caps requests at 4 KiB, words at 128 characters, and sessions at 128 words. By default it keeps up to 1,024
sessions in memory and evicts them after 300 idle seconds. Use `--max-sessions` and `--session-ttl` to configure
those limits. Finish uses the agent's catalogue fallback policy. Sessions expire on process restart.
A multi-replica deployment needs session affinity or shared state.

On the local arm64 benchmark, 48,841 words across dev and six synthetic sets measured **0.034 / 0.124 / 0.255 ms**
per word at p50/p95/p99. Throughput was **17,867 words/s** with one worker and **18,814 words/s** with four threads.
The standalone agent's median peak RSS was **33.7 MiB** and median cold start was **134.5 ms**.
At one million catalogue rows, the ambiguity model built in **1.267 s** with **194.2 MiB** process peak RSS
and **0.0086 ms** p95 query latency.
The compute model estimates **$0.0122 per million shopping requests** on the assumed 2-vCPU VM and
**$756.25** for the illustrative LLM-per-word setup. The workload, scale results, and pricing assumptions
are in [the benchmark report](outputs/bench.md).

```bash
docker build -t kairos .
docker run --rm -p 127.0.0.1:8080:8080 -p 127.0.0.1:8777:8777 kairos
```

The container runs the service and demo together. GitHub Actions runs the unittest suite and the official dev
evaluator on Python 3.9 and 3.12. The suite enforces a dev score floor of 45. Run `make test`, `make eval`,
and `make bench` locally.

## How it works

```
word ──► Parser ──► Reading ──► AmbiguityModel ──► CommitGate ──► search (counted) ──► commit
          │  filters + open/closed      │ how many items          │ P(wrong) vs
          │  corrections, late markers  │ still possible?         │ expected gain
          ▼                                                       ▼
        finish(): check the commit against the full request; search again only if it no longer fits;
```

1. **Incremental parser** (`kairos/parser.py`, `kairos/lexicon.py`). Every word, it re-reads the whole prefix (~13 words,
   microseconds). It handles English and Hinglish forms for categories ("floaters", "joggers", "casual trainers"), colours
   ("navy blue", "kaala", "gulabi") and sizes ("double XL", "das number", "32 waist"). Prices can be spelled as
   "forty five hundred", "1.1k", "₹2,000/-", "saadhe teen hazaar" or "paune do hazaar". For each filter the last mention
   wins, which resolves corrections ("black, oops, grey"), "Northweft, or rather Tanaro" and late constraints, while
   negation ("not white") is ignored. A value the shopper may still be saying is marked **open**: "under two…" becomes
   "two thousand", and "extra…" may become "extra large". Brand typos are caught by a one-edit fuzzy match.
2. **Ambiguity model** (`AmbiguityModel` in `kairos/agent.py`). Built from `catalogue.csv` at start-up, it holds only
   attribute tuples `(category, colour, size, brand, price)` and **no product IDs**. It answers one question: how many
   items could the closed filters still mean? The product itself always comes from a counted `tools.search()`, so the
   catalogue is treated as a remote store, as the rules ask.
3. **Commit gate** (`kairos/policy.py`, fitted by `tools/fit_gate.py`). A late constraint can only narrow a unique match
   back to the same product, so it can never make a commit wrong. Only corrections and half-spoken values can. The gate
   reads a few discrete features of the prefix:
   - words since the filters last changed
   - whether the last word *was* a value
   - whether a correction has already been heard
   - open values
   - whether the prefix ends on a word that tends to start a correction ("I | mean", "make | that") or on a cue awaiting its value ("within | Rs. 1500")

   Its calibrated table (Beta-smoothed counts) gives P(wrong). Kairos commits only when
   **P(wrong) < λ × expected remaining share of the request**, which is the score's own trade-off: +0.6 × earliness
   against −1 per wrong commit. Remaining length is learned per number of filters mentioned. **Structural rule:** no
   commit while a correction marker has been heard but its replacement value has not ("…size M. no, ‖ change that to XL").
4. **Finish = check against the full request.** If the committed product still satisfies the final filters, Kairos keeps
   it with no extra search. Otherwise it searches with the final filters and relaxes them least-reliable-first.
   About 1.01 searches per request in total.
5. **Optional semantic-search hook** (`kairos/rezolve.py`). The organisers dropped the Rezolve Labs requirement, so
   this hook is off by default and **every reported number comes from the offline agent**. If `REZOLVE_API_KEY` and
   `REZOLVE_KB_ID` are set, out-of-vocabulary categories fall back to semantic search, counted via `tools.record_search()`.

Stretch goals:
- **Hinglish code-mixed requests**: dev `code_mixed` scores 51.0.
- **Voice demo**: browser speech-to-text (`en-IN`) in `demo/`.
- **Tunable search cap**: `KAIROS_MAX_SEARCHES=1`, or `Agent(tools, max_searches=1)`.

## Evaluation

Dev is not the test set. Submissions are scored on ~300 hidden requests "with some wording you will not find in
dev.jsonl". So we built our own hidden-like sets with an independent generator (`tools/gen_synthetic.py`) that never
sees the agent's code:
- **Pool A**: dev-like wording.
- **Pool B**: deliberately *disjoint* wording, such as "trainers for running", "open-toe sandals", "wrist timepiece",
  "Revising that:", "capped at 5600 rs" and "Zara dekhna … mil sakta hai?".

The gate is fitted on dev + Pool A only.

| Set | n | Baseline | **Kairos** | Accuracy | Wrong commits | Earliness (best possible) | Searches |
|---|---|---|---|---|---|---|---|
| dev (kit) | 300 | 20.0 | **46.3** | 1.000 | 5 | 13.3% (16.3%) | 1.02 |
| synthetic A (dev-like wording) | 600 | 22.4 | **45.7** | 1.000 | 13 | 13.1% (16.9%) | 1.02 |
| synthetic B (unseen wording) | 600 | 11.1 | **43.2** | 1.000 | 12 | 8.8% (9.4%) | 1.02 |
| synthetic mixed | 300 | 17.7 | **45.0** | 1.000 | 4 | 10.6% (13.0%) | 1.01 |
| synthetic C, first untouched run | 600 | 27.7 | 38.5 | 0.943 | 10 | n/a | 1.02 |
| synthetic C after generic fixes (no longer held-out) | 600 | 27.7 | **43.7** | 1.000 | 11 | 9.3% (9.6%) | 1.02 |
| **synthetic D, untouched held-out** | 300 | 24.8 | **36.8** | 0.933 | 9 | 4.6% (9.1%) | 1.12 |
| synthetic D after generic fixes (no longer held-out) | 300 | 24.8 | **42.4** | 1.000 | 7 | 7.9% (9.1%) | 1.03 |
| **synthetic E, first run** (400, wording unseen in dev/A–D) | 400 | 19.0 | 29.7* | 0.740 | 12 | 5.5% (11.8%) | 1.09 |
| synthetic E after generic fixes (no longer held-out) | 400 | 19.0 | **40.5** | 0.980 | 14 | 8.5% (11.8%) | 1.13 |

Kairos can beat "best possible" because the oracle waits for whole phrases ("size 6 UK"), while Kairos commits as soon as
the closed filters pin a single item. Honest caveats:
- The lexicon was written while reading dev, so dev accuracy is optimistic.
- Pool B exposed gaps ("casual trainers", "timepiece", "Revising that:") that we then fixed. Pool B is a *development*
  set for unseen wording, not a clean test set.

- Pools C and D were generated by Codex from a separate prompt, without reading the agent code. **Pool D is the honest
  number for unseen wording: 36.8 vs the baseline's 24.8.** Most of the gap was new category synonyms (category accuracy
  0.84 on D). Generic modifier + head-noun rules ("streetwear trainers" → sneakers) lifted it to 1.00 and the score to 38.4; later gate and parser work brought D to 42.4.
- Pool E (400 requests, generated last) first exposed a **crash** on an unseen number pattern (*29.7 is after fixing
  that crash; the agent now also has a never-crash guard) and sizes typed glued to their unit ("UK8", "34W"). Generic
  fixes for those and for end-of-request correction cues ("Quick edit:", "I got that wrong") took it to 40.5.

Cross-fitted gate on dev halves (fit on one half, score the other): 47.8 and 46.3.

Reproduce: `python tools/fit_gate.py --train starter_kit/dev.jsonl data/synthetic/synth_A.jsonl --eval data/synthetic/synth_B.jsonl --save`.

## Repository

| Path | What |
|---|---|
| `agent.py` | entry point for `evaluate.py` (`class Agent`) |
| `kairos/parser.py`, `kairos/lexicon.py` | incremental filter parser and vocabulary |
| `kairos/agent.py` | agent loop, ambiguity model, finish logic |
| `kairos/policy.py`, `kairos/gate.json` | commit gate features and fitted risk table |
| `kairos/rezolve.py` | optional semantic-search hook (off by default, unused in reported results) |
| `tools/fit_gate.py` | fits the gate, picks λ, reports held-out sets |
| `tools/gen_synthetic.py`, `data/synthetic/` | independent hidden-like request generator and sets |
| `outputs/` | `--log` runs on dev and the synthetic sets |
| `demo/` | live word-by-word demo with voice input |
| `docs/ARCHITECTURE.md` | one-page architecture note |
