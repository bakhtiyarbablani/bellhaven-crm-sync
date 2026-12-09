"""Step 1: visit every page of the Bellhaven website and pull out each community's details."""
import json
import re
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from config import WEBSITE_URL, SKIP_PATH_WORDS, MAX_PAGES
from normalize import norm_street, zip5, care_set, care_list

CITY_STATE_ZIP = re.compile(r"([A-Za-z][A-Za-z .'\-]*[A-Za-z.]),\s*([A-Z]{2})\.?,?\s+(\d{5})(?:-\d{4})?")
SKIP_EXTENSIONS = (".css", ".js", ".png", ".jpg", ".jpeg", ".gif", ".svg", ".pdf", ".ico", ".json", ".xml")
FLAG_WORDS = ["coming soon", "now open", "opening", "closed", "temporarily closed", "under renovation"]


def _skip(path):
    p = path.lower()
    if p.endswith(SKIP_EXTENSIONS):
        return True
    segments = [s for s in p.split("/") if s]
    return any(word in seg for seg in segments for word in SKIP_PATH_WORDS)


def crawl(start=WEBSITE_URL):
    session = requests.Session()
    session.headers["User-Agent"] = "Mozilla/5.0 (Bellhaven data-sync)"
    host = urlparse(start).netloc
    queue, seen, pages = [start.rstrip("/") + "/"], set(), []
    while queue and len(pages) < MAX_PAGES:
        url = queue.pop(0).split("#")[0]
        if url in seen:
            continue
        seen.add(url)
        try:
            r = session.get(url, timeout=30)
        except requests.RequestException:
            continue
        if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
            continue
        soup = BeautifulSoup(r.text, "html.parser")
        pages.append((url, soup))
        for a in soup.find_all("a", href=True):
            nxt = urljoin(url, a["href"]).split("#")[0]
            parsed = urlparse(nxt)
            if parsed.scheme in ("http", "https") and parsed.netloc == host and not _skip(parsed.path):
                if nxt not in seen:
                    queue.append(nxt)
    return pages


