"""Incremental filter parser: the words heard so far -> a belief about each filter.

Every call re-reads the whole prefix (requests are ~13 words, so this is microseconds) and returns
one Mention per field: the value, where it was said, and whether it is still *open*, i.e. the
speaker could be in the middle of saying it ("under two…" may become "two thousand").
The last mention of a field wins, which is how corrections ("black, oops, grey"), "or rather"
and late constraints resolve; a mention right after "not" is ignored.
"""
import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from . import lexicon as L

FIELDS = ("category", "colour", "size", "brand", "max_price")
_HESITATION = re.compile(r"(?:u+h+|u+m+|e+r+|h+m+)")
_PUNCT = ".,!?;:\"'()[]{}…"


@dataclass
class Token:
    text: str            # normalised form used for matching
    word: int            # 0-based index of the word it came from
    comma: bool = False  # the word ended with a pause mark (",", ".", "—")
    num: Optional[float] = None    # numeric value if the token is a digit literal
    currency: bool = False


@dataclass
class Mention:
    field: str
    value: object
    start: int           # first word index
    end: int             # last word index
    open: bool = False   # may still change as more words arrive
    weak: bool = False   # inferred without a cue word (e.g. a bare "9")


@dataclass
class Reading:
    filters: Dict[str, Mention] = field(default_factory=dict)
    mentions: List[Mention] = field(default_factory=list)
    corrections: List[int] = field(default_factory=list)   # ending word of each correction cue
    late_markers: List[int] = field(default_factory=list)
    n_words: int = 0
    last_word: str = ""
    correction_prefix: bool = False

    def values(self, include_open=False):
        return {f: m.value for f, m in self.filters.items() if include_open or not m.open}


def _norm_word(raw, idx):
    """One raw word -> one or two tokens."""
    w = raw.strip()
    comma = bool(re.search(r"[,.;:!?—–-]$", w))
    w = w.lower().strip(_PUNCT + "—–")
    currency = False
    if w.startswith("₹"):
        currency, w = True, w[1:]
    if w.endswith("/-"):
        currency, w = True, w[:-2]
    m = re.fullmatch(r"(?:rs\.?|inr)(\d[\d,]*(?:\.\d+)?k?)", w)
    if m:
        currency, w = True, m.group(1)
    m = re.fullmatch(r"(\d[\d,]*(?:\.\d+)?)(k)?", w)
    if m and w not in ("",):
        digits = m.group(1).replace(",", "")
        try:
            val = float(digits)
        except ValueError:
            val = None
        if val is not None:
            if m.group(2):
                val *= 1000
            return [Token(w, idx, comma, num=val, currency=currency)]
    if w == "":
        return [Token("", idx, comma)]
    return [Token(w, idx, comma, currency=currency)]


_SUFFIXES = ("coloured", "colored", "colour", "color", "sized", "shade", "toned", "tone")


_HYPHENS = str.maketrans("‐‑", "--")


def _split_hyphen(raw):
    """'Grey-coloured' -> ['Grey', 'coloured'], 'UK-9' -> ['UK', '9']; keeps 't-shirt', 'flip-flops'."""
    if "‐" in raw or "‑" in raw:
        raw = raw.translate(_HYPHENS)
    core = raw.strip(_PUNCT)
    if "-" not in core or re.fullmatch(r"[\d,.]+/-", core) or core.endswith("/-"):
        return [raw]
    low = core.lower()
    if low in _KEEP_HYPHEN:
        return [raw]
    parts = [x for x in core.split("-") if x]
    if len(parts) < 2:
        return [raw]
    tail = raw[len(raw.rstrip(_PUNCT)):]   # keep trailing punctuation on the last part
    return parts[:-1] + [parts[-1] + tail]


_KEEP_HYPHEN = {"t-shirt", "t-shirts", "flip-flops", "flip-flop", "tee-shirt", "off-white", "x-large",
                "xx-large", "x-small", "button-down", "one-piece", "over-ear", "wrist-watch", "navy-blue",
                "olive-green"}


_GLUED_SIZE = re.compile(r"(?i)^(uk|eu|us|w|sz|size)(\d{1,2})$|^(\d{1,2})(uk|eu|us|w)$")


def _split_glued_size(raw):
    """'UK8' -> ['UK', '8'], '9UK' -> ['9', 'UK'], '34W' / 'W34' -> ['34', 'W'] / ['W', '34']."""
    core = raw.strip(_PUNCT)
    m = _GLUED_SIZE.match(core)
    if not m:
        return [raw]
    tail = raw[len(raw.rstrip(_PUNCT)):]
    head = raw[:len(raw) - len(raw.lstrip(_PUNCT))]
    a, b = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
    return [head + a, b + tail]


