#!/usr/bin/env python3
"""Build a deterministic, catalogue-labelled benchmark of live jury input."""
import argparse
import csv
import json
import random
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("category", "colour", "size", "brand", "max_price")
CAPS = (500, 750, 999, 1000, 1250, 1500, 1750, 1999, 2000, 2250, 2499, 2500,
        2750, 3000, 3500, 4000, 4500, 5000, 5500, 6000, 6500, 7000, 7500, 8000, 9000)
OPENERS = ("hey could you find me", "lemme try", "can i see", "id like to check",
           "okay show", "please pull up", "umm looking to buy", "anything in", "")
HINDI_OPENERS = ("bhai dikha do", "mere liye dekho", "zara dikhana", "accha mujhe")
HINDI_COLOURS = {"black": "kaala", "white": "safed", "red": "laal", "blue": "nila",
                 "green": "hara", "yellow": "peela", "pink": "gulabi", "brown": "bhura"}
SIZES = {"XS": "extra small", "S": "small", "M": "medium", "L": "large", "XL": "extra large",
         "XXL": "double xl", "6": "six", "7": "seven", "8": "eight", "9": "nine",
         "10": "ten", "11": "eleven"}
CATEGORIES = {"running shoes": "running shoe", "sneakers": "sneaker", "sandals": "sandal",
              "t-shirts": "tshirt", "shirts": "shirt", "jeans": "jeans", "dresses": "dress",
              "kurtas": "kurta", "hoodies": "hoodie", "jackets": "jacket", "track pants": "track pants",
              "backpacks": "backpack", "caps": "cap", "headphones": "headphones",
              "watches": "watch", "wallets": "wallet"}


