import errno
import http.client
import json
import os
import socket
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from threading import Thread
from unittest.mock import patch

from demo.server import H as DemoHandler
from kairos.service import Service


class SocketPairConnection(http.client.HTTPConnection):
    """Exercise the real HTTP parser where the sandbox denies listening sockets."""

    def __init__(self, server):
        super().__init__("localhost", timeout=5)
        self.server = server

    def connect(self):
        self.sock, peer = socket.socketpair()
        self.sock.settimeout(self.timeout)

        def handle():
            with peer:
                self.server.finish_request(peer, ("local", 0))

        Thread(target=handle, daemon=True).start()


class HTTPTests(unittest.TestCase):
    def start_http(self, server_type, *args, **kwargs):
        try:
            self.server = server_type(("127.0.0.1", 0), *args, **kwargs)
        except PermissionError as exc:
            if exc.errno not in (errno.EPERM, errno.EACCES):
                raise
            with patch.object(server_type, "server_bind"), patch.object(server_type, "server_activate"):
                self.server = server_type(("127.0.0.1", 0), *args, **kwargs)
            self.connect = lambda: SocketPairConnection(self.server)
            self.addCleanup(self.server.server_close)
        else:
            self.connect = lambda: http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
            thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05})
            thread.start()

            def stop():
                self.server.shutdown()
                thread.join()
                self.server.server_close()

            self.addCleanup(stop)

    def request(self, method, path, data=None, content_type="application/json", raw=None):
        connection = self.connect()
        try:
            body = raw if raw is not None else None if data is None else json.dumps(data).encode()
            connection.request(method, path, body=body, headers={"Content-Type": content_type})
            response = connection.getresponse()
            payload = response.read()
            self.assertEqual(int(response.getheader("Content-Length")), len(payload))
            mime = response.getheader("Content-Type")
            parsed = json.loads(payload) if mime.startswith("application/json") else payload.decode()
            return response.status, parsed
        finally:
            connection.close()


class ServiceTests(HTTPTests):
    def setUp(self):
        self.start_http(Service, max_sessions=2, ttl=60)

    def create_session(self):
        status, data = self.request("POST", "/v1/sessions")
        self.assertEqual(status, 201)
        self.assertRegex(data["session_id"], r"^[0-9a-f]{32}$")
        return "/v1/sessions/" + data["session_id"]

    def test_stream_finish_health_and_metrics(self):
        self.assertEqual(self.request("GET", "/healthz"), (200, {"status": "ok"}))
        session = self.create_session()
        self.assertEqual(self.request("POST", session + "/finish")[0], 422)
        commits = []
        for word in "olive Urbanyx size 6 UK slides not more than seven hundred".split():
            status, step = self.request("POST", session + "/words", {"word": word})
            self.assertEqual(status, 200)
            self.assertEqual(set(step), {"action", "product", "filters", "p_wrong", "candidates", "latency_ms"})
            self.assertIsInstance(step["filters"], dict)
            self.assertIn(step["action"], ("wait", "commit"))
            self.assertGreaterEqual(step["latency_ms"], 0)
            self.assertLessEqual(step["candidates"], 10)
            self.assertTrue(0 <= step["p_wrong"] <= 1)
            if step["action"] == "commit":
                commits.append(step["product"]["product_id"])
            else:
                self.assertIsNone(step["product"])
        status, result = self.request("POST", session + "/finish")
        self.assertEqual(status, 200)
        self.assertEqual(commits, ["P0171"])
        self.assertEqual(result["product"]["product_id"], "P0171")
        self.assertEqual(result["product_id"], "P0171")
        self.assertEqual(result["searches"], 1)
        self.assertEqual(self.request("POST", session + "/finish", {}), (200, result))
        self.assertEqual(self.request("POST", session + "/words", {"word": "more"})[0], 409)
        status, metrics = self.request("GET", "/metrics")
        self.assertEqual(status, 200)
        self.assertRegex(metrics, r"kairos_requests_total \d+")
        self.assertIn("kairos_commits_total 1\n", metrics)
        self.assertIn("kairos_searches_total 1\n", metrics)
        self.assertIn('kairos_word_latency_seconds{quantile="0.50"}', metrics)
        self.assertIn('kairos_word_latency_seconds{quantile="0.95"}', metrics)

    def test_validation_word_limit_and_unknown_session(self):
        session = self.create_session()
        words = session + "/words"
        for payload in ({}, {"word": 2}, {"word": "two words"}, {"word": "a" * 129},
                        {"word": "bad\x00word"}, {"word": "a", "extra": True}, ["word"]):
            with self.subTest(payload=payload):
                self.assertEqual(self.request("POST", words, payload)[0], 400)
        self.assertEqual(self.request("POST", words, raw=b"{")[0], 400)
        self.assertEqual(self.request("POST", words, raw=b" " * 4097)[0], 413)
        self.assertEqual(self.request("POST", words, {"word": "red"}, content_type="text/plain")[0], 415)
        self.assertEqual(self.request("POST", "/v1/sessions/" + "f" * 32 + "/finish")[0], 404)
        with patch("kairos.service.MAX_SESSION_WORDS", 1):
            self.assertEqual(self.request("POST", words, {"word": "red"})[0], 200)
            self.assertEqual(self.request("POST", words, {"word": "shoes"})[0], 422)

    def test_idle_eviction_releases_capacity(self):
        now = self.server.sessions.next_sweep
        with patch("kairos.service.monotonic", side_effect=lambda: now):
            old = self.create_session()
            self.create_session()
            self.assertEqual(self.request("POST", "/v1/sessions")[0], 503)
            now += 61
            self.server.service_actions()
            self.assertEqual(len(self.server.sessions.entries), 0)
            self.assertEqual(self.request("POST", old + "/finish")[0], 404)
            self.create_session()

    def test_concurrent_words_are_serialized_and_sessions_are_isolated(self):
        first, second = self.create_session(), self.create_session()
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = [pool.submit(self.request, "POST", first + "/words", {"word": "backpacks"})
                    for _ in range(12)]
            self.assertTrue(all(job.result()[0] == 200 for job in jobs))
        self.assertEqual(self.request("POST", second + "/finish")[0], 422)
        self.assertEqual(self.request("POST", first + "/finish")[1]["words"], 12)


