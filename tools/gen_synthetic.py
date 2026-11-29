#!/usr/bin/env python3
"""Generate catalogue-backed Anticipatory Commerce requests and audit dev word offsets."""

import argparse
from collections import Counter, defaultdict
import importlib.util
import json
from pathlib import Path
import random
import re
import sys
from typing import NamedTuple


STARTER_KIT = Path(__file__).resolve().parents[1] / "starter_kit"
FIELDS = ("category", "colour", "size", "brand", "max_price")
FOOTWEAR = ("running shoes", "sneakers", "sandals")

# Joint distributions measured on the 300 dev requests.
TAG_COUNTS = {
    (): 177,
    ("correction",): 51,
    ("late_constraint",): 47,
    ("code_mixed",): 18,
    ("code_mixed", "correction"): 4,
    ("code_mixed", "late_constraint"): 3,
}
OMISSION_COUNTS = {
    (): 180,
    ("max_price",): 51,
    ("size",): 30,
    ("brand",): 23,
    ("brand", "max_price"): 8,
    ("size", "max_price"): 5,
    ("size", "brand"): 3,
}

CATEGORIES_A = {
    "running shoes": ("running shoes", "runners", "jogging shoes", "running sneakers"),
    "sneakers": ("sneakers", "casual sneakers", "casual shoes"),
    "sandals": ("sandals", "floaters", "slides"),
    "t-shirts": ("t-shirt", "tee", "tshirt", "t shirt"),
    "shirts": ("shirt", "casual shirt"),
    "jeans": ("jeans", "pair of jeans", "denims"),
    "dresses": ("dress",),
    "kurtas": ("kurta",),
    "hoodies": ("hoodie", "hooded sweatshirt"),
    "jackets": ("jacket",),
    "track pants": ("track pants", "trackpants", "joggers"),
    "backpacks": ("backpack", "bag pack", "rucksack"),
    "caps": ("cap",),
    "headphones": ("headphones", "headset"),
    "watches": ("watch", "wrist watch", "wristwatch"),
    "wallets": ("wallet",),
}
# Prefer a modified form when a bare synonym could describe another category.
CATEGORIES_B = {
    "running shoes": ("running trainers", "trainers for running"),
    "sneakers": ("casual trainers", "everyday sneakers"),
    "sandals": ("chappals", "open-toe sandals"),
    "t-shirts": ("tee shirt", "T-shirts"),
    "shirts": ("button-up shirt", "button-front shirt"),
    "jeans": ("denim jeans", "denim trousers"),
    "dresses": ("one-piece dress", "dresses"),
    "kurtas": ("kurta top", "kurtas"),
    "hoodies": ("sweatshirt with a hood", "hoodies"),
    "jackets": ("outerwear jacket", "jackets"),
    "track pants": ("training track bottoms", "track bottoms"),
    "backpacks": ("school backpack", "two-strap backpack"),
    "caps": ("baseball cap", "peaked cap"),
    "headphones": ("headphone set", "audio headphones"),
    "watches": ("wrist timepiece", "watches"),
    "wallets": ("billfold", "wallets"),
}
TYPOS_B = {"sneakers": "sneekers", "hoodies": "hodie"}
CATEGORIES_C = {
    "running shoes": ("shoes for running", "jogging footwear"),
    "sneakers": ("sneakers for casual wear", "casual-wear sneakers"),
    "sandals": ("pair of sandals", "open-toed sandals"),
    "t-shirts": ("tees", "tee top"),
    "shirts": ("buttoned shirt", "shirt with buttons"),
    "jeans": ("pair of denim jeans", "jeans in denim"),
    "dresses": ("frock", "one-piece frock"),
    "kurtas": ("kurtha", "traditional kurta"),
    "hoodies": ("hooded sweat top", "hoodie top"),
    "jackets": ("outer-layer jacket", "jacket to wear on top"),
    "track pants": ("tracksuit bottoms", "tracksuit trousers"),
    "backpacks": ("backpack with shoulder straps", "bag I can wear as a backpack"),
    "caps": ("cap with a brim", "brimmed cap"),
    "headphones": ("headphones with a headband", "headband-style headphones"),
    "watches": ("watch for the wrist", "wrist-worn watch"),
    "wallets": ("wallet for cards", "wallet to hold cards"),
}
TYPOS_C = {"sneakers": "sneakrs", "t-shirts": "t-shrt", "shirts": "shrit",
           "jackets": "jaket", "backpacks": "backpak", "headphones": "headphnes"}
CATEGORIES_D = {
    "running shoes": ("run-training shoes", "trainers for my runs"),
    "sneakers": ("streetwear trainers", "daily-wear kicks"),
    "sandals": ("summer sandals", "sandals with open toes"),
    "t-shirts": ("jersey tee", "tee for daily wear"),
    "shirts": ("button-through shirt", "woven button shirt"),
    "jeans": ("denim pants", "jean trousers"),
    "dresses": ("single-piece dress", "dress in a one-piece cut"),
    "kurtas": ("kurta-style top", "desi kurta"),
    "hoodies": ("hooded jumper", "sweatshirt with the hood"),
    "jackets": ("layering jacket", "jacket for layering"),
    "track pants": ("training joggers", "sports tracks"),
    "backpacks": ("day rucksack", "bag to carry on my back"),
    "caps": ("sun cap", "cap with a peak"),
    "headphones": ("full-size headphones", "headphones that go over the head"),
    "watches": ("wrist timekeeper", "watch to wear on my wrist"),
    "wallets": ("pocket wallet", "money wallet"),
}
CATEGORIES_E = {
    "running shoes": ("jogging trainers", "running footwear"),
    "sneakers": ("everyday trainers", "casual kicks"),
    "sandals": ("summer chappals", "open sandals"),
    "t-shirts": ("regular tee", "casual t-shirt"),
    "shirts": ("button-down shirt", "collared shirt"),
    "jeans": ("denim bottoms", "jean pants"),
    "dresses": ("casual dress", "frock-style dress"),
    "kurtas": ("desi-style kurta", "kurta tunic"),
    "hoodies": ("hoodie sweatshirt", "hooded pullover"),
    "jackets": ("regular jacket", "casual outer jacket"),
    "track pants": ("jogger pants", "tracksuit pants"),
    "backpacks": ("daypack", "backpack bag"),
    "caps": ("cap with a bill", "casual cap"),
    "headphones": ("headphones with ear cups", "over-the-head headphones"),
    "watches": ("hand watch", "regular wristwatch"),
    "wallets": ("cash wallet", "wallet for cash"),
}
COLOURS_A = {
    "grey": ("gray",),
    "navy": ("navy blue",),
    "olive": ("olive green",),
    "gold": ("golden",),
}
COLOURS_B = {"beige": ("cream",), "navy": ("navy-blue",), "olive": ("olive-green",)}
HINDI_COLOURS_A = {"black": "kaala", "red": "laal", "pink": "gulabi", "brown": "bhura"}
HINDI_COLOURS_B = {"white": "safed", "blue": "neela", "green": "hara", "yellow": "peela",
                   "red": "lal", "black": "kala"}
