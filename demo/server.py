#!/usr/bin/env python3
"""Kairos demo server (stdlib only). Usage: python demo/server.py [--port 8777]"""
import argparse
import json
import mimetypes
import re
import sys
from collections import OrderedDict
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from time import perf_counter
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "starter_kit"))
from evaluate import BaselineAgent, Tools  # noqa: E402
from kairos.agent import Agent, matches  # noqa: E402
from kairos.policy import CommitGate, key_of  # noqa: E402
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
    ("dev-0013", "Plain · Navy running shoes"),
    ("dev-0006", "Late colour · Blue headphones"),
    ("dev-0200", "Hinglish · Beige sneakers"),
    ("dev-0041", "Size correction · Yellow tee"),
]
CHALLENGES = [
    {"label": "Double correction", "text": "I'm looking for yellow size M, no, size L, make that XXL tee not more than seven hundred"},
    {"label": "Late constraint", "text": "Black running sneakers up to four thousand five hundred. One more thing, size 8 UK need it this week"},
    {"label": "Hinglish", "text": "Mujhe gulabi Mehrin dress XS saadhe teen hazaar tak chahiye"},
    {"label": "Brand typo", "text": "I'd like blue Sonqil headset within 7,000 as a gift"},
    {"label": "No match", "text": "I need black headphones under ₹100, please"},
]
EXPLICIT_SIZE = re.compile(r"\b(?:size|uk|waist)[\s:#-]*(\d{1,3}(?:\.\d{1,2})?|[xsml]{1,8})\b", re.I)
TINY_BUDGET = re.compile(
    r"\b(?:under|below|within|budget(?: of)?|at most|up to|not more than)"
    r"\s+(?:₹\s*|(?:rs\.?|inr)\s*)?(\d{1,2})(?![\w.]|,\d)"
    r"(?!\s+(?:hundred|thousand|lakh|sau|hazaar|hazar|\d)\b)", re.I)


def load_dev():
    out = {}
    with open(ROOT / "starter_kit" / "dev.jsonl", encoding="utf-8") as fh:
        for line in fh:
            d = json.loads(line)
            out[d["id"]] = d
    return out


DEV = load_dev()
BY_TEXT = {" ".join(d["text"].split()): d for d in DEV.values()}
CATALOGUE = {p["product_id"]: p for p in load_catalogue()}
ASSETS = ROOT / "demo" / "assets"
GATE = CommitGate.load()
RUN_LOCK = Lock()
LIVE_RUNS = OrderedDict()
MAX_LIVE_RUNS = 16


class SearchTrace(Tools):
    """Observe the same counted catalogue calls the evaluator would make."""

    def reset(self):
        self.searches = 0
        self.calls = []
        self.word = 0
        self.phase = "observe"

    def search(self, query="", filters=None, k=10):
        started = perf_counter()
        hits = super().search(query=query, filters=filters, k=k)
        elapsed = (perf_counter() - started) * 1000
        self.calls.append({
            "number": self.searches, "word": self.word, "phase": self.phase,
            "filters": dict(filters or {}), "query": query, "limit": k,
            "hit_count": len(hits), "hits": hits, "ms": round(elapsed, 2),
        })
        return hits


class GateTrace:
    """Record exact gate inputs and let the loaded policy make each decision."""

    def p_wrong(self, f):
        risk = GATE.p_wrong(f)
        key = key_of(f)
        wrong, total = GATE.table.get(key, (0, 0))
        a, b = GATE.prior
        rem = GATE.remaining.get(str(min(f["mentioned"], 5)), 3.0)
        self.decision = {"commit_line": None}
        self.detail = {
            "key": key, "features": dict(f), "risk": risk,
            "wrong": wrong, "total": total, "prior": [a, b],
            "beta_risk": (wrong + a) / (total + a + b),
            "line": GATE.threshold * GATE.remaining_share(f),
            "lambda": GATE.threshold, "remaining": rem,
            "guarded": not f["unique"] or bool(f["pending_corr"] or f["corr_prefix"]),
        }
        return risk

    def should_commit(self, f, p_wrong):
        passed = GATE.should_commit(f, p_wrong)
        line = self.detail["line"]
        self.decision.update(commit_line=round(line, 4), gate_risk=p_wrong,
                             gate_line=line, gate_passed=passed)
        return passed


def true_count(rows, f):
    """Exact number of rows consistent with the closed filters (agent count caps at 10)."""
    cat, col, size, brand, mp = (f.get(k) for k in ("category", "colour", "size", "brand", "max_price"))
    return sum(1 for r in rows
               if (cat is None or r[0] == cat) and (col is None or r[1] == col)
               and (size is None or r[2].lower() == str(size).lower())
               and (brand is None or r[3] == brand) and (mp is None or r[4] <= mp))


