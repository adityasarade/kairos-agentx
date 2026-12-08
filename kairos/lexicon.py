"""Vocabulary that maps how Indian shoppers talk onto the catalogue's canonical filter values.

Canonical values (categories, colours, brands, sizes) are read from catalogue.csv at start-up;
everything else here is hand-curated surface forms: English synonyms, Hinglish, number words.
Multi-word forms are matched longest-first by the parser, so "navy blue" beats "navy" + "blue".
"""

CATEGORY_FORMS = {
    "running shoes": ["running shoes", "running shoe", "runners", "runner", "running",
                      "jogging shoes", "jogging shoe", "jogging", "sports shoes", "sport shoes",
                      "sports shoe", "trainers", "trainer", "running sneakers", "run shoes"],
    "sneakers": ["sneakers", "sneaker", "casual shoes", "casual shoe", "casual sneakers",
                 "kicks", "casual trainers", "casual trainer", "everyday sneakers", "lifestyle shoes", "sneekers", "snickers", "canvas shoes", "everyday shoes", "street shoes"],
    "sandals": ["sandals", "sandal", "slides", "slide", "floaters", "floater", "flip flops",
                "flip-flops", "flipflops", "chappals", "chappal", "chappalein", "chappale", "chapal", "chapals",
                "slippers", "slipper", "sliders", "flipflop"],
    "t-shirts": ["t-shirts", "t-shirt", "t shirts", "t shirt", "tshirts", "tshirt", "tees",
                 "tee", "tee shirt", "tee shirts", "tee-shirt", "teeshirt", "round neck",
                 "polo", "polos", "polo shirt", "polo shirts"],
    "shirts": ["shirts", "shirt", "formal shirt", "casual shirt", "button down", "button-down",
               "button up shirt", "button up shirts", "buttondown", "buttondowns"],
    "jeans": ["jeans", "jean", "denims", "denim", "denim jeans", "pair of jeans"],
    "dresses": ["dresses", "dress", "frock", "frocks", "gown", "gowns", "one piece", "one-piece"],
    "kurtas": ["kurtas", "kurta", "kurti", "kurtis", "kurtha", "kurthas",
               "kurthi", "kurthis", "kurte", "kurtey", "kurta top"],
    "hoodies": ["hoodies", "hoodie", "hoody", "hooded sweatshirt", "hooded sweatshirts",
                "sweatshirt", "sweatshirts", "hodie", "hooded", "sweat shirt", "hooded sweat top", "sweat top", "hoodie top"],
    "jackets": ["jackets", "jacket", "windcheater", "windcheaters", "windbreaker", "windbreakers",
                "bomber", "bomber jacket", "jaket", "coat", "coats"],
    "track pants": ["track pants", "track pant", "trackpants", "trackpant", "joggers", "jogger",
                    "jogger pants", "lowers", "trackies", "tracksuit bottoms", "tracksuit bottom", "tracksuit trousers", "tracksuit pants", "track trousers", "track bottoms", "sweatpants"],
    "backpacks": ["backpacks", "backpack", "back pack", "bag pack", "bagpack", "rucksack",
                  "rucksacks", "school bag", "college bag", "laptop bag", "bag", "bags", "knapsack", "knapsacks",
                  "daypack", "daypacks"],
    "caps": ["caps", "cap", "baseball cap", "baseball caps", "hat", "topi"],
    "headphones": ["headphones", "headphone", "headset", "headsets", "earphones", "earphone",
                   "over ear headphones", "over-ear headphones"],
    "watches": ["watches", "watch", "wrist watch", "wristwatch", "wrist-watch", "ghadi", "ghadiyan", "ghari",
                "timepiece", "timepieces", "wrist timepiece", "analog watch", "analogue watch"],
    "wallets": ["wallets", "wallet", "purse", "billfold", "money purse"],
}

# Footwear modifiers resolve heads shared by running shoes and sneakers.
_SHOE_HEADS = {
    "shoe", "shoes", "trainer", "trainers", "kick", "kicks", "sneaker", "sneakers",
    "joota", "jootas", "joote", "jootey", "juta", "jutas", "jutey",
}
_SPORT_MODIFIERS = {
    "run", "running", "jog", "jogging", "training", "gym", "workout",
    "marathon", "track", "sport", "sports", "athletic", "fitness",
}
_CASUAL_MODIFIERS = {
    "street", "streetwear", "lifestyle", "casual", "everyday", "daily", "fashion", "canvas",
}