HINDI_COLOURS_C = {
    "black": "kaale", "white": "safed", "blue": "neele", "green": "hare", "grey": "grey",
    "red": "laal", "yellow": "peele", "pink": "gulabi", "brown": "bhoore",
}
COLOURS_D = {
    "beige": "sandy beige", "black": "jet black", "blue": "true blue", "brown": "earth brown",
    "gold": "gold tone", "green": "leaf green", "grey": "ash grey", "maroon": "wine maroon",
    "navy": "midnight navy", "olive": "dark olive", "pink": "rose pink", "red": "bright red",
    "silver": "silver tone", "tan": "light tan", "white": "snow white", "yellow": "sun yellow",
}
HINDI_COLOURS_D = {
    "black": "koyla jaisa kaala", "blue": "neel jaisa", "gold": "sunehra", "green": "patte jaisa hara",
    "grey": "raakh jaisa grey", "olive": "zaitooni", "pink": "gulab jaisa pink", "red": "surkh laal",
    "silver": "chandi jaisa", "white": "doodh jaisa safed", "yellow": "haldi jaisa peela",
}
COLOURS_E = {
    "beige": ("sand beige", "oatmeal beige"), "black": ("solid black", "pitch black"),
    "blue": ("royal blue", "regular blue"), "brown": ("chocolate brown", "coffee brown"),
    "gold": ("metallic gold", "gold finish"), "green": ("grass green", "deep green"),
    "grey": ("charcoal grey", "smoke grey"), "maroon": ("deep maroon", "burgundy maroon"),
    "navy": ("deep navy", "dark navy blue"), "olive": ("muted olive", "olive drab"),
    "pink": ("soft pink", "light pink"), "red": ("cherry red", "proper red"),
    "silver": ("metallic silver", "silver finish"), "tan": ("saddle tan", "warm tan"),
    "white": ("pure white", "crisp white"), "yellow": ("lemon yellow", "mustard yellow"),
}
HINDI_COLOURS_E = {
    "black": "bilkul kala", "blue": "neela wala", "grey": "slate jaisa grey",
    "navy": "gehra navy", "pink": "halka gulabi", "red": "chamakdar laal",
    "white": "ekdum safed", "yellow": "chamkila peela",
}
ALPHA_SIZES = {
    "XS": "extra small", "S": "small", "M": "medium", "L": "large", "XL": "extra large",
    "XXL": "double XL",
}
HINDI_PRICES_A = {
    1500: "pandrah sau", 1700: "satrah sau", 2500: "dhai hazaar",
    3500: "saadhe teen hazaar", 5000: "paanch hazaar",
}
HINDI_PRICES_B = {1500: "dedh hazaar", 1750: "paune do hazaar", 2000: "do hazaar",
                  2750: "paune teen hazaar", 4000: "chaar hazaar"}
HINDI_PRICES_C = {1000: "ek hazaar", 1500: "pandrah sau", 2000: "do hazaar",
                  2500: "dhai hazaar", 3000: "teen hazaar", 4000: "chaar hazaar"}
HINDI_PRICES_D = {750: "saadhe saat sau", 1250: "sawa hazaar", 2250: "sawa do hazaar",
                  3250: "sawa teen hazaar", 4500: "saadhe chaar hazaar"}
HINDI_PRICES_E = {
    500: "aadha hazaar", 700: "saat sau rupaye", 850: "saade aath sau",
    900: "nau sau rupay", 1400: "chaudah sau", 1800: "atharah sau",
    2200: "baaees sau", 2400: "chaubees sau", 2800: "atthais sau",
    5500: "saade paanch hazaar", 6000: "chhe hazaar",
}
HINDI_PRICES = {"A": HINDI_PRICES_A, "B": HINDI_PRICES_B, "C": HINDI_PRICES_C,
                "D": HINDI_PRICES_D, "E": HINDI_PRICES_E}

OPENERS_A = (
    "show me", "looking for", "I need", "get me", "can you find me", "I'm looking for",
    "do you have", "I'd like", "hi, I want", "hey, do you have any", "",
)
OPENERS_B = (
    "could I get", "need to buy", "please pull up", "can I order", "I'm shopping for",
    "any stock of", "got any", "hello, I'm after", "umm, need", "stock check for",
    "shopping for", "I'd order", "", "",
)
OPENERS_C = (
    "pls help me find", "looking out for", "searching for", "could you look up",
    "hi, could you check for", "I'd go for", "can you suggest", "trying to find",
    "have you got any", "can I see some", "", "",
)
OPENERS_D = (
    "could you point me to", "any chance you carry", "help me pick out",
    "could you shortlist", "I'm in the market for", "can you dig out", "", "",
)
OPENERS_E = (
    "can you look for", "I could use", "any chance of", "right, so I need",
    "um, let me see", "I wanted to check for", "can you bring up", "", "", "", "",
)
HINDI_FRAMES_A = (
    ("mujhe", "chahiye"), ("mere liye", "dikhao na"), ("kya aapke paas", "milega?"),
    ("bhaiya, dikhao", ""), ("ek", "chahiye please"),
)
HINDI_FRAMES_B = (
    ("mere ko", "dikha do"), ("bhai, zara", "dikhaoge?"),
    ("aap", "dikha sakte ho?"), ("zara dekhna", "mil sakta hai?"),
)
HINDI_FRAMES_C = (
    ("bhaiya ek", "dikha dena"), ("zara options dikhana", ""),
    ("mere liye dekh lo", ""), ("", "kuch dikha do"),
    ("suniyega", "mil jayega kya?"), ("", "inmein kya milega?"),
)
HINDI_FRAMES_D = (
    ("zara shortlist karna:", ""), ("ek option bata dena:", ""),
    ("stock mein mile toh batana:", ""), ("", "iska stock bata dena"),
)
HINDI_FRAMES_E = (
    ("accha, ek baar check karna:", ""), ("haan ji, zara yeh dekhna:", ""),
    ("aap search karoge zara?", ""), ("bhaiya, yeh wala dekhna:", ""),
    ("", "stock mein ho toh bolna"), ("", "mil raha hai kahin?"),
)
ENDINGS_A = ("please", "if you have it", "as a gift", "need it this week", "thanks", "thank you")
ENDINGS_B = (
    "if there's stock", "for pickup today", "if that's available", "please check",
)
ENDINGS_C = ("what have you got?", "send me an option", "anything like that?",
             "if you can find one", "could you check for me?")