class JuryTests(HTTPTests):
    def setUp(self):
        offline = patch.dict(os.environ, {"KAIROS_OFFLINE": "1"})
        offline.start()
        self.addCleanup(offline.stop)
        self.start_http(ThreadingHTTPServer, DemoHandler)

    def test_page_and_demo_endpoints(self):
        status, page = self.request("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn("Jury mode", page)
        self.assertIn("Challenge me", page)
        self.assertEqual(self.request("GET", "/api/stats")[0], 200)
        status, samples = self.request("GET", "/api/samples")
        self.assertEqual(status, 200)
        text = next(sample["text"] for sample in samples if sample["id"] == "dev-0002")
        self.assertEqual(self.request("POST", "/api/run", {"text": text})[1]["final_id"], "P0171")
        job = {"text": text, "partial": True, "session": "sample"}
        self.assertTrue(self.request("POST", "/api/live", job)[1]["partial"])
        status, partial = self.request("POST", "/api/jury", job)
        self.assertEqual(status, 200)
        self.assertEqual(partial["jury"]["status"], "listening")
        self.assertIsNone(partial["jury"]["baseline"]["product"])
        job["partial"] = False
        status, final = self.request("POST", "/api/jury", job)
        self.assertEqual(status, 200)
        jury = final["jury"]
        self.assertEqual(jury["status"], "matched")
        self.assertEqual(jury["kairos"]["product"]["product_id"], "P0171")
        self.assertIsNotNone(jury["baseline"]["product"])
        self.assertLess(jury["kairos"]["commit_t"], jury["baseline"]["commit_t"])
        self.assertEqual(jury["kairos"]["words_saved"], final["n"] - jury["kairos"]["commit_t"])
        self.assertEqual(jury["baseline"]["commit_t"], final["n"])
        self.assertEqual(jury["baseline"]["words_saved"], 0)

    def test_no_match_has_alternatives_and_no_final_pick(self):
        status, presets = self.request("GET", "/api/jury")
        self.assertEqual(status, 200)
        self.assertEqual(len(presets), 5)
        no_match = next(preset["text"] for preset in presets if preset["label"] == "No match")
        for text in (no_match, "Black headphones under ₹10 please",
                     "Navy running shoes size 99, thanks", "An electric scooter under ₹1000"):
            status, outcome = self.request("POST", "/api/jury", {"text": text})
            self.assertEqual(status, 200)
            summary = outcome["jury"]
            self.assertEqual(summary["status"], "no_exact_match")
            self.assertIsNone(outcome["final"])
            self.assertIsNone(summary["kairos"]["product"])
            self.assertIsNone(summary["baseline"]["product"])
            self.assertTrue(summary["alternatives"])
            if "category" in summary["filters"]:
                self.assertTrue(all(p["category"] == summary["filters"]["category"]
                                    for p in summary["alternatives"]))

    def test_live_edit_replays_from_the_changed_word(self):
        job = {"text": "yellow size M tee", "session": "edited", "partial": True}
        self.assertEqual(self.request("POST", "/api/jury", job)[0], 200)
        job.update(text="yellow size XXL tee", partial=False)
        status, result = self.request("POST", "/api/jury", job)
        self.assertEqual(status, 200)
        self.assertEqual([step["word"] for step in result["events"]], job["text"].split())
        self.assertEqual(result["jury"]["filters"]["size"], "XXL")


if __name__ == "__main__":
    unittest.main()
