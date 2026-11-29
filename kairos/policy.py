"""The commit gate: when is showing a product worth the risk?

Committing at word t of an n-word request earns 0.6 x (n - t) / n if it is right, and costs 1.0
(plus the earliness) if it is wrong. Wrong commits come almost entirely from things the
shopper has not said yet: a correction ("…M, oops, XS"), or a number still being spoken.
So the gate estimates P(wrong | what the prefix looks like) from a small calibrated table,
fitted on synthetic + training requests (tools/fit_gate.py), and commits only when the
expected gain beats the expected loss.
"""
import json
import re
from pathlib import Path

from . import lexicon as L

# A prefix that ends on one of these is mid-thought: the next words are often a correction
# ("I | mean", "make | that", "no | no,") or the value a cue promised ("within | Rs. 1500").
_CUE_WORDS = {w for cue in L.PRICE_CUES_BEFORE + L.SIZE_CUES_BEFORE + L.CORRECTION_MARKERS
              for w in cue.split()[:1]}
HANG_WORDS = _CUE_WORDS | {"i", "no", "make", "change", "or", "not", "wait", "sorry", "um", "uh",
                           "hmm", "err", "like", "matlab", "nahi", "na", "please", "and", "aur",
                           "in", "from", "by", "with", "of", "size", "colour", "color", "brand",
                           "than", "more", "less", "to", "the", "a", "an", "it", "that", "make"}

# Words that usually open a correction: "I | mean", "no | no,", "make | that", "wait,".
CORR_PREFIX = {"i", "no", "make", "change", "wait", "sorry", "actually", "oops", "or", "nahi",
               "nahin", "matlab", "scratch", "rather", "err", "correction", "instead", "not",
               "galti", "my", "hmm", "um", "uh", "revising", "revise", "hang", "hold",
               "one", "update", "on", "switch", "swap", "nope", "correction:", "badal"}

# These words can close a clause when they follow a filter value.
_CLOSING_WORDS = (set(L.SIZE_CUES_AFTER) | set(L.PRICE_CUES_AFTER) |
                  {"brand", "colour", "color", "shade", "sized", "fitting", "tops"})

GATE_PATH = Path(__file__).resolve().parent / "gate.json"


def features(reading, closed, history, n_cands):
    """Discrete risk features of the current prefix."""
    t = reading.n_words
    since = 0
    for prev in reversed(history):
        if prev != closed:
            break
        since += 1
    last_mention_end = max((m.end for m in reading.filters.values()), default=-1)
    last_word_is_value = last_mention_end == t - 1
    any_open = any(m.open for m in reading.filters.values())
    weak = any(m.weak for m in reading.filters.values() if m.field in closed)
    corr = len(reading.corrections) > 0
    pending_corr = bool(reading.corrections) and max(reading.corrections) > last_mention_end
    last = re.sub(r"[^\w₹]", "", reading.last_word.lower()) if reading.last_word else ""
    hang = last in HANG_WORDS and not last_word_is_value
    corr_prefix = (last in CORR_PREFIX or reading.correction_prefix) and not last_word_is_value
    boundary = ("category" in closed and len(closed) >= 3 and
                (reading.last_word.endswith((",", ".", "!", "?", ";", "—")) or
                 (not last_word_is_value and last in _CLOSING_WORDS)))
    return {
        "since": min(since, 3),
        "value_now": int(last_word_is_value),
        "corr": int(corr),
        "open": int(any_open),
        "weak": int(weak),
        "nf": min(len(closed), 4),
        "unique": int(n_cands == 1),
        "pending_corr": int(pending_corr),
        "hang": int(hang),
        "boundary": int(boundary),
        "corr_prefix": int(corr_prefix),
        "t": t,
        "mentioned": len(reading.filters),
    }


def key_of(f):
    return (f"s{f['since']}v{f['value_now']}c{f['corr']}o{f['open']}"
            f"w{f['weak']}h{f['hang']}b{f['boundary']}")


class CommitGate:
    def __init__(self, table=None, threshold=0.08, prior=(1.0, 6.0), remaining=None):
        self.table = table or {}          # key -> [wrong, total]
        self.threshold = threshold        # lambda: commit if p_wrong < lambda x expected remaining share
        self.prior = prior                # Beta prior (wrong, right) for unseen keys
        self.remaining = remaining or {}  # fields mentioned -> mean words still to come

    @classmethod
    def load(cls, path=GATE_PATH):
        try:
            data = json.loads(Path(path).read_text())
            return cls(data["table"], data["threshold"], tuple(data.get("prior", (1.0, 6.0))),
                       data.get("remaining"))
        except (OSError, ValueError, KeyError):
            return cls()

    def save(self, path=GATE_PATH, meta=None):
        Path(path).write_text(json.dumps({"table": self.table, "threshold": self.threshold,
                                          "remaining": self.remaining,
                                          "prior": list(self.prior), "meta": meta or {}}, indent=1))

    def p_wrong(self, f):
        if not f["unique"] or f["pending_corr"] or f["corr_prefix"]:
            return 1.0   # structural: never act while a correction is still being spoken
        w, n = self.table.get(key_of(f), (0, 0))
        a, b = self.prior
        return (w + a) / (n + a + b)

    def remaining_share(self, f):
        rem = self.remaining.get(str(min(f["mentioned"], 5)), 3.0)
        return rem / (f["t"] + rem)

    def should_commit(self, f, p_wrong):
        """Commit when the expected gain beats the expected loss: roughly
        (1 - p) x 0.6 x share  >  p x 1.0, with lambda absorbing the option value of waiting."""
        return bool(f["unique"]) and p_wrong < self.threshold * self.remaining_share(f)
