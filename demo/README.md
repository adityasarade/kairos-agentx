# Kairos demo

Local, stdlib-only web demo for the screen recording.

    python demo/server.py [--port 8777]     # then open http://localhost:8777

Optional (enables the results strip): generate the dev log once

    python starter_kit/evaluate.py --agent agent.py --log outputs/dev_results.jsonl

(run from the repo root; the server only reads `outputs/dev_results.jsonl`).

## Endpoints
- `POST /api/run {"text": "..."}` runs a fresh agent word by word; returns per-word events, the final product, searches, words-early, and gold/correct if the text is a dev.jsonl request.
- `GET /api/samples` curated dev requests (plain, correction, late constraint, Hinglish).
- `GET /api/stats` summary of `outputs/dev_results.jsonl`, or `{}`.

## What each panel shows
- **Speaking**: the request arriving one word at a time (speed slider). Red = correction marker, blue = late-constraint marker, orange = the word on which Kairos committed, faded dashed = words that arrive after the answer was already shown.
- **What Kairos understood**: Category / Colour / Size / Brand / Budget. Green = settled, dashed blue = still in progress (e.g. a price mid-number), red struck-through = value that was corrected.
- **Possible products**: catalogue rows still consistent with the settled filters (exact count; bar is log-scaled).
- **P(wrong)**: the commit gate's estimate of being wrong, log scale. The white line is the commit line (threshold x expected remaining share); Kairos commits when it is exactly one product and risk is under the line.
- **COMMITTED card**: word index, words early, the product. For dev samples, a check mark vs the gold target. Footer: final answer, searches used, share of the request saved.
- **Results strip**: accuracy, wrong commits, earliness, score vs the 20.0 baseline (from the dev log).

Mic: uses the browser Web Speech API (Chrome/Edge/Safari, `en-IN`); the button is hidden if unsupported. When speech ends the full transcript is run and animated.