class DemoRun:
    def __init__(self):
        self.tools = SearchTrace()
        self.gate = GateTrace()
        self.agent = Agent(self.tools, gate=self.gate)
        self.reset()

    def reset(self):
        self.tools.reset()
        self.agent.start("demo")
        self.events = []
        self.previews = {}
        self.commits = []

    def observe(self, word):
        agent = self.agent
        i = len(self.events) + 1
        self.tools.word = i
        agent.observe(word)
        ev = dict(agent.events[-1])
        reading = agent.parser.read(agent.words)
        shown = reading.values(include_open=True)
        previous = self.events[-1]["shown_filters"] if self.events else {}
        ev.update(self.gate.decision)
        ev["gate"] = self.gate.detail
        ev["candidates_capped"] = ev["candidates"]
        filters = ev["filters"]
        key = tuple(sorted(filters.items()))
        if key not in self.previews:
            # Preview only. The agent sees results solely through its counted search tool.
            self.previews[key] = (true_count(agent.model.rows, filters), search(filters=filters, k=6))
        ev["candidates"], ev["products"] = self.previews[key]
        ev["searches"] = self.tools.searches
        ev["commit_matches"] = agent.committed is not None and matches(agent.committed, filters)
        ev["open_filters"] = {k: m.value for k, m in reading.filters.items() if m.open}
        ev["shown_filters"] = shown
        ev["mentions"] = [dict(asdict(m), active=reading.filters.get(m.field) is m)
                          for m in reading.mentions]
        ev["changes"] = [{"field": k, "old": previous[k], "new": v}
                         for k, v in shown.items() if k in previous and previous[k] != v]
        ev["correction"] = (i - 1) in reading.corrections
        ev["late"] = (i - 1) in reading.late_markers
        self.events.append(ev)
        if ev["action"] == "commit":
            self.commits.append(ev)

    def finish(self):
        # Mirror the full-reading normalization for the label only. Agent.finish() decides.
        reading = self.agent.parser.read(self.agent.words)
        filters = {k: v for k, v in reading.values(include_open=True).items()
                   if not (k == "max_price" and v < 100)}
        committed = self.agent.committed
        fits = committed is not None and matches(committed, filters)
        first_call, before = len(self.tools.calls), self.tools.searches
        self.tools.phase = "finish"
        final_id = self.agent.finish()
        counted = self.tools.searches - before
        check = {
            "mode": ("reused_commit" if fits and not counted and final_id == committed["product_id"]
                     else "searched" if counted else "no_search"),
            "had_commit": committed is not None, "filters": filters,
            "external_searches": counted - (len(self.tools.calls) - first_call),
        }
        return final_id, check

    def update(self, text, partial):
        words = text.split()
        if not words:
            self.reset()
            return {"error": "empty request"}
        if self.agent.words != words[:len(self.agent.words)]:
            self.reset()  # Edited transcript. Rebuild the agent against the corrected words.
        for word in words[len(self.events):]:
            self.observe(word)
        final_id, finish_check = (None, None) if partial else self.finish()
        committed = self.agent.committed
        n = len(words)
        survived = bool(self.commits and final_id and committed["product_id"] == final_id)
        early = n - self.commits[-1]["t"] if survived else 0
        d = BY_TEXT.get(" ".join(words))
        gold = None if partial or not d else {
            "id": d["id"], "target": d["target"], "product": CATALOGUE.get(d["target"]),
            "correct": final_id == d["target"], "tags": d.get("tags", []),
        }
        # Threaded handlers encode the response after releasing the lock.
        return {
            "text": text, "n": n, "events": self.events[:], "final": CATALOGUE.get(final_id),
            "final_id": final_id, "partial": partial, "searches": self.tools.searches,
            "catalogue_size": len(self.agent.model.rows),
            "commit_t": self.commits[0]["t"] if self.commits else None,
            "words_early": early, "early_share": round(early / n, 3), "gold": gold,
            "search_trace": self.tools.calls[:], "finish_check": finish_check,
        }


REPLAY = DemoRun()