# Tuples of (category, modifiers, heads). The same modifier can describe several kinds of products.
CATEGORY_COMPOUNDS = (
    ("running shoes", _SPORT_MODIFIERS, _SHOE_HEADS),
    ("sneakers", _CASUAL_MODIFIERS, _SHOE_HEADS),
    ("track pants", _SPORT_MODIFIERS | {"tracksuit"},
     {"tracks", "pants", "pant", "trousers", "bottoms", "bottom", "lower", "lowers"}),
    ("watches", {"wrist"}, {"timekeeper", "timekeepers", "timepiece", "timepieces"}),
)
CATEGORY_MODIFIER_LINKS = {"style", "wear"}

COLOUR_FORMS = {
    "beige": ["beige", "cream", "off white", "off-white"],
    "black": ["black", "kaala", "kala", "kaali", "kali", "kaale", "kale", "jet black"],
    "blue": ["blue", "neela", "nila", "neeli", "nili", "neele", "nile", "light blue", "sky blue", "aasmani", "neel"],
    "brown": ["brown", "bhura", "bhoora", "bhuri", "bhure", "chocolate", "coffee"],
    "gold": ["gold", "golden", "sunehra", "sunehri"],
    "green": ["green", "hara", "hari", "hare", "hare rang"],
    "grey": ["grey", "gray", "charcoal"],
    "maroon": ["maroon", "burgundy", "wine", "wine red"],
    "navy": ["navy", "navy blue", "dark blue", "navy-blue"],
    "olive": ["olive", "olive green", "olive-green", "army green", "zaitooni", "zaituni"],
    "pink": ["pink", "gulabi", "gulaabi"],
    "red": ["red", "laal", "lal", "laal rang"],
    "silver": ["silver", "chandi", "chaandi"],
    "tan": ["tan", "camel"],
    "white": ["white", "safed", "safaid", "sufaid", "shwet", "safed rang"],
    "yellow": ["yellow", "peela", "pila", "peeli", "pili", "peele"],
}

FUZZY_COLOUR_FORMS = {"gray", "kaala", "safed", "neela", "nila", "hara", "laal",
                      "peela", "gulabi", "bhura", "zaitooni"}

# Letter sizes, by surface form. Number sizes are handled by the parser with cue words.
LETTER_SIZE_FORMS = {
    "XS": ["xs", "extra small", "x-small", "x small", "xsmall"],
    "S": ["s", "small"],
    "M": ["m", "medium", "med"],
    "L": ["l", "large"],
    "XL": ["xl", "extra large", "x-large", "x large", "xlarge", "1xl"],
    "XXL": ["xxl", "2xl", "double xl", "double extra large", "extra extra large", "xx-large",
            "xx large", "xxlarge", "2 xl", "double x l"],
}

# These nouns describe the conversation, rather than the size of a product.
NON_SIZE_HEADS = {"detail", "note", "rider", "caveat", "request", "change", "adjustment",
                  "correction", "update", "point", "question", "favour", "favor", "present",
                  "gift", "group"}

# Prefix words that mean a size form is still being spoken.
SIZE_PENDING = {"extra", "double", "x", "xx"}

UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
    "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
    "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
    "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    # Hindi
    "ek": 1, "do": 2, "teen": 3, "tin": 3, "chaar": 4, "char": 4, "paanch": 5, "panch": 5,
    "chhe": 6, "chhah": 6, "che": 6, "saat": 7, "sat": 7, "aath": 8, "ath": 8,
    "nau": 9, "das": 10, "gyarah": 11, "gyaarah": 11, "barah": 12, "baarah": 12,
    "terah": 13, "chaudah": 14, "pandrah": 15, "solah": 16, "satrah": 17,
    "athaarah": 18, "atharah": 18, "unnees": 19, "unnis": 19, "bees": 20, "bis": 20,
    "pachees": 25, "pachchees": 25, "tees": 30, "chaalis": 40, "chalis": 40, "pachaas": 50,
    "pachas": 50,
}
# "do" is also an English verb ("do you have"); it only counts as a number next to a multiplier.
AMBIGUOUS_UNITS = {"do", "sat", "tin", "che", "ath", "bis", "ek", "tees", "bees"}
MULTIPLIERS = {"hundred": 100, "sau": 100, "thousand": 1000, "hazaar": 1000, "hazar": 1000,
               "hajaar": 1000, "k": 1000, "grand": 1000}
