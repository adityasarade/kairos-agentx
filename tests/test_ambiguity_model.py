import random
import unittest

from kairos.agent import AmbiguityModel, load_catalogue


ATTRIBUTES = ("category", "colour", "size", "brand")


def flat_count(rows, filters):
    """Reference implementation from before the index."""
    cat, col, size, brand, mp = (filters.get(k) for k in (*ATTRIBUTES, "max_price"))
    n = 0
    for r in rows:
        if (cat is None or r[0] == cat) and (col is None or r[1] == col) and \
           (size is None or r[2].lower() == str(size).lower()) and \
           (brand is None or r[3] == brand) and (mp is None or r[4] <= mp):
            n += 1
            if n > 9:
                break
    return n


def synthetic_catalogue():
    rng = random.Random(918)
    values = (
        [f"category-{i}" for i in range(20)],
        [f"colour-{i}" for i in range(12)],
        ["", "XL", "xl", *map(str, range(1, 16))],
        [f"brand-{i}" for i in range(25)],
    )
    for _ in range(100_000):
        row = {field: rng.choice(options) for field, options in zip(ATTRIBUTES, values)}
        yield dict(row, price=rng.randrange(1, 1601))


class AmbiguityModelTests(unittest.TestCase):
    def check_random_counts(self, catalogue):
        catalogue = list(catalogue)
        model = AmbiguityModel(iter(catalogue))
        rows = [tuple(p[field] for field in (*ATTRIBUTES, "price")) for p in catalogue]
        self.assertEqual(model.rows, rows)
        rng = random.Random(614)
        for _ in range(2_500):
            source = rng.choice(catalogue)
            filters = {}
            for field in ATTRIBUTES:
                if rng.random() < 0.7:
                    row = source if rng.random() < 0.8 else rng.choice(catalogue)
                    value = row[field]
                    if rng.random() < 0.15:
                        value = rng.choice([None, "__absent__", value.swapcase()])
                    elif field == "size" and value.isdecimal():
                        value = int(value)
                    filters[field] = value
            if rng.random() < 0.8:
                price = source["price"]
                filters["max_price"] = rng.choice([price - 1, price, price + 1, 0, 2 * price])
            with self.subTest(filters=filters):
                self.assertEqual(model.count(filters), flat_count(rows, filters))

    def test_kit_catalogue(self):
        self.check_random_counts(load_catalogue())

    def test_synthetic_catalogue(self):
        self.check_random_counts(synthetic_catalogue())

    def test_price_boundary_duplicates_and_size_metadata(self):
        cheap = dict(category="a", colour="red", size="XL", brand="b", price=10)
        boundary = dict(cheap, colour="blue", size="xl", price=20)
        optional = dict(cheap, category="optional", size="", price=21)
        catalogue = [boundary, optional, *[cheap] * (AmbiguityModel._BLOCK_SIZE - 1), boundary]
        model = AmbiguityModel(catalogue)
        self.assertEqual(model.values["size"], {"", "XL", "xl"})
        self.assertEqual(model.size_optional, {"optional"})
        for filters, expected in (
            ({}, 10),
            ({"max_price": 9}, 0),
            ({"max_price": 10}, 10),
            ({"max_price": float("nan")}, 0),
            ({"size": "XL", "colour": "blue", "max_price": 19}, 0),
            ({"size": "XL", "colour": "blue", "max_price": 20}, 2),
            ({"size": ""}, 1),
        ):
            with self.subTest(filters=filters):
                self.assertEqual(model.count(filters), expected)

    def test_empty_catalogue(self):
        model = AmbiguityModel([])
        self.assertEqual(model.count({}), 0)
        self.assertEqual(model.count({"max_price": 100}), 0)


if __name__ == "__main__":
    unittest.main()
