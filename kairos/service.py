"""Offline HTTP adapter for Kairos word streams."""
import argparse
import json
import logging
import math
import re
import signal
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread
from time import monotonic, perf_counter
from uuid import uuid4

from .agent import Agent, AmbiguityModel, CommitGate, load_catalogue
from evaluate import Tools
from search import search

LOG = logging.getLogger(__name__)
MAX_BODY_BYTES = 4096
MAX_WORD_CHARS = 128
MAX_SESSION_WORDS = 128
SESSION_PATH = re.compile(r"/v1/sessions/([0-9a-f]{32})/(words|finish)")


class APIError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class Metrics:
    def __init__(self):
        self.lock = Lock()
        self.requests = self.commits = self.searches = 0
        self.word_seconds = deque(maxlen=4096)

    def record(self, commits=0, searches=0, word_seconds=None):
        with self.lock:
            self.commits += commits
            self.searches += searches
            if word_seconds is not None:
                self.word_seconds.append(word_seconds)

    def count_request(self):
        with self.lock:
            self.requests += 1

    def render(self):
        with self.lock:
            counters = (("requests", self.requests), ("commits", self.commits),
                        ("searches", self.searches))
            samples = sorted(self.word_seconds)
        lines = []
        for name, value in counters:
            lines.extend((f"# TYPE kairos_{name}_total counter", f"kairos_{name}_total {value}"))
        lines.append("# TYPE kairos_word_latency_seconds gauge")
        for quantile in (0.50, 0.95):
            value = samples[math.ceil(quantile * len(samples)) - 1] if samples else 0
            lines.append(f'kairos_word_latency_seconds{{quantile="{quantile:.2f}"}} {value:.9f}')
        return "\n".join(lines) + "\n"


@dataclass
class Session:
    agent: Agent
    last_used: float
    lock: object = field(default_factory=Lock)
    users: int = 0
    result: dict = None


class OfflineSearch:
    enabled = False


class Sessions:
    def __init__(self, ttl, limit):
        catalogue = load_catalogue()
        self.products = {product["product_id"]: product for product in catalogue}
        self.model = AmbiguityModel(catalogue)
        self.gate = CommitGate.load()
        search(k=0)  # Warm the kit's shared search index before accepting requests.
        self.ttl = ttl
        self.limit = limit
        self.entries = {}
        self.lock = Lock()
        self.next_sweep = monotonic() + min(ttl, 1.0)

    def _evict(self, now):
        expired = [sid for sid, session in self.entries.items()
                   if not session.users and now - session.last_used >= self.ttl]
        for sid in expired:
            del self.entries[sid]

    def sweep(self):
        now = monotonic()
        if now >= self.next_sweep:
            with self.lock:
                self._evict(now)
                self.next_sweep = now + min(self.ttl, 1.0)

    def create(self):
        with self.lock:
            if len(self.entries) >= self.limit:
                self._evict(monotonic())
                if len(self.entries) >= self.limit:
                    raise APIError(503, "session capacity reached")
            sid = uuid4().hex
            agent = Agent(Tools(), gate=self.gate, model=self.model, rezolve=OfflineSearch())
            agent.start(sid)
            self.entries[sid] = Session(agent, monotonic())
        return sid

    @contextmanager
    def use(self, sid):
        with self.lock:
            session = self.entries.get(sid)
            if session is None:
                raise APIError(404, "session not found")
            if not session.users and monotonic() - session.last_used >= self.ttl:
                del self.entries[sid]
                raise APIError(404, "session not found")
            session.users += 1
        try:
            with session.lock:
                yield session
        finally:
            with self.lock:
                session.last_used = monotonic()
                session.users -= 1


class Service(ThreadingHTTPServer):
    def __init__(self, address, ttl=300, max_sessions=1024):
        self.sessions = Sessions(ttl, max_sessions)
        self.metrics = Metrics()
        super().__init__(address, Handler)

    def service_actions(self):
        self.sessions.sweep()

    def get_request(self):
        conn, addr = super().get_request()
        conn.settimeout(5)
        return conn, addr

    def handle_error(self, request, client_address):
        log_event("connection_error")


def log_event(event, **fields):
    LOG.info(json.dumps({"timestamp": datetime.now(timezone.utc).isoformat(),
                         "event": event, **fields}))