# Fractional prefixes: saadhe teen hazaar = 3.5 x 1000; dedh = 1.5; dhai = 2.5; paune do = 1.75.
FRACTION_PREFIX = {"saadhe": 0.5, "sadhe": 0.5, "saade": 0.5, "sava": 0.25, "savaa": 0.25, "sawa": 0.25,
                   "paune": -0.25, "pone": -0.25}
FRACTION_WORDS = {"dedh": 1.5, "derh": 1.5, "dhai": 2.5, "dhaai": 2.5, "adhai": 2.5}

PRICE_CUES_BEFORE = ["not more than", "no more than", "not over", "less than", "lesser than",
                     "up to", "upto", "under", "below", "within", "max", "maximum", "budget",
                     "at most", "around", "for", "price", "cheaper than", "only", "till",
                     "rs", "rs.", "inr", "₹", "rupees", "range", "budget is", "limit",
                     "cap", "at or below", "can't exceed", "can't go over",
                     "nothing above"]
PRICE_CUES_AFTER = ["tak", "rupees", "rupee", "rs", "rs.", "inr", "ke andar", "se kam",
                    "bucks", "max", "budget", "only", "ka budget", "/-", "tops", "se upar nahi"]
SIZE_CUES_BEFORE = ["size", "uk", "waist", "number", "sz", "eu", "us", "fit", "fitting", "fits", "w"]
SIZE_CUES_AFTER = ["uk", "size", "waist", "number", "w", "eu", "us"]

# A trailing phrase with one of these cues still needs a shopper-supplied value.
VALUE_PROMPTS = ("up to", "at most", "not over", "can't exceed", "can't go over", "nothing above",
                 "can't stretch past", "must be", "has to be", "stick with", "spending limit",
                 "spend is", "size", "waist", "uk", "oh and", "aur haan")

# Words that mean the speaker is replacing what they just said.
CORRECTION_MARKERS = ["oops", "sorry", "i mean", "i meant", "no wait", "wait", "make that",
                      "make it", "change that", "change it", "actually", "or rather", "rather",
                      "scratch that", "no no", "nahi", "nahin", "matlab", "my bad", "correction",
                      "not that", "instead", "err", "i mean to say", "galti se", "scratch",
                      "hang on", "one sec", "hold on", "update", "on second thought", "second thoughts",
                      "let me correct", "rather make it", "change", "switch", "swap", "edit", "quick edit", "changing", "changing this", "correct one thing", "need to correct", "got that wrong", "i got that wrong", "that was wrong", "small change", "one change", "amend", "tweak",
                      "badal", "badlo", "nope", "galat", "ghalat",
                      "rephrase", "rephrasing", "restate", "restating", "revise", "revising",
                      "cross that out", "cross it out", "skip that bit", "skip that",
                      "change of mind", "quick change",
                      "ruk", "ruko", "theek nahi", "yeh wala hatao", "ye wala hatao"]

CORRECTION_MARKERS += [
    f"{verb} {owner} mind" for verb in ("change", "changed", "changing") for owner in ("my", "our")
] + [f"{verb} back to" for verb in ("go", "switch", "swap", "change")]

# An intent verb after a speaker rejects their own wording: "no, I need …".
INTENT_VERBS = {"want", "need", "prefer", "meant"}

# Words that mean another constraint is coming after the request sounded finished.
LATE_MARKERS = ["also", "oh and", "oh, and", "one more thing", "and make sure", "make sure",
                "aur haan", "ek aur baat", "btw", "by the way", "almost forgot", "ps", "plus",
                "and also", "aur", "and it has to be", "it has to be", "and in", "and from"]
