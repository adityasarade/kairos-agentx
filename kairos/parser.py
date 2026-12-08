"""Incremental filter parser: the words heard so far -> a belief about each filter.

Every call re-reads the whole prefix (requests are ~13 words, so this is microseconds) and returns
one Mention per field: the value, where it was said, and whether it is still *open*, i.e. the
speaker could be in the middle of saying it ("under two…" may become "two thousand").
Later mentions resolve corrections and late constraints. An approximate spelling only
replaces an exact value when the shopper signals a revision.
"""
import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from . import lexicon as L

FIELDS = ("category", "colour", "size", "brand", "max_price")
_HESITATION = re.compile(r"(?:u+h+|u+m+|e+r+|h+m+)")
_PUNCT = ".,!?;:\"'()[]{}…"
_MAX_AMOUNT = 10**12
_FILLER = set("""above about after again also and any are back best both bring buy came can
                check close could day deal did does down each else even feel find first for
                from give goes good got have help here hey high home how just know last less
                like look made make many mark mean more most much must near need next nice
                none note okay once only open other over part pick plan play price pull push
                real really right said same save say see send show side some soon sure take
                tell than that them then there these they thing this time today too town
                try turn very wala wale wali want was way wear week well went were what when
                where which white who will wish with work would yeah year yes your""".split())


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
    fuzzy: bool = False


@dataclass
class Reading:
    filters: Dict[str, Mention] = field(default_factory=dict)
    mentions: List[Mention] = field(default_factory=list)
    corrections: List[int] = field(default_factory=list)   # ending word of each correction cue
    late_markers: List[int] = field(default_factory=list)
    n_words: int = 0
    last_word: str = ""
    correction_prefix: bool = False
    pending_value: bool = False
    unqualified_amount: bool = False

    def values(self, include_open=False):
        return {f: m.value for f, m in self.filters.items() if include_open or not m.open}