class Handler(BaseHTTPRequestHandler):
    server_version = "Kairos/1"
    sys_version = ""

    def log_message(self, *args):
        pass  # Structured request logs are emitted in dispatch.

    def _send(self, status, body, content_type="application/json; charset=utf-8"):
        data = body.encode() if isinstance(body, str) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        lengths = self.headers.get_all("Content-Length", [])
        if self.headers.get_all("Transfer-Encoding") or len(lengths) > 1:
            raise APIError(400, "unsupported body framing")
        if not lengths:
            return {}
        raw_length = lengths[0]
        if not re.fullmatch(r"[0-9]+", raw_length):
            raise APIError(400, "invalid Content-Length")
        digits = raw_length.lstrip("0") or "0"
        if len(digits) > len(str(MAX_BODY_BYTES)) or int(digits) > MAX_BODY_BYTES:
            raise APIError(413, "request body too large")
        length = int(digits)
        if not length:
            return {}
        if self.headers.get_content_type() != "application/json":
            raise APIError(415, "expected application/json")
        try:
            raw = self.rfile.read(length)
        except TimeoutError:
            raise APIError(408, "request body timed out")
        try:
            if len(raw) != length:
                raise ValueError
            body = json.loads(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            raise APIError(400, "invalid JSON body")
        if not isinstance(body, dict):
            raise APIError(400, "expected a JSON object")
        return body

    def _observe(self, session, word):
        agent = session.agent
        if session.result is not None:
            raise APIError(409, "session already finished")
        if len(agent.words) >= MAX_SESSION_WORDS:
            raise APIError(422, "session word limit reached")

        before = agent.tools.searches
        started = perf_counter()
        result = agent.observe(word)
        elapsed = perf_counter() - started
        event = agent.events[-1] if agent.events and agent.events[-1]["t"] == len(agent.words) else {}
        self.server.metrics.record(int(bool(result.get("commit"))), agent.tools.searches - before, elapsed)
        return {
            "action": event.get("action", "wait"),
            "product": event.get("product"),
            "filters": result["filters"],
            "p_wrong": event.get("p_wrong"),
            "candidates": event.get("candidates"),
            "latency_ms": round(elapsed * 1000, 4),
        }

    def _finish(self, session):
        if session.result is None:
            agent = session.agent
            if not agent.words:
                raise APIError(422, "send at least one word before finishing")
            before = agent.tools.searches
            product_id = agent.finish()
            self.server.metrics.record(searches=agent.tools.searches - before)
            session.result = {
                "product_id": product_id,
                "product": self.server.sessions.products.get(product_id),
                "words": len(agent.words),
                "searches": agent.tools.searches,
            }
        return session.result

    def dispatch(self, method):
        started = perf_counter()
        self.server.metrics.count_request()
        route = "unknown"
        path = self.path.split("?", 1)[0]
        content_type = "application/json; charset=utf-8"
        try:
            if path == "/healthz" and method == "GET":
                route, status, body = "healthz", 200, {"status": "ok"}
            elif path == "/metrics" and method == "GET":
                route, status, body = "metrics", 200, self.server.metrics.render()
                content_type = "text/plain; version=0.0.4; charset=utf-8"
            elif path == "/v1/sessions" and method == "POST":
                route = "create_session"
                if self._body():
                    raise APIError(400, "expected an empty body or object")
                status, body = 201, {"session_id": self.server.sessions.create()}
            else:
                match = SESSION_PATH.fullmatch(path)
                if method != "POST" or match is None:
                    raise APIError(404, "not found")
                sid, route = match.groups()
                data = self._body()
                if route == "words":
                    word = data.get("word")
                    if (data.keys() != {"word"} or not isinstance(word, str) or not word
                            or len(word) > MAX_WORD_CHARS or not word.isprintable()
                            or any(c.isspace() for c in word)):
                        raise APIError(400, f"word must be a single token of 1–{MAX_WORD_CHARS} characters")
                    with self.server.sessions.use(sid) as session:
                        body = self._observe(session, word)
                else:
                    if data:
                        raise APIError(400, "expected an empty body or object")
                    with self.server.sessions.use(sid) as session:
                        body = self._finish(session)
                status = 200
        except APIError as exc:
            status, body = exc.status, {"error": str(exc)}
        except Exception as exc:
            status, body = 500, {"error": "internal server error"}
            log_event("internal_error", route=route, error_type=type(exc).__name__)
        log_event("request", method=method, route=route, status=status,
                  latency_ms=round((perf_counter() - started) * 1000, 4))
        try:
            self._send(status, body, content_type)
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            pass

    def do_GET(self):
        self.dispatch("GET")

    def do_POST(self):
        self.dispatch("POST")


@contextmanager
def demo_listener(host, port):
    if port is None:
        yield
        return

    from demo.server import H as DemoHandler

    with ThreadingHTTPServer((host, port), DemoHandler) as demo:
        thread = Thread(target=demo.serve_forever, daemon=True)
        thread.start()
        try:
            log_event("demo_listening", host=host, port=demo.server_port)
            yield
        finally:
            demo.shutdown()
            thread.join()


def request_shutdown(_signum, _frame):
    raise KeyboardInterrupt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=8080, type=int)
    parser.add_argument("--session-ttl", default=300, type=float, metavar="SECONDS")
    parser.add_argument("--max-sessions", default=1024, type=int)
    parser.add_argument("--demo-port", type=int, help="also listen on this port for the demo")
    args = parser.parse_args()
    if not math.isfinite(args.session_ttl) or args.session_ttl <= 0 or args.max_sessions <= 0:
        parser.error("session TTL and limit must be positive and finite")
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    signal.signal(signal.SIGTERM, request_shutdown)
    try:
        with Service((args.host, args.port), args.session_ttl, args.max_sessions) as server, \
                demo_listener(args.host, args.demo_port):
            log_event("listening", host=args.host, port=server.server_port)
            server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