ENDINGS_D = ("send over a match", "a shortlist would help", "share what's in stock",
             "just checking what you carry")
ENDINGS_E = ("just browsing today", "it's a small present", "for gifting",
             "can you send a link?", "nothing urgent", "for regular use")
CORRECTIONS_A = ("oops,", "sorry,", "I mean", "no wait,", "make that", "wait, I meant")
CORRECTIONS_B = ("scratch that,", "actually, sorry,", "correction:", "my bad,", "hang on,")
CORRECTIONS_C = ("err no,", "wait actually", "uhh I mean", "let me rephrase,",
                 "hold on, I meant", "no no, I want")
CORRECTIONS_D = ("swap that out:", "change that bit:", "skip that bit:", "cross that out:")
CORRECTIONS_E = ("ah wait,", "hang on a sec,", "no, one sec,", "I got that wrong,")
END_CORRECTIONS_A = ("no, change that to", "actually, make it", "sorry, I meant", "wait, I meant")
END_CORRECTIONS_B = ("correction:", "scratch that", "my bad,", "revising that:")
END_CORRECTIONS_D = ("change of mind:", "I've changed my pick:", "on second thought,",
                     "quick change from my side:")
END_CORRECTIONS_E = ("actually I got that wrong.", "quick edit:",
                     "I need to correct one thing:", "just changing this bit:")
HINDI_CORRECTIONS_A = ("nahi,", "matlab")
HINDI_CORRECTIONS_B = ("nahi nahi,", "ek second, mera matlab")
HINDI_CORRECTIONS_C = ("galat bola,", "arre ruko,", "nahi ji, change karo")
HINDI_CORRECTIONS_D = ("yeh wala hatao,", "isko badal do:", "choice badalni hai:")
HINDI_CORRECTIONS_E = ("arre nahi, ek minute:", "bolne mein galti hui:", "nahi woh nahi,")
LATE_A = ("oh, and", "also,", "one more thing,", "and make sure it's")
LATE_B = ("btw,", "almost forgot,", "PS:", "and oh,", "one last detail:")
LATE_C = ("oh also", "forgot to mention,", "one thing more,", "just remembered,",
          "one detail I missed:")
LATE_D = ("before you shortlist:", "small rider:", "before you look it up:",
          "just to narrow it down:", "my other requirement:")
LATE_E = ("I should add:", "while I remember,", "nearly left this out,",
          "there's one detail:", "quick extra detail:")
HINDI_LATE_A = ("aur haan,", "ek aur baat,")
HINDI_LATE_B = ("bas ek cheez aur,", "aur haan, ye bhi:")
HINDI_LATE_C = ("aur ek cheez,", "batana bhool gaya,", "haan ji, ek baat aur:")
HINDI_LATE_D = ("filter lagate waqt:", "rukna zara, ek shart hai:", "list banane se pehle:")
HINDI_LATE_E = ("ek cheez reh gayi:", "aur suno zara:", "haan, ye bhi dekh lena:")


class Layout(NamedTuple):
    before: tuple
    after: tuple
    price_first: bool = False


LAYOUTS_A = (
    Layout(("colour", "brand"), ("size", "max_price")),
    Layout(("brand", "colour"), ("max_price", "size")),
    Layout(("colour", "size"), ("brand", "max_price")),
    Layout(("size", "colour"), ("max_price", "brand")),
    Layout((), ("brand", "max_price", "colour", "size")),
    Layout((), ("colour", "size", "max_price", "brand")),
    Layout(("brand",), ("size", "colour", "max_price")),
)
LAYOUTS_B = (
    Layout(("colour",), ("size", "brand"), True),
    Layout(("size", "colour"), ("brand",), True),
    Layout(("size", "colour"), ("max_price", "brand")),
    Layout(("colour",), ("max_price", "brand", "size")),
    Layout(("brand",), ("size", "max_price", "colour")),
    Layout((), ("size", "colour", "max_price", "brand")),
    Layout(("colour",), ("brand", "size"), True),
)
LAYOUTS_C = (
    Layout(("colour",), ("brand", "size", "max_price")),
    Layout(("colour",), ("size", "max_price", "brand")),
    Layout((), ("brand", "colour", "size", "max_price")),
    Layout((), ("size", "colour", "brand", "max_price")),
    Layout((), ("colour", "max_price", "brand", "size")),
    Layout((), ("colour", "brand", "size"), True),
    Layout((), ("size", "brand", "colour"), True),
)
LAYOUTS_D = (
    Layout(("colour",), ("max_price", "size", "brand")),
    Layout((), ("size", "brand", "colour", "max_price")),
    Layout((), ("brand", "max_price", "colour", "size")),
    Layout((), ("colour", "size", "brand", "max_price")),
    Layout((), ("max_price", "colour", "size", "brand")),
    Layout((), ("size", "colour", "brand"), True),
    Layout((), ("brand", "size", "colour"), True),
)

LAYOUTS_E = (
    Layout(("colour",), ("size", "max_price", "brand")),
    Layout(("colour",), ("brand", "size", "max_price")),
    Layout(("colour",), ("size", "brand"), True),
    Layout((), ("brand", "colour", "size", "max_price")),
    Layout((), ("colour", "max_price", "size", "brand")),
    Layout((), ("size", "colour", "brand", "max_price")),
    Layout((), ("brand", "size", "colour"), True),
)


class Candidate(NamedTuple):
    product: dict
    budgets: tuple


def load_search():
    """Import the unmodified starter search without writing starter_kit/__pycache__."""
    spec = importlib.util.spec_from_file_location("starter_search", STARTER_KIT / "search.py")
    module = importlib.util.module_from_spec(spec)
    was_disabled = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    try:
        spec.loader.exec_module(module)
    finally:
        sys.dont_write_bytecode = was_disabled
    return module


def read_dev():
    with (STARTER_KIT / "dev.jsonl").open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def schedule(counts, n, rng):
    """Allocate a joint distribution with largest-remainder rounding, then shuffle."""
    total = sum(counts.values())
    quotas = {key: divmod(weight * n, total) for key, weight in counts.items()}
    order = sorted(quotas, key=lambda key: quotas[key][1], reverse=True)
    extras = set(order[:n - sum(q[0] for q in quotas.values())])
    items = [key for key, (whole, _) in quotas.items() for _ in range(whole + (key in extras))]
    rng.shuffle(items)
    return items