def tokenize(words):
    toks = []
    for i, raw in enumerate(words):
        for piece in _split_hyphen(raw):
            for part in _split_glued_size(piece):
                toks.extend(_norm_word(part, i))
    # "Grey-coloured", "M sized", "in a grey shade": the suffix word carries no value
    return [t for t in toks if t.text not in _SUFFIXES]


class Parser:
    def __init__(self, catalogue_values):
        """catalogue_values: {'category': set, 'colour': set, 'brand': set, 'size': set}."""
        self.sizes = {s.upper(): s for s in catalogue_values["size"] if s}
        self.num_sizes = {s for s in catalogue_values["size"] if s.isdigit()}
        self.size_tens = {int(s) // 10 * 10 for s in self.num_sizes if int(s) >= 20 and int(s) % 10}
        self.brands = {b.lower(): b for b in catalogue_values["brand"]}
        self.phrases = {}   # tuple(tokens) -> (field, value)
        for cat, forms in L.CATEGORY_FORMS.items():
            if cat in catalogue_values["category"]:
                for f in forms + [cat]:
                    self.phrases[tuple(f.split())] = ("category", cat)
        for col, forms in L.COLOUR_FORMS.items():
            if col in catalogue_values["colour"]:
                for f in forms + [col]:
                    self.phrases[tuple(f.split())] = ("colour", col)
        for size, forms in L.LETTER_SIZE_FORMS.items():
            if size in self.sizes:
                for f in forms:
                    self.phrases[tuple(f.split())] = ("size", self.sizes[size])
        for b_low, b in self.brands.items():
            self.phrases[tuple(b_low.split())] = ("brand", b)
            if " " in b_low:   # "Kesar" alone already names "Kesar Loom"
                self.phrases[(b_low.split()[0],)] = ("brand", b)
        self.category_compounds = {
            (modifier, head): cat
            for cat, modifiers, heads in L.CATEGORY_COMPOUNDS
            if cat in catalogue_values["category"]
            for modifier in modifiers
            for head in heads
        }
        self.category_modifiers = {modifier for modifier, _ in self.category_compounds}
        self.max_len = max(len(k) for k in self.phrases)
        self.corr = self._index_cues(L.CORRECTION_MARKERS)
        self.correction_prefixes = {
            cue[:n] for cues in self.corr.values() for cue in cues for n in range(1, len(cue))
        }
        self.correction_prefix_length = max(map(len, self.correction_prefixes))
        self.late = self._index_cues(L.LATE_MARKERS)
        self.price_before = [tuple(m.split()) for m in L.PRICE_CUES_BEFORE]
        self.price_after = [tuple(m.split()) for m in L.PRICE_CUES_AFTER]
        self.size_before = set(L.SIZE_CUES_BEFORE)
        self.size_after = set(L.SIZE_CUES_AFTER)
        # Every phrase prefix that is not itself a phrase: the speaker may be mid-phrase.
        self.prefixes = set()
        for k in self.phrases:
            for n in range(1, len(k)):
                self.prefixes.add(k[:n])

    # ---------------------------------------------------------------- numbers
    def _is_numberish(self, toks, i):
        t = toks[i].text
        if toks[i].num is not None:
            return True
        if t in L.MULTIPLIERS or t in L.FRACTION_PREFIX or t in L.FRACTION_WORDS:
            return True
        if t in L.UNITS:
            if t in L.AMBIGUOUS_UNITS:   # "do you have" / "ek aur baat": need a multiplier next
                nxt = toks[i + 1].text if i + 1 < len(toks) else None
                return nxt in L.MULTIPLIERS
            return True
        return False

    @staticmethod
    def _value(span):
        """Number words -> value. Handles 'forty five hundred', 'two thousand five hundred',
        'saadhe teen hazaar', 'dedh hazaar', '1.5k', '2 k'."""
        total, cur, frac = 0.0, 0.0, 0.0
        for tok in span:
            t = tok.text
            if tok.num is not None:
                cur += tok.num
            elif t in L.UNITS:
                cur += L.UNITS[t]
            elif t in L.FRACTION_WORDS:
                cur += L.FRACTION_WORDS[t]
            elif t in L.FRACTION_PREFIX:
                frac += L.FRACTION_PREFIX[t]
            elif t in L.MULTIPLIERS:
                mult = L.MULTIPLIERS[t]
                base = (cur or 1) + frac
                frac = 0.0
                if mult == 100:
                    cur = base * 100
                else:
                    total += base * mult
                    cur = 0.0
        return int(round(total + cur + frac))

    def _matches(self, toks, i, cues):
        """Does a cue phrase end at token i (inclusive)?"""
        for cue in cues:
            n = len(cue)
            if i - n + 1 >= 0 and tuple(t.text for t in toks[i - n + 1:i + 1]) == cue:
                return True
        return False

    def _starts(self, toks, i, cues):
        for cue in cues:
            n = len(cue)
            if tuple(t.text for t in toks[i:i + n]) == cue:
                return True
        return False

    @staticmethod
    def _index_cues(cues):
        indexed = defaultdict(list)
        for cue in cues:
            words = tuple(cue.split())
            indexed[words[0]].append(words)
        for phrases in indexed.values():
            phrases.sort(key=len, reverse=True)
        return indexed

    def _correction_end(self, toks, i):
        token = toks[i]
        if token.text == "no":
            if not token.comma and i + 1 < len(toks) and toks[i + 1].text == "more":
                return None  # "no more than" introduces a price limit
            if i + 2 < len(toks) and toks[i + 1].text == "i" and toks[i + 2].text in L.INTENT_VERBS:
                return toks[i + 2].word
            if token.comma or (i > 0 and _HESITATION.fullmatch(toks[i - 1].text)):
                return token.word
        if token.text in ("nahi", "nahin") and i >= 2 and toks[i - 2].text == "se" \
                and toks[i - 1].text in ("upar", "zyada", "jyaada"):
            return None  # "₹1200 se upar nahi" is a ceiling
        for cue in self.corr.get(token.text, ()):
            if self._starts(toks, i, (cue,)):
                return toks[i + len(cue) - 1].word
        return None

    def _category_compound(self, toks, i):
        """Match a product head to its closest modifier within the same phrase."""
        modifier = toks[i].text
        if modifier not in self.category_modifiers:
            return None
        for j in range(i + 1, len(toks)):
            if toks[j - 1].comma:
                break
            word = toks[j].text
            category = self.category_compounds.get((modifier, word))
            if category is not None:
                return j - i + 1, ("category", category)
            if word in self.category_modifiers:
                modifier = word
            elif word not in L.CATEGORY_MODIFIER_LINKS:
                break
        return None

    # ---------------------------------------------------------------- main
    def read(self, words):
        toks = tokenize(words)
        n = len(toks)
        r = Reading(n_words=len(words), last_word=words[-1] if words else "")
        last_word = len(words) - 1
        if toks and toks[-1].word == last_word:
            tail = toks[-1].text
            r.correction_prefix = bool(_HESITATION.fullmatch(tail)) or any(
                tuple(t.text for t in toks[-k:]) in self.correction_prefixes
                for k in range(1, min(n, self.correction_prefix_length) + 1)
            )
        i = 0
        while i < n:
            t = toks[i]
            if not t.text:
                i += 1
                continue
            # Record the end of a revision cue so commitments wait for its replacement.
            correction = self._correction_end(toks, i)
            if correction is not None:
                r.corrections.append(correction)
            for cue in self.late.get(t.text, ()):
                if self._starts(toks, i, (cue,)):
                    r.late_markers.append(t.word)
            # numbers
            if self._is_numberish(toks, i):
                j = self._explicit_size_end(toks, i)
                if j is None:
                    j = i
                    while j + 1 < n and not toks[j].comma and (
                        self._is_numberish(toks, j + 1) or (
                            toks[j + 1].text in ("and", "a") and j + 2 < n
                            and self._is_numberish(toks, j + 2)
                            and (toks[j + 2].text in L.MULTIPLIERS or toks[j + 2].text in L.UNITS)
                        )
                    ):
                        j += 1
                span = [x for x in toks[i:j + 1] if x.text not in ("and", "a")]
                self._number(toks, i, j, span, r, last_word)
                i = j + 1
                continue
            # lexicon phrases, longest first
            hit = None
            for k in range(min(self.max_len, n - i), 0, -1):
                key = tuple(x.text for x in toks[i:i + k])
                if key in self.phrases:
                    hit = (k, self.phrases[key])
                    break
            if hit is None or hit[1][0] == "category":
                compound = self._category_compound(toks, i)
                if compound and (hit is None or compound[0] > hit[0]):
                    hit = compound
            if hit is None:
                b = self._fuzzy_brand(t.text)
                if b:
                    hit = (1, ("brand", b))
            if hit:
                k, (fld, val) = hit
                end_tok = toks[i + k - 1]
                negated = i > 0 and toks[i - 1].text in ("not", "except", "without", "but")
                # a phrase that ends the prefix and could still grow into a longer phrase
                key = tuple(x.text for x in toks[i:i + k])
                growing = end_tok.word == last_word and key in self.prefixes
                # A spelled-out size adjective can modify a non-product noun.
                if fld == "size" and k == 1 and t.text in ("small", "medium", "large"):
                    next_word = toks[i + 1].text if i + 1 < n and not t.comma else None
                    if next_word in L.NON_SIZE_HEADS:
                        i += k
                        continue
                if not negated:
                    m = Mention(fld, val, t.word, end_tok.word, open=growing and fld == "category"
                                and self._category_may_change(key))
                    self._set(r, m)
                i += k
                continue
            # pending multi-word size ("extra" / "double") or category prefix ("track", "wrist")
            if t.word == last_word and (t.text in L.SIZE_PENDING or (t.text,) in self.prefixes):
                pass
            i += 1
        return r

    def _category_may_change(self, key):
        # "running" -> "running shoes" (same); "hooded" -> "hooded sweatshirt" (same); any
        # longer phrase starting with key that maps to a *different* value makes this open.
        val = self.phrases.get(key)
        for k, v in self.phrases.items():
            if len(k) > len(key) and k[:len(key)] == key and v != val:
                return True
        return False

    def _fuzzy_brand(self, w):
        if len(w) < 5 or not w.isalpha():
            return None
        for b_low, b in self.brands.items():
            first = b_low.split()[0]
            if abs(len(first) - len(w)) <= 1 and _edit1(first, w):
                return b
        return None

    def _set(self, r, m):
        r.mentions.append(m)
        r.filters[m.field] = m

    def _size_before(self, toks, i):
        return (i > 0 and toks[i - 1].text in self.size_before) or (
            i > 1 and toks[i - 1].text in ("is", "of", "a", "an")
            and toks[i - 2].text in self.size_before)

    def _explicit_size_end(self, toks, i):
        """Separate a cued size from an adjacent amount, as in size 11 followed by 1500."""
        if not self._size_before(toks, i):
            return None
        token = toks[i]
        first = self._value([token])
        if first in self.size_tens and token.text in L.UNITS and not token.comma and i + 1 < len(toks):
            unit = L.UNITS.get(toks[i + 1].text, 0)
            next_is_multiplier = i + 2 < len(toks) and toks[i + 2].text in L.MULTIPLIERS
            if 0 < unit < 10 and str(first + unit) in self.num_sizes and not next_is_multiplier:
                return i + 1
        return i if str(first) in self.num_sizes else None

    def _number(self, toks, i, j, span, r, last_word):
        value = self._value(span)
        has_mult = any(x.text in L.MULTIPLIERS for x in span)
        ends_prefix = toks[j].word == last_word
        standalone_literal = len(span) == 1 and span[0].num is not None
        size_cue = self._size_before(toks, i) or \
                   (j + 1 < len(toks) and toks[j + 1].text in self.size_after)
        price_cue = (i > 0 and (self._matches(toks, i - 1, self.price_before) or toks[i].currency)) or \
                    (j + 1 < len(toks) and self._starts(toks, j + 1, self.price_after)) or \
                    any(x.currency for x in span)
        # A size cue right before wins ("size 9", "UK 10"), unless the number is obviously a price.
        if size_cue and not has_mult and value < 100 and str(value) in self.num_sizes:
            tens_word = len(span) == 1 and span[0].text in L.UNITS and value in self.size_tens
            self._set(r, Mention("size", str(value), toks[i].word, toks[j].word,
                                 open=ends_prefix and not toks[j].comma and (value < 10 or tens_word)))
            return
        if has_mult or value >= 100 or price_cue:
            if value < 100:      # "under two" — the rest of the number has not arrived yet
                if ends_prefix:
                    self._set(r, Mention("max_price", value, toks[i].word, toks[j].word, open=True))
                return
            open_ = ends_prefix and not standalone_literal and not toks[j].comma
            self._set(r, Mention("max_price", value, toks[i].word, toks[j].word, open=open_))
            return
        if str(value) in self.num_sizes:     # a bare "9" after "running shoes"
            self._set(r, Mention("size", str(value), toks[i].word, toks[j].word,
                                 open=ends_prefix, weak=True))


def _edit1(a, b):
    """True if a and b are within one edit (insert, delete, substitute, adjacent swap)."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [k for k in range(len(a)) if a[k] != b[k]]
        if len(diff) == 1:
            return True
        return len(diff) == 2 and diff[1] == diff[0] + 1 and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]]
    if len(a) > len(b):
        a, b = b, a
    for k in range(len(b)):
        if b[:k] + b[k + 1:] == a:
            return True
    return False