def jury_summary(run, result):
    if result["partial"]:
        return {"status": "listening", "baseline": {"product": None, "commit_t": None, "words_saved": 0}}

    words = run.agent.words
    text = " ".join(words)
    reading = run.agent.parser.read(words)
    filters = reading.values(include_open=True)
    # The scored agent can ignore an out-of-vocabulary size or an unfinished-looking
    # price below ₹100. Keep explicit constraints when checking the jury's final pick.
    for field, pattern in (("size", EXPLICIT_SIZE), ("max_price", TINY_BUDGET)):
        explicit = list(pattern.finditer(text))
        if explicit:
            mention = reading.filters.get(field)
            end = len(text[:explicit[-1].end()].split()) - 1
            if mention is None or end > mention.end:
                value = explicit[-1][1]
                filters[field] = int(value) if field == "max_price" else value.upper()
    product = result["final"]
    baseline = BaselineAgent(Tools())
    baseline.start("jury")
    for word in words:
        baseline.observe(word)
    try:
        baseline_product = CATALOGUE.get(baseline.finish())
    except (ValueError, OverflowError):
        baseline_product = None
    gate = run.events[-1]["gate"]["features"]
    if "category" not in filters:
        reason = "The product category could not be identified."
    elif gate["pending_corr"] or gate["corr_prefix"]:
        reason = "The request ended during a correction."
    elif product is None or not matches(product, filters):
        reason = "The catalogue did not yield a product with every understood constraint."
    else:
        reason = None

    n = result["n"]
    commit = run.commits[-1] if result["words_early"] else None
    baseline_t = n if baseline_product else None
    if reason:
        restriction = {"category": filters["category"]} if "category" in filters else {}
        related = search(query=text, filters=restriction, k=len(CATALOGUE) if restriction else 3)
        if restriction:
            related.sort(key=lambda item: (
                sum(not matches(item, {field: value}) for field, value in filters.items()),
                max(0, item["price"] - filters.get("max_price", item["price"])),
            ))
        result.update(final=None, final_id=None, words_early=0, early_share=0)
        product, commit, baseline_product = None, None, None
    else:
        related = []
    return {
        "status": "no_exact_match" if reason else "matched",
        "reason": reason,
        "filters": filters,
        "alternatives": related[:3],
        "kairos": {"product": product, "commit_t": (commit["t"] if commit else n) if product else None,
                   "words_saved": n - commit["t"] if commit else 0},
        "baseline": {"product": baseline_product, "commit_t": baseline_t,
                     "words_saved": 0, "exact": bool(baseline_product and matches(baseline_product, filters))},
    }


def run_text(text, partial=False, jury=False):
    with RUN_LOCK:
        REPLAY.reset()
        result = REPLAY.update(text, partial)
        if jury:
            result["jury"] = jury_summary(REPLAY, result)
        return result


def run_live(session, text, partial, jury=False):
    with RUN_LOCK:
        session = (jury, session)
        run = LIVE_RUNS.pop(session, None)
        if run is None:
            run = DemoRun()
        result = run.update(text, partial)
        if jury:
            result["jury"] = jury_summary(run, result)
        if partial and "events" in result:
            LIVE_RUNS[session] = run
            if len(LIVE_RUNS) > MAX_LIVE_RUNS:
                LIVE_RUNS.popitem(last=False)
        return result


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
    timeout = 5

    def _send(self, code, body, ctype="application/json"):
        b = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        if ctype.startswith("text/") or ctype == "application/json":
            ctype += "; charset=utf-8"
        self.send_header("Content-Type", ctype)
        self.send_header("X-Content-Type-Options", "nosniff")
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
        elif path == "/api/jury":
            self._send(200, CHALLENGES)
        elif path.startswith("/assets/"):
            self.serve_asset(path[len("/assets/"):])
        else:
            self._send(404, {"error": "not found"})

    def serve_asset(self, encoded_path):
        relative = unquote(encoded_path)
        if (not relative.isprintable() or "\\" in relative
                or any(part in ("", ".", "..") for part in relative.split("/"))):
            return self._send(404, {"error": "not found"})
        try:
            asset = (ASSETS / relative).resolve()
            asset.relative_to(ASSETS)
            if not asset.is_file():
                return self._send(404, {"error": "not found"})
            body = asset.read_bytes()
        except (OSError, RuntimeError, ValueError):
            return self._send(404, {"error": "not found"})
        content_type = mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
        self._send(200, body, content_type)

    def do_POST(self):
        path = self.path.split("?")[0]
        if path not in ("/api/run", "/api/live", "/api/jury"):
            return self._send(404, {"error": "not found"})
        try:
            length = self.headers.get("Content-Length", "")
            if self.headers.get("Transfer-Encoding") or not re.fullmatch(r"[0-9]{1,8}", length):
                return self._send(400, {"error": "invalid Content-Length"})
            n = int(length)
            if n > 16384:
                return self._send(413, {"error": "request body too large"})
            body = json.loads(self.rfile.read(n).decode("utf-8"))
            if not isinstance(body, dict) or not isinstance(body.get("text"), str):
                return self._send(400, {"error": "expected text"})
            text, partial = body["text"], body.get("partial") is True
            words = text.split()
            if not words or len(words) > 128 or any(len(w) > 128 or not w.isprintable() for w in words):
                return self._send(400, {"error": "enter 1–128 words, up to 128 characters per word"})
            jury = path == "/api/jury"
            if path == "/api/live" or (jury and "session" in body):
                session = body.get("session")
                if not isinstance(session, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", session):
                    return self._send(400, {"error": "invalid live session"})
                result = run_live(session, text, partial, jury)
            else:
                result = run_text(text, partial, jury)
        except (ValueError, RecursionError):
            return self._send(400, {"error": "invalid request"})
        except TimeoutError:
            return self._send(408, {"error": "request body timed out"})
        except Exception:
            return self._send(500, {"error": "could not evaluate request"})
        self._send(200, result)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8777)
    a = ap.parse_args()
    with ThreadingHTTPServer((a.host, a.port), H) as server:
        print(f"Kairos demo on http://{a.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
