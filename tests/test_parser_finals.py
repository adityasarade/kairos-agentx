import unittest
from types import SimpleNamespace

from kairos.agent import Agent, AmbiguityModel, LIVE_WORD_LIMIT, load_catalogue
from kairos.parser import Parser
from kairos.policy import CommitGate, features
from starter_kit.evaluate import Tools


class ParserFinalsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = AmbiguityModel(load_catalogue())
        cls.parser = Parser(cls.model.values)

    def read(self, request):
        return self.parser.read(request.split())

    def test_one_edit_across_catalogue_fields(self):
        values = self.read("gry snyakers by wavo").values(include_open=True)
        self.assertEqual(values, {"colour": "grey", "category": "sneakers", "brand": "Wavlo"})
        self.assertEqual(self.read("runnig shoes").values(), {"category": "running shoes"})
        self.assertEqual(self.read("t-shrt").values(), {"category": "t-shirts"})
        self.assertEqual(self.read("by kesr loom").values(), {"brand": "Kesar Loom"})

    def test_ambiguous_spelling_does_not_pick_a_value(self):
        self.assertEqual(self.read("shoirt").values(), {"category": "shirts"})
        self.assertEqual(self.read("thirt").values(), {})

    def test_exact_values_survive_trailing_near_matches(self):
        self.assertEqual(
            self.read("blue headphones with ear cups send a link when you can").values(),
            {"colour": "blue", "category": "headphones"},
        )
        self.assertEqual(self.read("sandals send a match").values(), {"category": "sandals"})

    def test_double_colour_revision_and_fuzzy_replacement(self):
        reading = self.read("navy no grey wait change to nvy")
        self.assertEqual(reading.values(), {"colour": "navy"})
        self.assertEqual([m.value for m in reading.mentions if m.field == "colour"],
                         ["navy", "grey", "navy"])
        self.assertGreaterEqual(len(reading.corrections), 2)

    def test_category_brand_size_and_budget_revisions(self):
        reading = self.read("denim actually chinos sorry jackets by zentrail nope northweft "
                            "medium no xl capped at 3k wait 1.5k")
        self.assertEqual(reading.values(include_open=True),
                         {"category": "jackets", "brand": "Northweft", "size": "XL",
                          "max_price": 1500})

    def test_price_forms_keep_their_units(self):
        for phrase, cap in (
            ("2k", 2000), ("1.5k", 1500), ("rs 1999", 1999), ("₹2,499", 2499),
            ("under 3000/-", 3000), ("below 2 grand", 2000), ("a grand and a half", 1500),
            ("sawa do hazaar se kam", 2250), ("no more than 50", 50),
            ("eleven hundred fifty rupees", 1150),
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(self.read(phrase).values(include_open=True), {"max_price": cap})
        self.assertEqual(self.read("no more than 500").corrections, [])

    def test_size_forms_and_adjacent_prices(self):
        for phrase, size in (
            ("size 9", "9"), ("UK 9", "9"), ("nine", "9"), ("XL", "XL"),
            ("extra large", "XL"), ("32 waist", "32"), ("32-inch waist", "32"),
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(self.read(phrase).values(include_open=True), {"size": size})
        for phrase, size, cap in (
            ("under 3k 32 waist", "32", 3000),
            ("size 9 ₹2,499", "9", 2499),
            ("UK7 11 hundred", "7", 1100),
            ("rs 7000 nine", "9", 7000),
            ("7UK 11 hundred", "7", 1100),
            ("nine rs 699", "9", 699),
            ("a thousand seven hundred fifty size 30", "30", 1750),
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(self.read(phrase).values(include_open=True),
                                 {"size": size, "max_price": cap})

    def test_pending_edit_and_afterthought(self):
        for tail in ("no", "wait", "oh and", "up to", "must be"):
            with self.subTest(tail=tail):
                reading = self.read(f"black track pants size m {tail}")
                closed = reading.values()
                risk = features(reading, closed, [], 1)
                self.assertEqual(CommitGate(threshold=10).p_wrong(risk), 1.0)
        reading = self.read("bhai zara safed jacket dikhao umm thanks oh and size extra large")
        self.assertEqual(reading.values(),
                         {"colour": "white", "category": "jackets", "size": "XL"})
        self.assertTrue(reading.late_markers)


class FinalsAgentTest(unittest.TestCase):
    def setUp(self):
        self.tools = Tools()
        self.agent = Agent(self.tools, gate=CommitGate(threshold=10),
                           rezolve=SimpleNamespace(enabled=False))
        self.agent.start("unit-test")

    def stream(self, words):
        return [result["commit"] for word in words
                for result in [self.agent.observe(word)] if result and "commit" in result]

    def test_empty_and_garbage_input(self):
        self.assertIsNotNone(self.agent.finish())
        self.agent.start("garbage")
        self.assertEqual(self.stream(("", " ", "🤷", None, "9" * 5000)), [])
        self.assertIsNotNone(self.agent.finish())

    def test_infeasible_filters_are_only_relaxed_at_finish(self):
        for request in ("under 50 black jacket northweft size m",
                        "size 99 black running shoes pacevo",
                        "black track pants carrafel under 50 size 11"):
            with self.subTest(request=request):
                self.agent.start("infeasible")
                self.assertEqual(self.stream(request.split()), [])
                self.assertEqual(self.agent.n_search, 0)
                product = self.agent.finish()
                self.assertIsNotNone(product)
                self.assertEqual(self.agent.n_search, 1)

    def test_late_edit_on_very_long_request_reaches_final_search(self):
        words = (["umm"] * (LIVE_WORD_LIMIT + 1000)
                 + "black no brown carrafel wallet max 4000".split())
        self.assertEqual(self.stream(words), [])
        product = self.agent.finish()
        exact = self.tools.search(filters={"colour": "brown", "brand": "Carrafel",
                                           "category": "wallets", "max_price": 4000})
        self.assertIn(product, [hit["product_id"] for hit in exact])
        self.assertEqual(len(self.agent.events), len(words))


if __name__ == "__main__":
    unittest.main()