def _walk_json(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk_json(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk_json(v)


def _norm(text):
    return re.sub(r"\s+,", ",", re.sub(r"\s+", " ", text)).strip()


def _count(el):
    return len(CITY_STATE_ZIP.findall(_norm(el.get_text(" ", strip=True))))


def _parse_address(el):
    """Find 'City, ST 12345' inside an element. Returns (text before it on the same line, match, line index, lines)."""
    lines = [l.strip() for l in el.get_text("\n").split("\n") if l.strip()]
    for i, line in enumerate(lines):
        t = _norm(line)
        m = CITY_STATE_ZIP.search(t)
        if m:
            return t[:m.start()].strip(" ,"), m, i, lines
    for i in range(len(lines)):  # address split over several tags, e.g. <span>City</span>, <span>ST</span>
        for j in range(i + 1, min(i + 6, len(lines)) + 1):
            m = CITY_STATE_ZIP.match(_norm(" ".join(lines[i:j])))
            if m:
                return "", m, i, lines
    return None


GENERIC_HEADINGS = {"address", "contact", "contact us", "care", "care offerings", "care options", "services",
                    "amenities", "location", "locations", "our communities", "communities", "details"}


def _ok_name(text):
    return (text and text.lower().strip(" :") not in GENERIC_HEADINGS
            and not CITY_STATE_ZIP.search(text) and not re.match(r"^\d", text) and len(text) < 120)


def _name_for(card):
    for tag in ("h1", "h2", "h3", "h4", "h5"):
        for el in card.find_all(tag):
            text = el.get_text(" ", strip=True)
            if _ok_name(text):
                return text
    for el in card.find_all(True):
        cls = " ".join(el.get("class", [])).lower()
        if "name" in cls or "title" in cls:
            text = el.get_text(" ", strip=True)
            if _ok_name(text):
                return text
    for el in card.find_all(["strong", "b"]):
        text = el.get_text(" ", strip=True)
        if _ok_name(text):
            return text
    return ""


def _street_for(before, line_index, lines, card):
    m = re.search(r"\b\d+\s+\S.*", before)
    if m:
        return m.group(0).strip(" ,")
    for cand in reversed(lines[:line_index]):
        if re.match(r"^\d+\s+\S", cand):
            return cand.strip(" ,")
    for cand in [l.strip() for l in card.get_text("\n").split("\n") if l.strip()]:
        if re.match(r"^\d+\s+[A-Za-z]", cand) and not CITY_STATE_ZIP.search(_norm(cand)):
            return cand.strip(" ,")
    return ""


def _care_text(card):
    """Text of the 'Care Offerings' section if the page has one, else the whole card."""
    for label in card.find_all(string=re.compile(r"care (offerings|options|types|services)", re.I)):
        el = label.parent
        for _ in range(3):
            nxt = el.find_next_sibling()
            if nxt is not None and nxt.get_text(strip=True):
                return nxt.get_text(" | ", strip=True)
            el = el.parent
            if el is None:
                break
    return card.get_text(" ", strip=True)


def extract(url, soup):
    found = []
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except (json.JSONDecodeError, TypeError):
            continue
        for obj in _walk_json(data):
            addr = obj.get("address")
            if isinstance(addr, dict) and addr.get("postalCode"):
                found.append({
                    "name": obj.get("name", ""), "street": addr.get("streetAddress", ""),
                    "city": addr.get("addressLocality", ""), "state": addr.get("addressRegion", ""),
                    "zip": zip5(addr.get("postalCode")), "care": care_list(json.dumps(obj)), "care_raw": "",
                    "flags": [], "source_url": url, "method": "structured data"})
    if found:
        return found

    for junk in soup(["script", "style", "noscript", "nav", "footer"]):
        junk.decompose()
    body = soup.body or soup
    cards, used = [], set()
    for el in body.find_all(True):
        if _count(el) != 1 or any(_count(c) == 1 for c in el.find_all(True, recursive=False)):
            continue
        card = el
        while card.parent is not None and card.parent.name not in ("[document]",) and _count(card.parent) == 1:
            card = card.parent
        if id(card) in used:
            continue
        used.add(id(card))
        cards.append((el, card))

    for addr_el, card in cards:
        parsed = _parse_address(addr_el)
        if not parsed:
            continue
        before, m, line_index, lines = parsed
        card_text = card.get_text(" ", strip=True)
        care_text = _care_text(card)
        found.append({
            "name": _name_for(card),
            "street": _street_for(before, line_index, lines, card),
            "city": m.group(1).strip(), "state": m.group(2), "zip": m.group(3),
            "care": care_list(care_text), "care_raw": care_text[:200],
            "flags": [w for w in FLAG_WORDS if w in card_text.lower()],
            "source_url": url, "method": "page text"})
    return found


def location_key(loc):
    return f"{norm_street(loc['street'])}|{zip5(loc['zip'])}"


def scrape():
    pages = crawl()
    merged = {}
    for url, soup in pages:
        for loc in extract(url, soup):
            if not loc["street"] and not loc["name"]:
                continue
            key = location_key(loc)
            if key not in merged:
                loc["names_seen"] = [loc["name"]] if loc["name"] else []
                loc["source_urls"] = [url]
                merged[key] = loc
                continue
            cur = merged[key]
            cur["care"] = cur["care"] + [c for c in loc["care"] if c not in cur["care"]]
            cur["flags"] = sorted(set(cur["flags"]) | set(loc["flags"]))
            if url not in cur["source_urls"]:
                cur["source_urls"].append(url)
            if loc["name"] and loc["name"] not in cur["names_seen"]:
                cur["names_seen"].append(loc["name"])
            if not cur["name"]:
                cur["name"] = loc["name"]
    return list(merged.values()), [u for u, _ in pages]