def catalogue():
    with (ROOT / "starter_kit/catalogue.csv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file))
    for row in rows:
        row["price"] = int(row["price"])
    return rows


def matching(rows, filters):
    capped = filters.get("max_price")
    return [row for row in rows
            if (capped is None or row["price"] <= capped)
            and all(row[field] == filters[field] for field in FIELDS[:-1]
                    if filters.get(field) is not None)]


def label_candidates(rows):
    """Select mentionable filter sets with a unique product under the cap."""
    result = defaultdict(list)
    for omitted in ((), ("max_price",), ("brand",), ("size",), ("size", "brand")):
        fields = [f for f in FIELDS[:-1] if f not in omitted]
        groups = defaultdict(list)
        for row in rows:
            groups[tuple(row[field] for field in fields)].append(row)
        for products in groups.values():
            products.sort(key=lambda row: row["price"])
            product = products[0]
            filters = {field: (product[field] or None) if field in fields else None
                       for field in FIELDS[:-1]}
            if "max_price" in omitted:
                caps = [None] if len(products) == 1 else []
            else:
                upper = min(product["price"] + 1500, products[1]["price"] - 1
                            if len(products) > 1 else CAPS[-1])
                caps = [cap for cap in CAPS if product["price"] <= cap <= upper]
            for cap in caps:
                result[product["category"]].append(dict(filters, max_price=cap))
    return result


def typo(phrase, rng, reserved):
    parts = phrase.split()
    positions = [i for i, word in enumerate(parts) if len(word) >= 4 and word.isalpha()]
    rng.shuffle(positions)
    for pos in positions:
        word = parts[pos]
        variants = set()
        for i, char in enumerate(word):
            variants.update((word[:i] + word[i+1:], word[:i] + char + word[i:]))
            variants.add(word[:i] + rng.choice("aeiourstn") + word[i+1:])
            if i + 1 < len(word):
                variants.add(word[:i] + word[i+1] + char + word[i+2:])
        choices = sorted(variants - reserved - {word})
        if choices:
            parts[pos] = rng.choice(choices)
            return " ".join(parts)
    return phrase


def amount(cap, hindi, rng, bare):
    compact = f"{cap / 1000:g}k"
    forms = [f"under {cap}/-", f"₹{cap:,}", f"rs {cap}", f"for at most {cap}",
             f"my limit is {compact}", f"under {compact}", f"{cap} rupees tops"]
    if cap >= 1000 and cap % 500 == 0:
        forms.append(f"below {cap / 1000:g} grand")
    if hindi:
        forms.extend((f"{cap} tak hi", f"{cap} se kam"))
    if bare:
        forms.extend((str(cap), compact))
    return rng.choice(forms)


def render(filters, alternatives, scenario, hindi, noisy, rng, reserved):
    words, ends = [], {}
    fields = [field for field in FIELDS if filters[field] is not None]
    rng.shuffle(fields)

    def add(text):
        words.extend(text.lower().split())

    def field_text(field, value, marked=False, bare=False):
        if field == "max_price":
            return amount(value, hindi, rng, bare)
        if field == "size":
            spoken = SIZES.get(value, value)
            if filters["category"] == "jeans":
                forms = (f"{value} waist", f"waist {value}", f"w{value}", f"size {value}")
            elif value.isdigit():
                forms = (f"size {value}", f"uk {value}", spoken, f"uk{value}", f"{value} uk")
            else:
                forms = (value, spoken, f"size {spoken}", f"{value} fit")
            return rng.choice(forms)
        if field == "colour" and hindi and rng.random() < 0.65:
            value = HINDI_COLOURS.get(value, value)
        if field == "category":
            value = CATEGORIES[value]
        value = value.lower()
        if marked:
            value = typo(value, rng, reserved)
        if field == "brand":
            return rng.choice((value, f"by {value}", f"{value} brand", f"from {value}"))
        if field == "colour":
            return rng.choice((value, value, f"in {value}"))
        return value

    corrected = late = None
    prior = []
    if scenario in ("revision", "double"):
        corrected = rng.choice([field for field in fields if alternatives.get(field)])
        prior.append(rng.choice(alternatives[corrected]))
        if scenario == "double":
            prior.insert(0, filters[corrected])
    if scenario == "late":
        late = rng.choice([field for field in fields if field != "category"])
    noisy_fields = [field for field in fields if field in ("brand", "category", "colour")
                    and any(len(word) >= 4 and word.isalpha()
                            for word in filters[field].split())]
    error = rng.choice(noisy_fields) if noisy and noisy_fields else None
    end_revision = corrected is not None and rng.random() < 0.5

    def final(field, bare=False):
        add(field_text(field, filters[field], marked=field == error, bare=bare))
        ends[field] = len(words)

    def revise(field):
        cues = ("matlab", "nahi", "ruk ek sec") if hindi else (
            "no", "actually make it", "my bad", "wait scratch that", "i changed my mind")
        add(rng.choice(cues))
        if len(prior) == 2:
            add(field_text(field, prior[1], bare=True))
            add(rng.choice(("actually", "go back to", "nope make that", "nahi wapas") if hindi else
                           ("actually", "go back to", "nope make that", "on second thought")))
        final(field, bare=True)

    add(rng.choice(HINDI_OPENERS if hindi else OPENERS))
    for i, field in enumerate(fields):
        if field == late:
            continue
        if i and rng.random() < 0.14:
            add(rng.choice(("umm", "like", "yeah", "and")))
        if field == corrected:
            # Include the eventual value before it is changed and restored.
            add(field_text(field, prior[0], marked=len(prior) == 2 and field == error))
            if not end_revision:
                revise(field)
        else:
            final(field)
    if hindi:
        add(rng.choice(("chahiye", "dikhao na", "mil jayega kya", "")))
    if end_revision:
        revise(corrected)
    if late is not None:
        add(rng.choice(("thanks oh and", "oh and", "thanks also", "before you go",
                        "aur haan", "waise ek aur cheez") if hindi else
                       ("thanks oh and", "oh and", "thanks also", "before you go")))
        final(late)
    add(rng.choice(("", "", "", "please if possible", "thanks for checking",
                    "would appreciate it", "if theres one")))
    return words, ends


def generate(rows, count, seed):
    rng = random.Random(seed)
    candidates = label_candidates(rows)
    categories = sorted(candidates)
    values = {f: sorted({row[f] for row in rows if row[f]}) for f in FIELDS[:-1]}
    sizes = {cat: {row["size"] for row in rows if row["category"] == cat} for cat in categories}
    reserved = {word.lower() for field in values.values() for value in field for word in value.split()}
    reserved.update("in is to it at by on the an a and any brand from like please hi hey also yes "
                    "no okay thanks make want size fit one two three four five six seven eight "
                    "nine ten large small medium extra white black t-shirt tshirt".split())
    used = set()
    for i in range(count):
        category = categories[i % len(categories)]
        scenario = rng.choices(("plain", "late", "revision", "double"), (45, 20, 25, 10))[0]
        hindi = rng.random() < 0.24
        noisy = rng.random() < 0.40
        for _ in range(100):
            filters = rng.choice(candidates[category])
            alternatives = {f: [v for v in values[f] if v != filters[f]] for f in FIELDS[:-1]}
            alternatives["size"] = sorted(sizes[category] - {filters["size"], ""})
            alternatives["category"] = [
                cat for cat in categories if cat != category
                and (filters["size"] is None or filters["size"] in sizes[cat])
            ]
            if filters["max_price"] is not None:
                cap = filters["max_price"]
                alternatives["max_price"] = [v for v in CAPS if 0 < abs(cap - v) <= 1500]
            words, ends = render(filters, alternatives, scenario, hindi, noisy, rng, reserved)
            text = " ".join(words)
            if text not in used:
                break
        else:
            raise RuntimeError("could not generate a unique request")
        used.add(text)
        (target,) = matching(rows, filters)
        assert set(ends) == {f for f, v in filters.items() if v is not None}
        known = {}
        earliest = None
        for field in sorted(ends, key=ends.get):
            known[field] = filters[field]
            if matching(rows, known) == [target]:
                earliest = ends[field]
                break
        assert earliest is not None
        tags = (["code_mixed"] if hindi else [])
        if scenario == "late":
            tags.append("late_constraint")
        if scenario in ("revision", "double"):
            tags.append("correction")
        yield dict(id=f"synth-F-{seed}-{i+1:04d}", text=text, words=words, filters=filters,
                   target=target["product_id"], earliest=earliest, tags=tags)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n", type=int, default=400)
    parser.add_argument("--seed", type=int, default=47)
    parser.add_argument("--out", type=Path, default=ROOT / "data/synthetic/synth_F.jsonl")
    args = parser.parse_args()
    if args.n < 1:
        parser.error("--n must be positive")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8") as output:
        for request in generate(catalogue(), args.n, args.seed):
            output.write(json.dumps(request, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
