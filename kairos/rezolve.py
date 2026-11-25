"""Rezolve Labs client: managed knowledge retrieval + semantic product search.

Kairos uses Rezolve semantic search as its *meaning* layer, where the local lexicon runs out:
when the final reading cannot name a category, or the exact-filter search finds nothing, the
request text goes to Rezolve's semantic search with every filter we are sure of. Every call is
counted with tools.record_search(), as the rules require.

Setup once (creates the knowledge base and uploads catalogue.csv unchanged):
    REZOLVE_API_KEY=... python -m kairos.rezolve setup      # prints REZOLVE_KB_ID to export
Without REZOLVE_API_KEY / REZOLVE_KB_ID the client is disabled and Kairos runs fully offline.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

API = os.environ.get("REZOLVE_API", "https://api.rezolvelabs.com/api/v1")
CATALOGUE = Path(__file__).resolve().parent.parent / "starter_kit" / "catalogue.csv"


def _load_dotenv():
    """Read KEY=VALUE lines from agentx/.env or kairos/.env without overriding the environment."""
    here = Path(__file__).resolve().parent.parent
    for p in (here / ".env", here.parent / ".env"):
        if p.is_file():
            for line in p.read_text().splitlines():
                k, sep, v = line.partition("=")
                if sep and k.strip() and not k.strip().startswith("#"):
                    os.environ.setdefault(k.strip(), v.strip())


class Rezolve:
    def __init__(self, key=None, kb=None, timeout=4.0):
        _load_dotenv()
        self.key = key or os.environ.get("REZOLVE_API_KEY")
        self.kb = kb or os.environ.get("REZOLVE_KB_ID")
        self.timeout = timeout
        self.calls = 0

    @property
    def enabled(self):
        return bool(self.key and self.kb) and os.environ.get("KAIROS_OFFLINE") != "1"

    def _req(self, method, path, body=None, headers=None, raw=None):
        h = {"X-API-KEY": self.key}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        if raw is not None:
            data, ctype = raw
            h["Content-Type"] = ctype
        h.update(headers or {})
        req = urllib.request.Request(API + path, data=data, headers=h, method=method)
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            return json.loads(resp.read().decode() or "{}")

    # ------------------------------------------------------------- search
    def search(self, query, filters=None, limit=3):
        """Semantic search. Returns [{'product_id', ...}] or None if disabled/failed."""
        if not self.enabled:
            return None
        f = {}
        for k, v in (filters or {}).items():
            if v is None:
                continue
            if k == "max_price":
                f["price_lte"] = v
            elif k == "min_price":
                f["price_gte"] = v
            else:
                f[k] = v
        try:
            self.calls += 1
            out = self._req("POST", "/product-discovery/search",
                            {"knowledgeBaseId": self.kb, "query": query, "filters": f, "limit": limit})
        except (urllib.error.URLError, TimeoutError, ValueError, OSError):
            return None
        data = out.get("data", out)
        results = data.get("results", []) if isinstance(data, dict) else data
        hits = []
        for r in results or []:
            pid = r.get("id") or r.get("product_id") or (r.get("metadata") or {}).get("product_id")
            if pid:
                hits.append(dict(r, product_id=pid))
        return hits

    # ------------------------------------------------------------- setup
    def setup(self, name="Kairos PS1 catalogue"):
        kb = self._req("POST", "/developer-platform/knowledge-bases", {"name": name})["data"]["id"]
        boundary = uuid.uuid4().hex
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"catalogue.csv\"\r\n"
                f"Content-Type: text/csv\r\n\r\n").encode() + CATALOGUE.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
        doc = self._req("POST", f"/developer-platform/knowledge-bases/{kb}/documents",
                        raw=(body, f"multipart/form-data; boundary={boundary}"))["data"]["id"]
        for _ in range(30):
            st = self._req("GET", f"/developer-platform/knowledge-bases/{kb}/documents/{doc}")["data"]
            if st.get("status") == "ready":
                print("availableFilters:", st.get("availableFilters"), file=sys.stderr)
                break
            time.sleep(2)
        return kb


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "setup":
        client = Rezolve()
        if not client.key:
            sys.exit("set REZOLVE_API_KEY first")
        print(f"REZOLVE_KB_ID={client.setup()}")
    elif len(sys.argv) > 1 and sys.argv[1] == "search":
        print(json.dumps(Rezolve().search(" ".join(sys.argv[2:])), indent=1))
    else:
        print(__doc__)