def schedule_categories(counts, groups, omissions_schedule, rng):
    """Preserve dev's category mix within the sized and unsized catalogue groups."""
    categories = [None] * len(omissions_schedule)
    for unsized in (False, True):
        positions = [i for i, omissions in enumerate(omissions_schedule)
                     if ("size" in omissions) == unsized]
        weights = {category: count for category, count in counts.items()
                   if (scope(category) == "unsized") == unsized}
        pending = schedule(weights, len(positions), rng)
        # Reserve the most restricted slots first. Wallets, for example, need a budget.
        positions.sort(key=lambda i: len(groups[omissions_schedule[i]]))
        for i in positions:
            eligible = groups[omissions_schedule[i]]
            index = next(j for j, category in enumerate(pending) if category in eligible)
            categories[i] = pending.pop(index)
    return categories


def candidate_groups(catalogue, omissions):
    """Group rows by the retained equality filters and bound budgets by the next price."""
    fields = tuple(field for field in FIELDS[:-1] if field not in omissions)
    groups = defaultdict(list)
    for product in catalogue:
        groups[tuple(product[field] for field in fields)].append(product)

    candidates = defaultdict(list)
    for key, rows in groups.items():
        if "size" in fields and not key[fields.index("size")]:
            continue
        if "max_price" in omissions:
            if len(rows) == 1:
                product = rows[0]
                candidates[product["category"]].append(Candidate(product, (None,)))
            continue

        rows.sort(key=lambda product: product["price"])
        product = rows[0]
        price = product["price"]
        low = (price + 99) // 100 * 100
        high = low + min(1000, max(200, price // 5))
        if len(rows) > 1:
            high = min(high, rows[1]["price"] - 1)
        # Round to a hundred, with quarter-thousands as additional natural caps.
        budgets = tuple(amount for amount in range((price + 49) // 50 * 50, high + 1, 50)
                        if amount % 100 == 0 or amount % 500 == 250)
        if budgets:
            candidates[product["category"]].append(Candidate(product, budgets))
    return candidates


def choose_filters(candidate, omissions, pool, mixed, rng):
    filters = {field: candidate.product[field] if field not in omissions else None
               for field in FIELDS[:-1]}
    if "max_price" in omissions:
        filters["max_price"] = None
    else:
        # Favour rounder amounts without making every budget the minimum allowed.
        hindi = HINDI_PRICES[pool]
        weights = [6 if mixed and amount in hindi else
                   4 if amount % 500 == 0 else 2 if i == 0 else 1
                   for i, amount in enumerate(candidate.budgets)]
        filters["max_price"] = rng.choices(candidate.budgets, weights)[0]
    return filters


SMALL_NUMBERS = (
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen",
    "nineteen",
)
TENS = ("", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety")


def number_words(value):
    if value < 20:
        return SMALL_NUMBERS[value]
    if value < 100:
        tens, units = divmod(value, 10)
        return TENS[tens] + (" " + number_words(units) if units else "")
    divisor, unit = (1000, "thousand") if value >= 1000 else (100, "hundred")
    leading, remainder = divmod(value, divisor)
    return f"{number_words(leading)} {unit}" + (" " + number_words(remainder) if remainder else "")


def size_forms(size, category, pool, before, mixed):
    if not size.isdigit():
        label = ALPHA_SIZES[size]
        if pool == "B":
            label = "double extra large" if size == "XXL" else label
            return (f"{label} size", f"tagged {size}") if not before else (f"{label} size",)
        if before:
            return (f"size {size}", label, f"{size} size")
        forms = (f"size {size}", label, size, f"{size} size")
        return forms + (("2XL",) if size == "XXL" else ())

    spoken = number_words(int(size))
    if category == "jeans":
        if pool == "B":
            return (f"{spoken} waist",) if before else (f"{spoken} waist", f"{size}-inch waist")
        return (f"waist {size}", f"{size} waist", f"size {size}")
    if pool == "B":
        return (f"UK {spoken}", f"{spoken} number", f"UK size {spoken}")
    forms = (f"size {size}", f"size {spoken}", f"UK {size}", f"size {size} UK")
    return forms + (("das number",) if mixed and size == "10" else ())


def budget_forms(amount, pool, mixed):
    compact = f"{amount / 1000:g}k"
    if pool == "A":
        forms = [
            f"under {amount:,}", f"below {amount}", f"within {compact}", f"up to ₹{amount:,}",
            f"less than {number_words(amount)}",
            f"within Rs. {amount}", f"max {amount} rupees", f"budget {compact}",
        ]
        if amount % 100 == 0 and amount % 1000 != 0:
            forms.append(f"not more than {number_words(amount // 100)} hundred")
        if mixed:
            spoken = HINDI_PRICES_A.get(amount, str(amount))
            forms.extend((f"{spoken} tak", f"{spoken} se kam"))
        return forms

    forms = [
        f"upto {compact}", f"max ₹{amount:,}/-", f"capped at {amount} rs",
        f"at most rs. {amount}", f"limit {amount} rs", f"ceiling ₹{amount:,}",
        f"₹{amount:,}/- max", f"upto {amount} rs",
    ]
    if amount % 1000 == 0:
        thousands = amount // 1000
        forms.extend((f"not over {thousands} thousand", f"max {number_words(thousands)} k"))
    if mixed:
        spoken = HINDI_PRICES_B.get(amount, f"{amount} rupees")
        forms.extend((f"{spoken} se zyada nahi", f"{spoken} ki limit mein"))
    return forms


def phrase(field, value, category, pool, mixed, rng, before=False, sure=False, wording=None):
    if pool == "E":
        return phrase_e(field, value, category, mixed, rng, before, wording)
    if pool == "D":
        return phrase_d(field, value, category, mixed, rng, before)
    if pool == "C":
        return phrase_c(field, value, category, mixed, rng, before)
    if field == "category":
        if pool == "B" and value in TYPOS_B and rng.random() < 0.045:
            return TYPOS_B[value]
        return rng.choice((CATEGORIES_A if pool == "A" else CATEGORIES_B)[value])
    if field == "colour":
        english, hindi = ((COLOURS_A, HINDI_COLOURS_A) if pool == "A"
                          else (COLOURS_B, HINDI_COLOURS_B))
        use_hindi = mixed and value in hindi and rng.random() < 0.7
        if use_hindi:
            colour = hindi[value]
        else:
            colour = rng.choice((value,) + english.get(value, ()))
        if before:
            return colour
        if use_hindi and not sure:
            return f"{colour} colour mein"
        if pool == "B" and rng.random() < 0.2:
            return "in the colour " + colour
        return "in " + colour
    if field == "brand":
        if before:
            return value
        if sure:
            return f"from {value}"
        if mixed and rng.random() < 0.45:
            return f"{value} ka" if pool == "A" else f"{value} ka hi"
        forms = (f"from {value}", f"by {value}", f"only {value}", f"{value} brand")
        if pool == "B":
            forms = (f"made by {value}", f"{value} only")
        return rng.choice(forms)
    if field == "size":
        return rng.choice(size_forms(value, category, pool, before, mixed))
    if sure:
        return f"within ₹{value:,}"
    hindi = HINDI_PRICES_A if pool == "A" else HINDI_PRICES_B
    if mixed and value in hindi and rng.random() < 0.65:
        suffixes = ("tak", "se kam") if pool == "A" else ("se zyada nahi", "ki limit mein")
        return f"{hindi[value]} {rng.choice(suffixes)}"
    return rng.choice(budget_forms(value, pool, mixed))


def phrase_c(field, value, category, mixed, rng, before):
    if field == "category":
        if value in TYPOS_C and rng.random() < 0.035:
            return TYPOS_C[value]
        return rng.choice(CATEGORIES_C[value])
    if field == "colour":
        hindi = HINDI_COLOURS_C.get(value)
        if mixed and hindi and rng.random() < 0.85:
            if before:
                return f"{hindi} rang {'ki' if category == 'dresses' else 'ka'}"
            return f"{hindi} rang mein"
        if before:
            return f"{value}-coloured"
        return rng.choice((f"in a {value} shade", f"preferred colour: {value}",
                           f"{value} for the colour"))
    if field == "brand":
        if mixed and rng.random() < 0.45:
            return f"{value} ka hi hona chahiye"
        return rng.choice((f"from the brand {value}", f"make: {value}",
                           f"{value} is the brand"))
    if field == "size":
        if not value.isdigit():
            return rng.choice((f"label size: {value}", f"{value} sized",
                               f"in {ALPHA_SIZES[value]} size"))
        if category == "jeans":
            return rng.choice((f"waist size {value}", f"to fit a {value} waist"))
        forms = (f"UK-{value} fitting", f"shoe size is {value}")
        if mixed:
            forms += (f"{value} number ka",)
        return rng.choice(forms)

    compact = f"{value / 1000:g}k" if value >= 1000 else str(value)
    if mixed and rng.random() < 0.65:
        spoken = HINDI_PRICES_C.get(value, str(value))
        return rng.choice((f"{value} se zyada nahi", f"{spoken} ke andar"))
    max_price = f"₹{compact} max" if value >= 1000 else f"₹{value} max for me"
    within_budget = f"within a {compact} budget" if value >= 1000 else f"within my ₹{value} budget"
    return rng.choice((max_price, f"not above {value}", f"budget ₹{value:,} tops",
                       f"around {value} max", within_budget))


def phrase_d(field, value, category, mixed, rng, before):
    if field == "category":
        return rng.choice(CATEGORIES_D[value])
    if field == "colour":
        english = COLOURS_D[value]
        colour = HINDI_COLOURS_D.get(value, english) if mixed else english
        if before:
            return colour
        if mixed:
            return rng.choice((f"colour {colour} rakhna", f"{colour} shade wala"))
        return rng.choice((f"colour should be {colour}", f"go for the {colour} option",
                           f"the {colour} version"))
    if field == "brand":
        if mixed:
            return rng.choice((f"{value} waali company ka", f"brand {value} rakhna"))
        return rng.choice((f"stick with {value}", f"{value} label only", f"the label should be {value}"))
    if field == "size":
        if not value.isdigit():
            forms = (f"I wear {value}", f"the tag should read {value}")
        elif category == "jeans":
            forms = (f"my waist measures {value}", f"{value} inches round the waist")
        else:
            forms = (f"my shoe fitting is {value}", f"I take {value} in UK sizing")
        if mixed and category != "jeans":
            forms += (f"fitting {value} wali",)
        return rng.choice(forms)

    amount = f"₹{value:,}"
    if mixed:
        spoken = HINDI_PRICES_D.get(value, amount)
        return rng.choice((f"{spoken} ke upar mat jana", f"{spoken} se upar nahi jaunga"))
    return rng.choice((f"{amount} is my cut-off", f"can't stretch past {amount}",
                       f"spending stops at {amount}", f"my top spend is {amount}"))


def phrase_e(field, value, category, mixed, rng, before, wording):
    if field == "category":
        return rng.choice(CATEGORIES_E[value])
    if field == "colour":
        hindi = HINDI_COLOURS_E.get(value)
        colour = hindi if mixed and hindi and rng.random() < 0.6 else rng.choice(COLOURS_E[value])
        if wording is not None:
            wording.add(normalize_wording(colour))
        if before:
            return colour
        if mixed:
            return rng.choice((f"{colour} shade mein", f"rang {colour} hona chahiye"))
        return rng.choice((f"in {colour}", f"the {colour} one", f"colour: {colour}"))
    if field == "brand":
        if mixed:
            return rng.choice((f"brand mein {value}", f"{value} ka piece"))
        return rng.choice((f"brand-wise {value}", f"must be {value}", f"only from {value}"))
    if field == "size":
        if not value.isdigit():
            return rng.choice((f"fit: {value}", f"tag says {value}", f"in {value} fitting"))
        if category == "jeans":
            compact = rng.choice((f"W{value}", f"{value}W"))
            forms = (f"waist marked {compact}", f"{compact} waist")
        else:
            compact = rng.choice((f"UK{value}", f"{value}UK"))
            forms = (f"I take {compact}", f"{compact} fit")
        if wording is not None:
            wording.add(normalize_wording(compact))
        return rng.choice(forms)

    amount = f"{value:,}"
    formats = [(f"INR {amount}", "up to {}"), (f"{amount} INR", "nothing above {}")]
    if value >= 1000:
        formats.append((f"{value / 1000:g} grand", "can't go over {}"))
    if value % 100 == 0 and value < 4000 and value % 1000:
        formats.append((f"{value // 100} hundred", "{} tops"))
        if 1000 < value < 2000:
            spoken = f"a thousand and {number_words(value - 1000)}"
            formats.append((spoken, "I'd spend {} at most"))
    elif value % 1000 == 0:
        formats.append((f"{number_words(value // 1000)} K rupees", "can't exceed {}"))
    if value == 1500:
        formats.append(("a grand and a half", "capped at {}"))
    elif value == 2500:
        formats.append(("two and a half grand", "I'd stop at {}"))
    if mixed:
        formats.extend(((f"{amount} INR", "{} se upar nahin"),
                        (f"INR {amount}", "{} pe rokna")))
        if value in HINDI_PRICES_E:
            formats.extend(((HINDI_PRICES_E[value], "{} se upar nahin"),
                            (HINDI_PRICES_E[value], "{} se zyada mat rakhna")))
    number, frame = rng.choice(formats)
    if wording is not None:
        wording.add(normalize_wording(number))
    return frame.format(number)


def scope(category):
    if category in FOOTWEAR:
        return "shoe"
    if category == "jeans":
        return "waist"
    if category in ("backpacks", "caps", "headphones", "watches", "wallets"):
        return "unsized"
    return "clothing"


def correction_options(filters, catalogue_by_category):
    """Choose real alternatives when possible, including plausible category changes."""
    category = filters["category"]
    rows = catalogue_by_category[category]
    alternatives = {}
    for field in ("colour", "size", "brand", "category"):
        if filters[field] is None:
            continue
        source = rows
        if field == "category":
            source = [row for other, products in catalogue_by_category.items()
                      if other != category and scope(other) == scope(category) for row in products]
        scores = {}
        for row in source:
            value = row[field]
            if not value or value == filters[field]:
                continue
            if field == "category" and any(filters[key] is not None and row[key] != filters[key]
                                           for key in ("colour", "size")):
                continue
            score = sum(row[key] == filters[key] for key in FIELDS[:-1]
                        if key != field and filters[key] is not None)
            scores[value] = max(score, scores.get(value, 0))
        if scores:
            alternatives[field] = tuple(value for value, score in sorted(scores.items())
                                        if score == max(scores.values()))
    budget = filters["max_price"]
    if budget is not None:
        step = 200 if budget <= 1000 else 500 if budget <= 3500 else 1000
        alternatives["max_price"] = (budget - step, budget + step)
    return alternatives


def earliest(search, filters, ends, target):
    """Test each prefix where a final, unchanged filter becomes available."""
    known = {}
    for field, end in sorted(ends.items(), key=lambda item: item[1]):
        known[field] = filters[field]
        hits = search(filters=known, k=2)
        if [row["product_id"] for row in hits] == [target]:
            return end
    return None


def render(filters, pool, tags, catalogue_by_category, rng, wording=None):
    mixed = "code_mixed" in tags
    category = filters["category"]
    layouts = {"A": LAYOUTS_A, "B": LAYOUTS_B, "C": LAYOUTS_C,
               "D": LAYOUTS_D, "E": LAYOUTS_E}[pool]
    if pool == "E" and mixed:
        layouts = tuple(layout for layout in layouts if not layout.before)
    layout = rng.choice(layouts)
    opener = rng.choice({"A": OPENERS_A, "B": OPENERS_B, "C": OPENERS_C,
                         "D": OPENERS_D, "E": OPENERS_E}[pool])
    ending = ""
    if mixed:
        frames = {"A": HINDI_FRAMES_A, "B": HINDI_FRAMES_B, "C": HINDI_FRAMES_C,
                  "D": HINDI_FRAMES_D, "E": HINDI_FRAMES_E}[pool]
        if pool == "C" and category in FOOTWEAR + ("jeans", "t-shirts", "track pants", "headphones"):
            frames = frames[1:]
        opener, ending = rng.choice(frames)
    elif rng.random() < {"A": 0.52, "B": 0.19, "C": 0.24, "D": 0.24, "E": 0.28}[pool]:
        ending = rng.choice({"A": ENDINGS_A, "B": ENDINGS_B, "C": ENDINGS_C,
                             "D": ENDINGS_D, "E": ENDINGS_E}[pool])

    corrected = late = None
    if "correction" in tags:
        options = correction_options(filters, catalogue_by_category)
        if pool == "E":
            # Dev's edits are usually to colour or fit, with occasional brand or item changes.
            nearby = {"running shoes": "sneakers", "sneakers": "running shoes",
                      "t-shirts": "shirts", "shirts": "t-shirts", "hoodies": "jackets",
                      "jackets": "hoodies"}.get(category)
            if nearby in options.get("category", ()):
                options["category"] = (nearby,)
            else:
                options.pop("category", None)
            weights = {"colour": 9, "size": 10, "brand": 5, "max_price": 1, "category": 1}
            corrected = rng.choices(tuple(options), [weights[field] for field in options])[0]
        else:
            corrected = rng.choice(tuple(options))
        old = rng.choice(options[corrected])
    if "late_constraint" in tags:
        late = rng.choice([field for field in FIELDS[1:] if filters[field] is not None])
    correct_at_end = corrected is not None and rng.random() < 0.53
    contrast = None
    if (pool == "C" and corrected == "colour" and not mixed
            and (correct_at_end or corrected not in layout.before) and rng.random() < 0.45):
        contrast = f"not {old} — {filters[corrected]}"

    words = []
    ends = {}

    def add(text, field=None):
        parts = text.split()
        if wording is not None and parts:
            wording.add(normalize_wording(text))
        if pool in ("B", "C", "D", "E") and parts and (not words or words[-1][-1] in ".?!"):
            parts[0] = parts[0][0].upper() + parts[0][1:]
        words.extend(parts)
        if field is not None:
            ends[field] = len(words)

    def terminate(punctuation):
        if words and words[-1][-1] not in ".?!":
            words[-1] = words[-1].rstrip(",") + punctuation

    def add_field(field, before=False):
        if field == late or filters[field] is None:
            return
        if field == corrected:
            if contrast and not correct_at_end:
                add(contrast, field)
                return
            old_text = phrase(field, old, category, pool, mixed, rng, before, wording=wording)
            if correct_at_end:
                add(old_text)
                return
            add(old_text.rstrip(",") + ",")
            choices = {"A": CORRECTIONS_A, "B": CORRECTIONS_B, "C": CORRECTIONS_C,
                       "D": CORRECTIONS_D, "E": CORRECTIONS_E}[pool]
            if mixed:
                choices = {"A": HINDI_CORRECTIONS_A, "B": HINDI_CORRECTIONS_B,
                           "C": HINDI_CORRECTIONS_C, "D": HINDI_CORRECTIONS_D, "E": HINDI_CORRECTIONS_E}[pool]
            add(rng.choice(choices))
        add(phrase(field, filters[field], category, pool, mixed, rng, before, wording=wording), field)

    if layout.price_first and late != "max_price" and filters["max_price"] is not None:
        add_field("max_price")
        words[-1] += ","
        if pool in ("C", "D", "E") and not mixed:
            opener = ""
    if (pool == "E" and not mixed and opener
            and category not in FOOTWEAR + ("jeans", "track pants", "headphones")):
        if wording is not None:
            wording.add(normalize_wording(opener))
        opener += " one" if "colour" in layout.before and late != "colour" else " a"
    add(opener)
    for field in layout.before + ("category",):
        add_field(field, before=True)
    for field in layout.after:
        if filters[field] is not None and field != late:
            if pool in ("D", "E") or rng.random() < (0.72 if pool == "C" else 0.53):
                words[-1] += ","
            add_field(field)

    if late is not None or correct_at_end:
        # Finish the main request before adding the afterthought. A Hinglish frame
        # can put its closing verb before the afterthought, as in spoken requests.
        if mixed or (ending and rng.random() < 0.5):
            if pool in ("D", "E") and ending:
                terminate(".")
            add(ending)
            ending = ""
        terminate(".")
        if late is not None:
            choices = {"A": LATE_A, "B": LATE_B, "C": LATE_C, "D": LATE_D, "E": LATE_E}[pool]
            if mixed:
                choices = {"A": HINDI_LATE_A, "B": HINDI_LATE_B, "C": HINDI_LATE_C,
                           "D": HINDI_LATE_D, "E": HINDI_LATE_E}[pool]
            marker = rng.choice(choices)
            add(marker)
            add(phrase(late, filters[late], category, pool, mixed, rng,
                       sure=marker == "and make sure it's", wording=wording), late)
        elif contrast:
            add(contrast, corrected)
        else:
            choices = {"A": END_CORRECTIONS_A, "B": END_CORRECTIONS_B, "C": CORRECTIONS_C,
                       "D": END_CORRECTIONS_D, "E": END_CORRECTIONS_E}[pool]
            if mixed:
                choices = {"A": HINDI_CORRECTIONS_A, "B": HINDI_CORRECTIONS_B,
                           "C": HINDI_CORRECTIONS_C, "D": HINDI_CORRECTIONS_D, "E": HINDI_CORRECTIONS_E}[pool]
            elif corrected == "max_price" and pool == "A":
                choices = ("sorry, I meant", "wait, I meant")
            marker = rng.choice(choices)
            if marker == "scratch that":
                label = {"category": "item", "max_price": "budget"}.get(corrected, corrected)
                marker = f"{marker} {label},"
            add(marker)
            bare = marker == "no, change that to" and corrected in ("brand", "colour")
            add(phrase(corrected, filters[corrected], category, pool, mixed, rng,
                       before=bare, wording=wording), corrected)
    if pool in ("D", "E") and ending:
        terminate(".")
    add(ending)
    text = " ".join(words)
    if pool in ("C", "D", "E"):
        if rng.random() < 0.065:
            text = text.lower()
        if rng.random() < 0.075:
            text = re.sub(r"[,.!?](?=\s|$)", "", text)
    return text, ends


def generate(search_module, catalogue, dev, n, seed, pool):
    rng = random.Random(seed)
    pools = schedule({"A": 1, "B": 1}, n, rng) if pool == "both" else [pool] * n
    catalogue_by_category = {category: [row for row in catalogue if row["category"] == category]
                             for category in CATEGORIES_A}
    category_counts = Counter(row["filters"]["category"] for row in dev)
    groups = {omissions: candidate_groups(catalogue, omissions) for omissions in OMISSION_COUNTS}
    reference_pools = {
        "C": ("A", "B"), "D": ("A", "B", "C"), "E": ("A", "B", "C", "D", "mixed"),
    }.get(pool)
    if reference_pools:
        reference_paths = [pool_path(name) for name in reference_pools]
        if pool == "E":
            # Include any additional prior synthetic files, apart from Pool E itself.
            reference_paths = sorted(set(reference_paths) | {
                path for path in pool_path(pool).parent.glob("*.jsonl") if path != pool_path(pool)
            })
        references = dev + [row for path in reference_paths for row in read_pool(path)]
        normalize_request = normalize_wording
        features = set()
    else:
        references = dev
        normalize_request = str.casefold
    used = {normalize_request(request["text"]) for request in references}
    tags_schedule = schedule(TAG_COUNTS, n, rng)
    omissions_schedule = schedule(OMISSION_COUNTS, n, rng)
    categories_schedule = (schedule_categories(category_counts, groups, omissions_schedule, rng)
                           if pool == "E" else [None] * n)
    schedule_rows = zip(pools, tags_schedule, omissions_schedule, categories_schedule)
    for i, (wording, tags, omissions, scheduled_category) in enumerate(schedule_rows, 1):
        candidates = groups[omissions]
        categories = tuple(candidates)
        weights = [category_counts[category] for category in categories]
        max_words = 28 if wording == "D" else 26
        for _ in range(250):
            category = scheduled_category or rng.choices(categories, weights)[0]
            candidate = rng.choice(candidates[category])
            filters = choose_filters(candidate, omissions, wording, "code_mixed" in tags, rng)
            phrases = set() if reference_pools else None
            text, ends = render(filters, wording, tags, catalogue_by_category, rng, phrases)
            key = normalize_request(text)
            if key not in used and 6 <= len(text.split()) <= max_words:
                break
        else:
            raise RuntimeError(f"ran out of distinct pool {wording} wording for {omissions}")

        target = candidate.product["product_id"]
        hits = search_module.search(filters=filters, k=2)
        if [row["product_id"] for row in hits] != [target]:
            raise ValueError(f"{text!r} does not uniquely match {target}: {filters!r}")
        if ends.keys() != {field for field in FIELDS if filters[field] is not None}:
            raise ValueError(f"{text!r} is missing a final filter mention: {ends!r}")
        first = earliest(search_module.search, filters, ends, target)
        if first is None:
            raise ValueError(f"{text!r} never pins down {target}")
        used.add(key)
        if phrases is not None:
            features.update(phrases)
        set_name = f"both-{wording}" if pool == "both" else pool
        yield {
            "id": f"synth-{set_name}-{seed}-{i:04d}",
            "text": text,
            "words": text.split(),
            "filters": filters,
            "target": target,
            "earliest": first,
            "tags": list(tags),
        }
    if reference_pools:
        check_held_out_wording(pool, reference_paths, references, features)


def normalize(text):
    """Keep whitespace indices while stripping punctuation around a spoken token."""
    return tuple(word.casefold().strip(".,!?;:()") for word in text.split())


def normalize_wording(text):
    """Fold case and tokenize punctuation away, including commas within prices."""
    ungrouped = re.sub(r"(?<=\d),(?=\d)", "", text.casefold())
    return " ".join(re.findall(r"[^\W_]+", ungrouped))


def pool_path(pool):
    return STARTER_KIT.parent / "data" / "synthetic" / f"synth_{pool}.jsonl"


def read_pool(path):
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def check_held_out_wording(pool, reference_paths, references, features):
    """Check every distinct rendered phrase against normalized reference rows."""
    reference_names = "dev and " + "/".join(path.stem.removeprefix("synth_") for path in reference_paths)
    corpus = "\n".join(f" {normalize_wording(row['text'])} " for row in references)
    overlaps = sorted(phrase for phrase in features if f" {phrase} " in corpus)
    if overlaps:
        raise ValueError(f"Pool {pool} phrases already present in {reference_names}: {overlaps}")
    print(f"Pool {pool} novelty check: {len(features)}/{len(features)} distinctive phrases "
          f"absent from {reference_names}")


def dev_forms(field, value, category):
    if field == "category":
        return (value,) + CATEGORIES_A[value]
    if field == "colour":
        english = (value,) + COLOURS_A.get(value, ())
        return english + ((HINDI_COLOURS_A[value],) if value in HINDI_COLOURS_A else ())
    if field == "brand":
        return (value, f"{value} brand", f"{value} ka", f"{value} wala")
    if field == "size":
        forms = set(size_forms(value, category, "A", before=False, mixed=True))
        if value.isdigit():
            return forms | {value, f"{value} number"}
        labels = (value, ALPHA_SIZES[value]) + (("2XL",) if value == "XXL" else ())
        return forms | {f"size {label}" for label in labels} | {f"{label} size" for label in labels}

    amounts = {
        str(value), f"{value:,}", f"₹{value}", f"₹{value:,}", f"{value / 1000:g}k",
        number_words(value), f"{number_words(value // 100)} hundred",
    }
    if value in HINDI_PRICES_A:
        amounts.add(HINDI_PRICES_A[value])
    return amounts | {f"{amount} {suffix}" for amount in amounts
                      for suffix in ("rupees", "tak", "se kam", "ke andar")}


def dev_alignment(request, shortened=False):
    words = normalize(request["text"])
    filters = request["filters"]
    ends = {}
    for field, value in filters.items():
        if value is None:
            continue
        spans = (normalize(form) for form in dev_forms(field, value, filters["category"]))
        matches = [(start + len(span), len(span), span) for span in spans
                   for start in range(len(words)) if words[start:start + len(span)] == span]
        if not matches and field == "size" and value.isdigit():
            # A correction can reuse the preceding size unit, as in "size eight actually six".
            spoken = number_words(int(value))
            matches = [(i + 1, 1, (word,)) for i, word in enumerate(words)
                       if i and word == spoken and words[i - 1] in ("actually", "sorry", "oops")]
        if matches:
            end, _, span = max(matches)
            if shortened and span in (("navy", "blue"), ("olive", "green")):
                end -= 1
            if shortened and field == "size" and span[-1] == "uk":
                end -= 1
            ends[field] = end
    return ends


def check_dev(search, dev):
    exact = short = complete = 0
    for request in dev:
        filters = request["filters"]
        ends = dev_alignment(request)
        complete += len(ends) == sum(value is not None for value in filters.values())
        first = earliest(search, filters, ends, request["target"])
        short_first = earliest(search, filters, dev_alignment(request, shortened=True),
                               request["target"])
        exact += first == request["earliest"]
        short += short_first == request["earliest"]
        if first != request["earliest"]:
            print(f"{request['id']}: dev {request['earliest']}, computed {first}, "
                  f"ends {ends}: {request['text']}")
    print(f"Dev earliest agreement: {exact}/{len(dev)} ({exact / len(dev):.1%})")
    print(f"With colour and trailing UK shortened: {short}/{len(dev)} ({short / len(dev):.1%})")
    print(f"All non-null dev fields aligned: {complete}/{len(dev)}")


def check_b_wording(dev):
    """Check distinctive Pool B phrases against the dev text, ignoring case and punctuation."""
    features = {form for forms in CATEGORIES_B.values() for form in forms}
    features.update(TYPOS_B.values())
    features.update(form for forms in COLOURS_B.values() for form in forms)
    features.update(HINDI_COLOURS_B.values())
    features.update(HINDI_PRICES_B.values())
    features.update(OPENERS_B + CORRECTIONS_B + END_CORRECTIONS_B + LATE_B)
    features.update(HINDI_CORRECTIONS_B + HINDI_LATE_B)
    features.update(part for frame in HINDI_FRAMES_B for part in frame)
    features.discard("")
    features.update(("capped at", "at most", "upto", "ceiling",
                     "se zyada nahi", "ki limit mein", "small size", "double extra large",
                     "UK nine", "nine number", "thirty two waist"))
    texts = [" " + " ".join(normalize(request["text"])) + " " for request in dev]
    overlaps = sorted(form for form in features
                      if any(" " + " ".join(normalize(form)) + " " in text for text in texts))
    if overlaps:
        raise ValueError(f"Pool B features already present in dev: {overlaps}")
    print(f"Pool B novelty check: {len(features)} distinctive phrases absent from dev")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n", type=int, help="request count (default: 300 for D, 400 for E, 600 otherwise)")
    parser.add_argument("--seed", type=int, help="random seed (default: 5 for D, 6 for E, 1 otherwise)")
    parser.add_argument("--pool", choices=("A", "B", "C", "D", "E", "both"), default="both")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--check-dev", action="store_true",
                        help="audit the dev alignments and Pool B vocabulary")
    args = parser.parse_args()
    if args.n is None:
        args.n = {"D": 300, "E": 400}.get(args.pool, 600)
    if args.seed is None:
        args.seed = {"D": 5, "E": 6}.get(args.pool, 1)
    if args.out is None and not args.check_dev:
        parser.error("--out is required to generate a set")
    if args.n < 1:
        parser.error("--n must be positive")

    search_module = load_search()
    dev = read_dev()
    if args.check_dev:
        check_dev(search_module.search, dev)
        check_b_wording(dev)
    if args.out is not None:
        rows = list(generate(search_module, search_module.load_catalogue(), dev, args.n,
                             args.seed, args.pool))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("w", encoding="utf-8") as handle:
            for request in rows:
                handle.write(json.dumps(request, ensure_ascii=False) + "\n")
        print(f"Wrote {len(rows)} verified requests to {args.out}")


if __name__ == "__main__":
    main()
