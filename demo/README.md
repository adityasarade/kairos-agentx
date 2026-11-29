# Kairos demo

Run the local, standard-library server from the repo root and open http://localhost:8777.

    python3 demo/server.py [--port 8777]

The demo fits a 1920×1080 or 1280×720 recording viewport. Type a space to send each completed word. Press Enter or **Finish** to send the last word and finalize the request. The microphone uses browser speech recognition in English (India) and shows interim transcripts. Use **Early commit**, **Correction**, or **More samples** to replay a dev request at the selected speed.

**Live search** shows counted catalogue calls and what happened at the end of the request. **Matching products** shows display previews and the exact number of candidates. **Under the hood** can be collapsed. It shows the learned Beta estimate from `gate.json`, the effective risk used by the agent, the commit line, and parser flags.

Place optional category-and-colour photos in `demo/assets/products/`. Use lowercase names with spaces replaced by hyphens, such as `running-shoes__black.jpg`. Missing files use a tinted placeholder.

To update the optional development set results strip, generate the dev log from the repo root.

    python3 starter_kit/evaluate.py --agent agent.py --log outputs/dev_results.jsonl

## Endpoints

- `POST /api/run` with `{"text": "..."}` returns per-word events and the final result. Pass `"partial": true` to omit finalization.
- `POST /api/live` accepts the same fields and a client-generated `session` token. Send the whole prefix with `"partial": true` as it grows. The server feeds new words into the current run and rebuilds the run if the prefix is edited. Omit `partial` to finish and release the session.
- Run responses include `search_trace` for calls to the counted catalogue tool and `finish_check` for how finalization handled the commit. Each event adds the gate and parser details for that word.
- `GET /api/samples` returns the curated dev requests.
- `GET /api/stats` returns the dev results summary, or an empty object when no log is available.
