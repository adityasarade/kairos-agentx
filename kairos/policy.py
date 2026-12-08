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
               "one", "update", "on", "switch", "swap", "nope", "correction:", "badal",
               "quick", "just", "edit", "changing", "need", "got", "small", "amend", "tweak"}

# These words can close a clause when they follow a filter value.
_CLOSING_WORDS = (set(L.SIZE_CUES_AFTER) | set(L.PRICE_CUES_AFTER) |
                  {"brand", "colour", "color", "shade", "sized", "fitting", "tops"})
_FIT_LABELS = {"fit", "fitting", "sized"}

GATE_PATH = Path(__file__).resolve().parent / "gate.json"


def features(reading, closed, history, n_cands, size_optional=()):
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
    pending_corr = bool(reading.corrections) and max(reading.corrections) > max(
        (reading.filters[field].end for field in closed), default=-1
    )
    last = re.sub(r"[^\w₹]", "", reading.last_word.lower()) if reading.last_word else ""
    hang = last in HANG_WORDS and not last_word_is_value
    corr_prefix = reading.correction_prefix or (last in CORR_PREFIX and not last_word_is_value)
    boundary = ("category" in closed and len(closed) >= 3 and
                (reading.last_word.endswith((",", ".", "!", "?", ";", "—")) or
                 (not last_word_is_value and last in _CLOSING_WORDS)))
    complete = ("category" in closed and "colour" in closed and "brand" in closed and
                "max_price" in closed and ("size" in closed or closed["category"] in size_optional))
    size = reading.filters.get("size")
    fit_label = size is not None and size.end == t - 2 and last in _FIT_LABELS
    return {
        "since": min(since, 3),
        "value_now": int(last_word_is_value),
        "corr": int(corr),
        "open": int(any_open),
        "weak": int(weak),
        "nf": min(len(closed), 4),
        "complete": int(complete),
        "unique": int(n_cands == 1),
        "pending_corr": int(pending_corr),
        "pending_value": int(reading.pending_value and not last_word_is_value),
        "unqualified_value": int("brand" not in closed and (reading.unqualified_amount or fit_label)),
        "hang": int(hang),
        "boundary": int(boundary),
        "corr_prefix": int(corr_prefix),
        "t": t,
        "mentioned": len(reading.filters),
    }


def key_of(f):
    return (f"s{f['since']}v{f['value_now']}c{f['corr']}o{f['open']}"
            f"w{f['weak']}h{f['hang']}b{f['boundary']}")


def risk_keys(f):
    """Pool rare combinations with progressively broader groups of unique prefixes."""
    corrected = f"c{f['corr']}"
    open_value = f"{corrected}o{f['open']}"
    context = f"{open_value}h{f['hang']}b{f['boundary']}"
    return corrected, open_value, context, f"{key_of(f)}x{f['complete']}"


def learnable(f):
    """Keep quantity-cue prefixes in the risk sample for their peers with the same features."""
    return f["unique"] and not (f["pending_corr"] or f["corr_prefix"])


def eligible(f):
    return learnable(f) and not (f["pending_value"] or f["unqualified_value"])


class CommitGate:
    def __init__(self, table=None, threshold=0.08, prior=(1.0, 6.0), remaining=None,
                 backoff_strength=None, remaining_fractions=None):
        self.table = table or {}          # key -> [wrong, total]
        self.threshold = threshold        # lambda: commit if p_wrong < lambda x expected remaining share
        self.prior = prior                # Beta prior (wrong, right) for unseen keys
        self.remaining = remaining or {}  # fields mentioned -> mean words still to come
        self.backoff_strength = backoff_strength
        self.remaining_fractions = remaining_fractions or {}

    @classmethod
    def load(cls, path=GATE_PATH):
        try:
            data = json.loads(Path(path).read_text())
            return cls(data["table"], data["threshold"], tuple(data.get("prior", (1.0, 6.0))),
                       data.get("remaining"), data.get("backoff_strength"), data.get("remaining_fractions"))
        except (OSError, ValueError, KeyError):
            return cls()

    def save(self, path=GATE_PATH, meta=None):
        Path(path).write_text(json.dumps({"table": self.table, "threshold": self.threshold,
                                          "remaining": self.remaining,
                                          "remaining_fractions": self.remaining_fractions,
                                          "prior": list(self.prior),
                                          "backoff_strength": self.backoff_strength,
                                          "meta": meta or {}}, indent=1) + "\n")

    def p_wrong(self, f):
        if not eligible(f):
            return 1.0
        a, b = self.prior
        if self.backoff_strength is None:
            w, n = self.table.get(key_of(f), (0, 0))
            return (w + a) / (n + a + b)
        parent_risk, strength = a / (a + b), a + b
        for key in risk_keys(f):
            w, n = self.table.get(key, (0, 0))
            parent_risk = (w + strength * parent_risk) / (n + strength)
            strength = self.backoff_strength
        return parent_risk

    def remaining_share(self, f):
        key = str(min(f["mentioned"], 5))
        rem = self.remaining.get(key, 3.0)
        share = rem / (f["t"] + rem)
        # Blend the word-count estimate with a fraction that transfers across speaking paces.
        return (share + self.remaining_fractions.get(key, share)) / 2

    def should_commit(self, f, p_wrong):
        """Commit when the expected gain beats the expected loss: roughly
        (1 - p) x 0.6 x share  >  p x 1.0, with lambda absorbing the option value of waiting."""
        return eligible(f) and p_wrong < self.threshold * self.remaining_share(f)
