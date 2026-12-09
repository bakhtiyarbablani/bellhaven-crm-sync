"""Small helpers that make text comparable: 'Street' == 'St', '02134' == '2134', etc."""
import re
import difflib
from config import CARE_SYNONYMS

WORD_MAP = {
    "street": "st", "avenue": "ave", "av": "ave", "road": "rd", "drive": "dr", "boulevard": "blvd",
    "lane": "ln", "court": "ct", "parkway": "pkwy", "highway": "hwy", "place": "pl", "circle": "cir",
    "terrace": "ter", "trail": "trl", "square": "sq", "north": "n", "south": "s", "east": "e",
    "west": "w", "northeast": "ne", "northwest": "nw", "southeast": "se", "southwest": "sw",
    "suite": "ste", "apartment": "apt", "building": "bldg", "mount": "mt", "fort": "ft",
}
NAME_STOPWORDS = {"bellhaven", "senior", "living", "at", "of", "the", "community", "communities",
                  "llc", "inc", "and"}


def clean(s):
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", str(s or "").lower())).strip()


def norm_street(s):
    words = [WORD_MAP.get(w, w) for w in clean(s).split()]
    joined = " ".join(words)
    return re.split(r"\b(?:ste|unit|apt|bldg)\b", joined)[0].strip()


def street_number(s):
    m = re.match(r"(\d+)", norm_street(s))
    return m.group(1) if m else ""


def zip5(z):
    digits = re.sub(r"\D", "", str(z or ""))[:5]
    if len(digits) == 4:  # leading zero lost, e.g. 2134 -> 02134
        digits = "0" + digits
    return digits


def core_name(name):
    words = [w for w in clean(name).split() if w not in NAME_STOPWORDS]
    return " ".join(words) or clean(name)


def sim(a, b):
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def care_list(value):
    """Clean care labels in the order they appear in the text."""
    if isinstance(value, (list, tuple, set)):
        value = " | ".join(str(v) for v in value)
    text = str(value or "").lower()
    hits = {}
    for word, label in CARE_SYNONYMS.items():
        pos = text.find(word)
        if pos >= 0:
            hits[label] = min(pos, hits.get(label, pos))
    return sorted(hits, key=hits.get)


def care_set(value):
    return set(care_list(value))


def num(x):
    try:
        return float(str(x).replace(",", "").replace("$", "").strip() or 0)
    except ValueError:
        return 0.0
