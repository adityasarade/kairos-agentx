#!/usr/bin/env python3
"""Kairos demo server (stdlib only). Usage: python demo/server.py [--port 8777]"""
import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "starter_kit"))
from evaluate import Tools  # noqa: E402
from kairos.agent import Agent, matches  # noqa: E402
from search import load_catalogue, search  # noqa: E402

BASELINE = 20.0
SAMPLE_IDS = [  # (dev id, label)
    ("dev-0002", "Plain"),
    ("dev-0004", "Plain, spoken price"),
    ("dev-0082", "Plain"),
    ("dev-0073", "Plain"),
    ("dev-0017", "Waits through a correction"),
    ("dev-0137", "Correction"),
    ("dev-0003", "Correction"),
    ("dev-0231", "Brand correction"),
    ("dev-0043", "Late constraint"),
    ("dev-0123", "Late constraint"),
    ("dev-0103", "Hinglish"),
    ("dev-0193", "Hinglish"),
    ("dev-0144", "Hinglish"),
]


def load_dev():
    out = {}
    with open(ROOT / "starter_kit" / "dev.jsonl", encoding="utf-8") as fh:
        for line in fh:
            d = json.loads(line)
            out[d["id"]] = d
    return out


DEV = load_dev()
BY_TEXT = {" ".join(d["text"].split()): d for d in DEV.values()}
TOOLS = Tools()
AGENT = Agent(TOOLS)  # catalogue + gate loaded once; start() resets per-request state
CATALOGUE = {p["product_id"]: p for p in load_catalogue()}
RUN_LOCK = Lock()
GATE_CHECK = {}
_orig_should_commit = AGENT.gate.should_commit


def _spy(f, p_wrong):
    """Record the commit line (threshold x expected remaining share) the gate compares P(wrong) against."""
    line = AGENT.gate.threshold * AGENT.gate.remaining_share(f)
    passed = _orig_should_commit(f, p_wrong)
    GATE_CHECK.update(commit_line=round(line, 4), gate_risk=p_wrong, gate_line=line,
                      gate_passed=passed)
    return passed


AGENT.gate.should_commit = _spy


def true_count(f):
    """Exact number of catalogue rows consistent with the closed filters (agent's count caps at 10)."""
    cat, col, size, brand, mp = (f.get(k) for k in ("category", "colour", "size", "brand", "max_price"))
    return sum(1 for r in AGENT.model.rows
               if (cat is None or r[0] == cat) and (col is None or r[1] == col)
               and (size is None or r[2].lower() == str(size).lower())
               and (brand is None or r[3] == brand) and (mp is None or r[4] <= mp))


def run_text(text, partial=False):
    # ThreadingHTTPServer may receive a replay and interim transcript at the same time.
    with RUN_LOCK:
        return _run_text(text, partial)


def _run_text(text, partial):
    words = text.split()
    if not words:
        return {"error": "empty request"}
    TOOLS.searches = 0
    AGENT.start("demo")
    events, prev_shown, previews = [], {}, {}
    first_commit = None
    for i, w in enumerate(words, 1):
        GATE_CHECK.clear()
        AGENT.observe(w)
        ev = dict(AGENT.events[-1])
        reading = AGENT.parser.read(words[:i])
        open_f = {k: m.value for k, m in reading.filters.items() if m.open}
        shown = {k: m.value for k, m in reading.filters.items()}
        changes = [{"field": k, "old": prev_shown[k], "new": v}
                   for k, v in shown.items() if k in prev_shown and prev_shown[k] != v]
        ev["commit_line"] = None
        ev.update(GATE_CHECK)
        ev["candidates_capped"] = ev["candidates"]  # agent's own count stops at 10
        filters = ev["filters"]
        key = tuple(sorted(filters.items()))
        if key not in previews:
            # A display-only catalogue preview. Agent searches still go through Tools.
            previews[key] = (true_count(filters), search(filters=filters, k=6))
        ev["candidates"], ev["products"] = previews[key]
        ev["searches"] = TOOLS.searches
        ev["commit_matches"] = AGENT.committed is not None and matches(AGENT.committed, filters)
        ev["open_filters"] = open_f
        ev["shown_filters"] = shown
        ev["changes"] = changes
        ev["correction"] = (i - 1) in reading.corrections
        ev["late"] = (i - 1) in reading.late_markers
        prev_shown = shown
        events.append(ev)
        if ev["action"] == "commit" and first_commit is None:
            first_commit = ev
    final_id = None if partial else AGENT.finish()
    final = CATALOGUE.get(final_id)
    n = len(words)
    committed = AGENT.committed
    early = None
    if first_commit and final_id and committed and committed["product_id"] == final_id:
        # earliness counts from the commit that survives to the end
        t = max(e["t"] for e in events if e["action"] == "commit")
        early = n - t
    res = {
        "text": text, "n": n, "events": events, "final": final, "final_id": final_id,
        "partial": partial,
        "searches": TOOLS.searches, "catalogue_size": len(AGENT.model.rows),
        "commit_t": first_commit["t"] if first_commit else None,
        "words_early": early or 0,
        "early_share": round((early or 0) / n, 3),
        "gold": None,
    }
    d = BY_TEXT.get(" ".join(text.split()))
    if d and not partial:
        g = CATALOGUE.get(d["target"])
        res["gold"] = {"id": d["id"], "target": d["target"], "product": g,
                       "correct": final_id == d["target"], "tags": d.get("tags", [])}
    return res


def samples():
    out = []
    for sid, label in SAMPLE_IDS:
        d = DEV.get(sid)
        if d:
            out.append({"id": sid, "text": d["text"], "tags": d.get("tags") or ["plain"], "label": label})
    return out


def stats():
    p = ROOT / "outputs" / "dev_results.jsonl"
    if not p.exists():
        return {}
    rows = [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    if not rows:
        return {}
    n = len(rows)
    score = 100 * sum(r["score"] for r in rows) / n
    return {"requests": n, "accuracy": sum(1 for r in rows if r["correct"]) / n,
            "wrong_commits": sum(r["wrong_commits"] for r in rows),
            "early_share": sum(r["early_share"] for r in rows) / n,
            "searches_avg": sum(r["searches"] for r in rows) / n,
            "score": score, "baseline": BASELINE}


class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        b = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        try:
            self.end_headers()
            self.wfile.write(b)
        except (BrokenPipeError, ConnectionResetError):
            pass  # Replay or speech input can supersede an in-flight request.

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            self._send(200, (ROOT / "demo" / "index.html").read_bytes(), "text/html")
        elif path == "/api/samples":
            self._send(200, samples())
        elif path == "/api/stats":
            self._send(200, stats())
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):
        if self.path.split("?")[0] != "/api/run":
            return self._send(404, {"error": "not found"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            result = run_text(str(body.get("text", "")), partial=body.get("partial") is True)
        except (ValueError, AttributeError) as e:
            return self._send(400, {"error": str(e)})
        except Exception as e:  # keep the demo alive
            return self._send(500, {"error": str(e)})
        self._send(200, result)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8777)
    a = ap.parse_args()
    print(f"Kairos demo on http://localhost:{a.port}")
    ThreadingHTTPServer(("127.0.0.1", a.port), H).serve_forever()