def _norm_word(raw, idx):
    """Normalize one token, keeping currency and original word offsets."""
    w = raw.strip()
    comma = bool(re.search(r"[,.;:!?—–-]$", w))
    w = w.lower().strip(_PUNCT + "—–")
    currency = False
    if w == "rs" and raw.lower().strip() == "rs.":
        comma = False
    if w.startswith("₹") and len(w) > 1:
        currency, w = True, w[1:]
    if w.endswith("/-"):
        currency, w = True, w[:-2]
    m = re.fullmatch(r"(?:rs\.?|inr)(\d[\d,]*(?:\.\d+)?k?)", w)
    if m:
        currency, w = True, m.group(1)
    m = re.fullmatch(r"(\d[\d,]*(?:\.\d+)?)(k)?", w)
    if m:
        digits = m.group(1).replace(",", "")
        # A cap larger than this is already above any meaningful retail budget.
        val = min(float(digits), _MAX_AMOUNT)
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
        self.max_len = max(map(len, self.phrases), default=1)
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
        self.value_prompts = {
            parts[:length] for prompt in L.VALUE_PROMPTS for parts in (tuple(prompt.split()),)
            for length in range(1, len(parts) + 1)
        }
        self.prompt_length = max(map(len, self.value_prompts))
        # Every phrase prefix that is not itself a phrase: the speaker may be mid-phrase.
        self.prefixes = set()
        for k in self.phrases:
            for n in range(1, len(k)):
                self.prefixes.add(k[:n])
        # Use catalogue names and ordinary singular/plural forms as spelling seeds.
        # Broad synonyms remain exact matches to limit accidental matches on prose.
        spelling_phrases = {
            tuple(value.lower().split())
            for field in ("category", "colour", "brand") for value in catalogue_values[field]
        }
        for category, forms in L.CATEGORY_FORMS.items():
            if category in catalogue_values["category"]:
                nouns = category.replace("-", "").split()
                for form in forms:
                    if form.replace("-", "").split() in (
                        nouns, [word.removesuffix("s") for word in nouns],
                        nouns[:-1] + [nouns[-1].removesuffix("es")]
                    ):
                        spelling_phrases.add(tuple(form.split()))
        spelling_phrases.update(key for key, value in self.phrases.items() if
                                value[0] == "brand" or
                                (value[0] == "colour" and len(key) == 1 and
                                 key[0] in L.FUZZY_COLOUR_FORMS))
        # Include common singulars whose endings change rather than dropping an s.
        spelling_phrases.update(tuple(form.split()) for form in
                                ("hoodie", "dress", "watch", "tshirt", "t shirt", "t shirts")
                                if tuple(form.split()) in self.phrases)
        self.spelling_phrases = {key: self.phrases[key] for key in spelling_phrases
                                 if key in self.phrases}
        protected = (set(L.UNITS) | set(L.MULTIPLIERS) | self.category_modifiers | _FILLER |
                     {word for phrase in self.phrases for word in phrase})
        for cues in (L.CORRECTION_MARKERS, L.LATE_MARKERS, L.SIZE_CUES_BEFORE, L.SIZE_CUES_AFTER,
                     L.PRICE_CUES_BEFORE, L.PRICE_CUES_AFTER):
            protected.update(word for cue in cues for word in cue.split())
        self.spelling_protected = protected
        self.spelling_index = defaultdict(set)
        for key in self.spelling_phrases:
            for word in key:
                if len(word) >= 4:
                    for deletion in _deletions(word):
                        self.spelling_index[deletion].add(word)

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
        total, cur, frac, scale = 0.0, 0.0, 0.0, 1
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
            elif t == "half":
                total += 0.5 * scale
            elif t in L.MULTIPLIERS:
                mult = L.MULTIPLIERS[t]
                scale = mult
                base = (cur or 1) + frac
                frac = 0.0
                if mult == 100:
                    cur = min(base * 100, _MAX_AMOUNT)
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

    def _correction_end(self, toks, i, mention_end):
        token = toks[i]
        if token.text == "no":
            if not token.comma and i + 1 < len(toks) and toks[i + 1].text == "more":
                return None  # "no more than" introduces a price limit
            if i + 2 < len(toks) and toks[i + 1].text == "i" and toks[i + 2].text in L.INTENT_VERBS:
                return toks[i + 2].word
            if (token.comma or (i > 0 and _HESITATION.fullmatch(toks[i - 1].text))
                    or (i > 0 and toks[i - 1].word == mention_end)):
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
            # Determiners can connect a prompt to the value even across word boundaries.
            prompt_end = n - int(tail in ("a", "an", "my", "the", "is", "of") and n > 1)
            r.pending_value = any(
                tuple(t.text for t in toks[prompt_end - k:prompt_end]) in self.value_prompts
                for k in range(1, min(prompt_end, self.prompt_length) + 1)
            )
        i = 0
        mention_end = -1
        while i < n:
            t = toks[i]
            if not t.text:
                i += 1
                continue
            # Record the end of a revision cue so commitments wait for its replacement.
            correction = self._correction_end(toks, i, mention_end)
            if correction is not None:
                r.corrections.append(correction)
            for cue in self.late.get(t.text, ()):
                if self._starts(toks, i, (cue,)):
                    r.late_markers.append(t.word)
            # numbers
            if self._is_numberish(toks, i):
                j = self._explicit_size_end(toks, i)
                if j is None:
                    j = self._number_end(toks, i)
                span = [x for x in toks[i:j + 1] if x.text not in ("and", "a")]
                count = len(r.mentions)
                self._number(toks, i, j, span, r, last_word)
                if len(r.mentions) > count:
                    mention_end = r.mentions[-1].end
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
            fuzzy = False
            if hit is None or hit[1][0] in ("brand", "category", "colour"):
                spelling = self._spelling_match(toks, i, hit[0] if hit else 0)
                if spelling is not None:
                    hit = spelling
                    fuzzy = True
            if hit:
                k, (fld, val) = hit
                end_tok = toks[i + k - 1]
                negated = i > 0 and toks[i - 1].text in ("not", "except", "without")
                if i > 1 and toks[i - 1].text == "but" and toks[i - 2].text in ("anything", "everything"):
                    negated = True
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
                                and self._category_may_change(key), fuzzy=fuzzy)
                    self._set(r, m)
                    if r.filters.get(fld) is m:
                        mention_end = m.end
                i += k
                continue
            # pending multi-word size ("extra" / "double") or category prefix ("track", "wrist")
            if t.word == last_word and (t.text in L.SIZE_PENDING or (t.text,) in self.prefixes):
                pass
            i += 1
        if toks and n > 1 and self._is_numberish(toks, n - 2):
            suffix = self._size_after(toks, n - 2) or self._starts(toks, n - 1, self.price_after)
            if suffix:
                r.pending_value = False
        size = r.filters.get("size")
        if size and toks[-1].text == "size" and size.end == last_word - 1:
            r.pending_value = False
        if (toks and toks[-1].word == last_word and toks[-1].num is not None
                and toks[-1].num < 100 and mention_end != last_word):
            r.pending_value = True
        return r

    def _category_may_change(self, key):
        # "running" -> "running shoes" (same); "hooded" -> "hooded sweatshirt" (same); any
        # longer phrase starting with key that maps to a *different* value makes this open.
        val = self.phrases.get(key)
        for k, v in self.phrases.items():
            if len(k) > len(key) and k[:len(key)] == key and v != val:
                return True
        return False

    def _spelling_match(self, toks, i, exact_length):
        # Try longer phrases first, allowing one edited token per phrase.
        for length in range(min(self.max_len, len(toks) - i), exact_length, -1):
            span = toks[i:i + length]
            if any(token.comma for token in span[:-1]):
                continue
            key = tuple(token.text for token in span)
            hits = set()
            for j, word in enumerate(key):
                if len(word) < 3 or len(word) > 24 or not word.isalpha() or word in self.spelling_protected:
                    continue
                options = set()
                for deletion in _deletions(word):
                    options.update(self.spelling_index.get(deletion, ()))
                for option in options:
                    replacement = key[:j] + (option,) + key[j + 1:]
                    if replacement in self.spelling_phrases and _edit1(option, word):
                        hits.add(self.spelling_phrases[replacement])
            if hits:
                return (length, hits.pop()) if len(hits) == 1 else None
        return None

    def _set(self, r, m):
        previous = r.filters.get(m.field)
        if m.fuzzy and previous and not previous.fuzzy:
            last_revision = max(r.corrections, default=-1)
            # A misspelling in a repair can replace the known value. Ordinary trailing prose can't.
            if not previous.end < last_revision < m.start or r.mentions[-1].end >= last_revision:
                return
        r.mentions.append(m)
        r.filters[m.field] = m

    def _size_before(self, toks, i):
        if not i or toks[i - 1].comma:
            return False
        cue = i - 1 if toks[i - 1].text not in ("is", "of", "a", "an") else i - 2
        if cue < 0 or toks[cue].text not in self.size_before:
            return False
        if (cue > 0 and toks[cue].text in self.size_after
                and toks[cue].word == toks[cue - 1].word):
            return False  # the UK in 7UK belongs to 7
        return True

    def _explicit_size_end(self, toks, i):
        """Separate a cued size from an adjacent amount, as in size 11 followed by 1500."""
        if not self._size_before(toks, i):
            return None
        token = toks[i]
        if (token.currency or token.text in L.MULTIPLIERS
                or (i + 1 < len(toks) and not token.comma and toks[i + 1].text in L.MULTIPLIERS)):
            return None
        first = self._value([token])
        if 20 <= first < 100 and token.text in L.UNITS and not token.comma and i + 1 < len(toks):
            unit = L.UNITS.get(toks[i + 1].text, 0)
            next_is_multiplier = i + 2 < len(toks) and toks[i + 2].text in L.MULTIPLIERS
            if 0 < unit < 10 and not next_is_multiplier:
                return i + 1
        return i if 0 < first < 100 else None

    def _number_end(self, toks, start):
        """Keep adjacent values separate unless they form one spoken quantity."""
        end = start
        while end + 1 < len(toks) and not toks[end].comma:
            current, following = toks[end:end + 2]
            after = toks[end + 2].text if end + 2 < len(toks) else ""
            if current.text in L.MULTIPLIERS and following.text == "and":
                unit = end + 3 if after == "a" else end + 2
                if unit < len(toks) and toks[unit].text == "half":
                    return unit
                if unit < len(toks) and self._is_numberish(toks, unit):
                    end = unit
                    continue
            if not self._is_numberish(toks, end + 1) or following.currency:
                break
            if following.text in L.MULTIPLIERS or current.text in L.FRACTION_PREFIX:
                end += 1
            elif current.text in L.MULTIPLIERS and not self._size_after(toks, end + 1):
                end += 1
            elif (L.UNITS.get(current.text, 0) >= 20
                  and 0 < L.UNITS.get(following.text, 0) < 10):
                end += 1
            else:
                break
        return end

    def _size_after(self, toks, i):
        if i + 1 >= len(toks) or toks[i].comma:
            return False
        suffix = toks[i + 1]
        if suffix.text in ("inch", "inches"):
            return i + 2 < len(toks) and toks[i + 2].text == "waist"
        if suffix.text not in self.size_after:
            return False
        if (suffix.word != toks[i].word and i + 2 < len(toks)
                and suffix.text in ("size", "uk", "eu", "us")
                and self._is_numberish(toks, i + 2)):
            return False
        return True

    def _number(self, toks, i, j, span, r, last_word):
        value = self._value(span)
        has_mult = any(x.text in L.MULTIPLIERS for x in span)
        ends_prefix = toks[j].word == last_word
        standalone_literal = len(span) == 1 and span[0].num is not None
        size_cue = self._size_before(toks, i) or self._size_after(toks, j)
        currency = any(x.currency for x in span)
        cue = i - 1
        if cue >= 0 and toks[cue].text in ("is", "of") and not toks[cue].comma:
            cue -= 1
        price_before = cue >= 0 and not toks[cue].comma and self._matches(toks, cue, self.price_before)
        suffix_starts_amount = (j + 2 < len(toks) and toks[j + 1].text in ("rs", "inr", "rupees")
                                and self._is_numberish(toks, j + 2))
        price_after = (not toks[j].comma and not suffix_starts_amount
                       and self._starts(toks, j + 1, self.price_after))
        if size_cue and not has_mult and not currency and value < 100:
            tens_word = len(span) == 1 and span[0].text in L.UNITS and value in self.size_tens
            open_ = ends_prefix and not toks[j].comma and (value < 10 or tens_word)
            self._set(r, Mention("size", str(value), toks[i].word, toks[j].word,
                                 open=open_))
            return
        if has_mult or value >= 100 or currency or price_before or price_after:
            # A small spoken number after a broad cue can be an article ("for one ...").
            if (value < 100 and not currency and not standalone_literal and not ends_prefix
                    and (not price_before or toks[cue].text in ("for", "only", "around"))
                    and not (price_after and toks[j + 1].text in ("rupees", "rupee", "rs", "tak"))):
                return
            open_ = ends_prefix and (not standalone_literal or value < 100) and not toks[j].comma
            # Give a bare cap time to acquire a currency or scale when it is the
            # only new clue separating similar products.
            r.unqualified_amount = (ends_prefix and not toks[j].comma and standalone_literal and not currency
                                    and not toks[j].text.endswith("k")
                                    and not (price_before and toks[cue].text in ("rs", "inr", "₹")))
            self._set(r, Mention("max_price", value, toks[i].word, toks[j].word, open=open_))
            return
        if str(value) in self.num_sizes:     # a bare "9" after "running shoes"
            self._set(r, Mention("size", str(value), toks[i].word, toks[j].word,
                                 open=ends_prefix, weak=True))


def _deletions(word):
    yield word
    for i in range(len(word)):
        yield word[:i] + word[i + 1:]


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
