"""Kairos: an anticipatory shopping agent that knows *when* to act.

Per word:  parse the prefix -> filter belief (with open/closed state per field)
           -> ambiguity model: how many catalogue items could this still be?
           -> commit gate: is a commit now worth its risk of being wrong?
           -> one counted search to fetch the product, commit.
At the end: check the commit against the full request; search again only if it no longer fits.

The ambiguity model indexes catalogue attributes at start-up and stores no product IDs.
Every product the agent shows comes from a counted search.
"""
import os
import sys
from bisect import bisect_right
from itertools import combinations
from operator import itemgetter
from pathlib import Path

from .parser import FIELDS, Parser, Reading
from .policy import CommitGate, features
from .rezolve import Rezolve

KIT = Path(__file__).resolve().parent.parent / "starter_kit"
if str(KIT) not in sys.path:
    sys.path.insert(0, str(KIT))
from search import load_catalogue  # noqa: E402  (the kit's own loader)

LIVE_WORD_LIMIT = 128
RELAX_ORDER = ("max_price", "size", "brand", "colour")


class AmbiguityModel:
    """Count up to ten matches using price-ordered bitsets of catalogue attributes."""

    _BLOCK_SIZE = 4096
    _ATTRIBUTES = FIELDS[:-1]
    _popcount = staticmethod(getattr(int, "bit_count", lambda mask: bin(mask).count("1")))

    def __init__(self, catalogue):
        self.rows = [(p["category"], p["colour"], p["size"], p["brand"], p["price"]) for p in catalogue]
        self.size_optional = {r[0] for r in self.rows} - {r[0] for r in self.rows if r[2]}
        self.values = {
            "category": {r[0] for r in self.rows}, "colour": {r[1] for r in self.rows},
            "size": {r[2] for r in self.rows}, "brand": {r[3] for r in self.rows},
        }
        self._postings = {field: {} for field in self._ATTRIBUTES}
        self._prices = []
        self._price_starts = []
        self._index_rows()

    def _index_rows(self):
        # A price ceiling is a prefix of the bit positions. Break the postings into
        # blocks so broad queries can reach the cap without intersecting whole masks.
        ordered = sorted(self.rows, key=itemgetter(4))
        bits = [1 << offset for offset in range(min(len(ordered), self._BLOCK_SIZE))]
        dictionaries = tuple(self._postings.values())
        for start in range(0, len(ordered), self._BLOCK_SIZE):
            block = start // self._BLOCK_SIZE
            masks = ({}, {}, {}, {})
            for offset, (cat, col, size, brand, price) in enumerate(ordered[start:start + self._BLOCK_SIZE]):
                if not self._prices or price != self._prices[-1]:
                    self._prices.append(price)
                    self._price_starts.append(start + offset)
                bit = bits[offset]
                for values, value in zip(masks, (cat, col, size.lower(), brand)):
                    values[value] = values.get(value, 0) | bit
            for postings, values in zip(dictionaries, masks):
                for value, mask in values.items():
                    postings.setdefault(value, {})[block] = mask
        # The start of the next price is the exclusive end of the accepted prefix.
        self._price_starts.append(len(ordered))

    def count(self, f):
        end = len(self.rows)
        max_price = f.get("max_price")
        if max_price is not None:
            if max_price != max_price:  # A NaN ceiling matches no price.
                return 0
            end = self._price_starts[bisect_right(self._prices, max_price)]
        if not end:
            return 0

        selected = []
        for field, postings in self._postings.items():
            value = f.get(field)
            if value is None:
                continue
            if field == "size":
                value = str(value).lower()
            posting = postings.get(value)
            if posting is None:
                return 0
            selected.append(posting)
        if not selected:
            return min(10, end)

        # Visit only blocks present in the sparsest posting, in price order.
        selected.sort(key=len)
        first, *others = selected
        last_block, last_bit = divmod(end - 1, self._BLOCK_SIZE)
        popcount = self._popcount
        n = 0
        for block, mask in first.items():
            if block > last_block:
                break
            for posting in others:
                mask &= posting.get(block, 0)
                if not mask:
                    break
            if block == last_block and last_bit < self._BLOCK_SIZE - 1:
                mask &= (2 << last_bit) - 1
            n += popcount(mask)
            if n >= 10:
                return 10
        return n

    def count_for_commit(self, reading, closed):
        count = self.count(closed)
        if count == 1 and len(closed) < len(reading.filters):
            return self.count(reading.values(include_open=True))
        return count


def matches(product, f):
    for k in ("category", "colour", "brand"):
        if f.get(k) is not None and product[k].lower() != str(f[k]).lower():
            return False
    if f.get("size") is not None and product["size"].lower() != str(f["size"]).lower():
        return False
    if f.get("max_price") is not None and product["price"] > f["max_price"]:
        return False
    return True


