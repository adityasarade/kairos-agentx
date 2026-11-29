# Kairos demo

Local, stdlib-only web demo for the screen recording.

    python3 demo/server.py [--port 8777]     # then open http://localhost:8777

Optional (enables the results strip): generate the dev log once

    python starter_kit/evaluate.py --agent agent.py --log outputs/dev_results.jsonl

(run from the repo root; the server only reads `outputs/dev_results.jsonl`).

## Endpoints
- `POST /api/run {"text": "..."}` runs the request word by word and returns the events and final result. Each event includes up to six catalogue previews and the agent's cumulative search count.
- `POST /api/run {"text": "...", "partial": true}` evaluates the current speech transcript without calling the agent's end-of-request logic. The browser sends the full transcript when speech ends.
- `GET /api/samples` curated dev requests (plain, correction, late constraint, Hinglish).
- `GET /api/stats` summary of `outputs/dev_results.jsonl`, or `{}`.

## Recording the demo

Open the page at 1280×720. Press the large mic button, grant microphone access, and speak. The browser's Web Speech API uses `en-IN` and sends interim transcripts as you speak. Press the mic again to end input. Typed requests and the sample buttons replay at the selected speed.

- **Shopper transcript** highlights corrections, late constraints, and the word where Kairos chose a product.
- **Understood filters** shows settled values, values still being spoken, and previous values after corrections.
- **Commit risk** shows the estimated risk and the threshold used when one candidate remains. The bar uses a log scale.
- **Matching products** shows the exact match count and up to six previews. The chosen card shows the commit word and the total word count once available.
- **Reasoning timeline** shows filter changes, hold or commit decisions, and counted searches. Catalogue previews are for display only.