class Agent:
    def __init__(self, tools, gate=None, max_searches=None, rezolve=None, model=None):
        self.tools = tools
        # Tunable cap on searches per request (stretch goal): the first is free, every extra one
        # costs 0.02. None = no cap. Also settable with KAIROS_MAX_SEARCHES.
        env_cap = os.environ.get("KAIROS_MAX_SEARCHES")
        self.max_searches = max_searches if max_searches is not None else (int(env_cap) if env_cap else None)
        self.rezolve = rezolve if rezolve is not None else Rezolve()
        self.model = model if model is not None else AmbiguityModel(load_catalogue())
        self.parser = Parser(self.model.values)
        self.gate = gate or CommitGate.load()
        self.trace = os.environ.get("KAIROS_TRACE") == "1"

    # ------------------------------------------------------------------ protocol
    def start(self, request_id):
        self.rid = request_id
        self.words = []
        self.committed = None        # product dict shown to the shopper
        self.cache = {}              # filters -> search hits (never search the same thing twice)
        self.history = []            # (word index, filters) for features
        self.events = []             # for the demo UI
        self.reading = Reading()
        self.n_search = 0

    def observe(self, word):
        """Never let an unexpected input crash a request: on any internal error, wait for more words."""
        word = word if isinstance(word, str) else ""
        try:
            return self._observe(word)
        except Exception:   # noqa: BLE001 - robustness on unseen wording beats a traceback
            return {"filters": {}, "confidence": 0.0}

    def finish(self):
        try:
            return self._finish()
        except Exception:   # noqa: BLE001
            if self.committed is not None:
                return self.committed["product_id"]
            try:
                hits = self._search({}, query=" ".join(self.words), k=1)
                return hits[0]["product_id"] if hits else None
            except Exception:   # noqa: BLE001
                return None

    def _observe(self, word):
        self.words.append(word)
        # Keep pathological streams linear. The final parse still sees every word.
        if len(self.words) > LIVE_WORD_LIMIT:
            self.events.append({"t": len(self.words), "word": word, "filters": self.reading.values(),
                                "candidates": self.events[-1]["candidates"] if self.events else 0,
                                "p_wrong": 1.0, "action": "wait"})
            return None
        reading = self.reading = self.parser.read(self.words)
        closed = reading.values(include_open=False)
        n_cands = self.model.count_for_commit(reading, closed)
        feats = features(reading, closed, self.history, n_cands, self.model.size_optional)
        self.history.append(closed)
        p_wrong = self.gate.p_wrong(feats)
        out = {"filters": reading.values(include_open=True), "confidence": round(1 - p_wrong, 3)}
        ev = {"t": len(self.words), "word": word, "filters": dict(closed), "candidates": n_cands,
              "p_wrong": round(p_wrong, 3), "action": "wait"}
        if n_cands == 1 and self.gate.should_commit(feats, p_wrong):
            if self.committed is None or not matches(self.committed, closed):
                hits = self._search(closed)
                if len(hits) == 1:
                    self.committed = hits[0]
                    out["commit"] = hits[0]["product_id"]
                    ev["action"] = "commit"
                    ev["product"] = hits[0]
        self.events.append(ev)
        return out

    def _finish(self):
        reading = self.parser.read(self.words)
        final = reading.values(include_open=True)
        if self.committed is not None and matches(self.committed, final):
            return self.committed["product_id"]
        query = " ".join(self.words)
        # Meaning layer: the lexicon could not name the category -> ask Rezolve semantic search.
        if "category" not in final and self.rezolve.enabled and self._budget_left():
            hits = self.rezolve.search(query, final, limit=3)
            self.tools.record_search()
            self.n_search += 1
            if hits:
                return hits[0]["product_id"]
        # Preserve the requested category and as many of the other filters as possible.
        relaxable = [field for field in RELAX_ORDER if field in final]
        for count in range(len(relaxable) + 1):
            for drop in combinations(relaxable, count):
                f = {k: v for k, v in final.items() if k not in drop}
                if self.model.count(f) == 0:
                    continue
                hits = self._search(f, query=query, k=3)
                if hits:
                    if self.committed is not None and any(
                        h["product_id"] == self.committed["product_id"] for h in hits
                    ):
                        return self.committed["product_id"]
                    return hits[0]["product_id"]
        return self.committed["product_id"] if self.committed else None

    # ------------------------------------------------------------------ helpers
    def _budget_left(self):
        return self.max_searches is None or self.n_search < self.max_searches

    def _search(self, f, query="", k=2):
        key = (tuple(sorted((a, str(b)) for a, b in f.items())), query if not f else "", k)
        if key not in self.cache:
            if not self._budget_left():
                return []
            self.n_search += 1
            self.cache[key] = self.tools.search(query=query, filters=dict(f), k=k)
        return self.cache[key]
