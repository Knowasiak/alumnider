"""Shared parts of Alumnider: seniority levels, the contact rule, and polite web access."""
import concurrent.futures
import hashlib
import html.parser
import json
import os
import re
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
import zlib
from pathlib import Path

__version__ = "2.0.1"

SPARQL = "https://query.wikidata.org/sparql"
WD_API = "https://www.wikidata.org/w/api.php"
USER_AGENT = os.environ.get("ALUMNIDER_USER_AGENT", "alumnider/%s (open-source alumni research CLI)" % __version__)

# ---------------------------------------------------------------- seniority

TIERS = [
    ("founder", "Founder / Owner"),
    ("c_suite", "C-suite"),
    ("board", "Board / Chair"),
    ("vp_head", "VP / Head"),
    ("director", "Director"),
    ("manager", "Manager / Lead"),
    ("public_office", "Public office"),
    ("academia", "Academia / Research"),
    ("arts_sport_media", "Arts / Sport / Media"),
    ("professional", "Other professional"),
    ("unclassified", "Unclassified"),
]
TIER_LABEL = dict(TIERS)
TIER_ORDER = {key: i for i, (key, _) in enumerate(TIERS)}

# First match wins, so the order matters: "vice president" must be tested
# before "president", and "board of directors" before "director".
_RULES = [
    ("founder", r"\b(co-?)?founder\b|\bfounding partner\b|\bowner\b|\bproprietor\b"),
    ("academia", r"\bprofessor\b|\blecturer\b|\bprovost\b|\bdean\b|\b(vice-?\s?)?chancellor of .*(university|college)|\bvice[- ]chancellor\b"
                 r"|\bresearch(er| fellow| scientist)\b|\bpostdoc|\buniversity president\b|\bpresident of .*(university|college)\b"),
    ("public_office", r"\bminister\b|\bsenator\b|\bgovernor\b|\bmayor\b|\bambassador\b|\bjudge\b|\bjustice\b|\battorney general\b"
                      r"|\bmember of (the )?.*(parliament|assembly|congress|senate|sabha|house|council|legislat|bundestag|knesset|diet)"
                      r"|^president of (?!.*(company|corporation|bank|group|inc\b|ltd|division|sales|operations|product|engineering))"
                      r"|\bvice president of (the )?(united states|india)\b"
                      r"|\b(secretary|chancellor) of (the |state|defen|treasury|exchequer|commerce|energy|education|germany|austria)"
                      r"|\bprime minister\b|\bmonarch\b|\bking\b|\bqueen\b|\brepresentative\b|\bcouncillor\b|\bcommissioner\b"),
    ("vp_head", r"\b(s|e|a)?vp\b|\bvice[- ]president\b|\bhead of\b|\bglobal head\b|\bgeneral partner\b|\bpartner\b|\bprincipal\b"),
    ("board", r"\bchair(man|woman|person)?\b|\bboard\b|\bnon-?executive\b|\btrustee\b"),
    ("c_suite", r"\bchief\b.*\bofficer\b|\bc[etfomipdrs]o\b|\bciso\b|\bchro\b|\bmanaging director\b|\bpresident\b|\bchief executive\b"
                r"|\bexecutive director\b|\bdirector[- ]general\b"),
    ("arts_sport_media", r"\b(film|stage|television|theatre|theater|art|music|casting|creative) director\b"),
    ("director", r"\bdirector\b"),
    ("manager", r"\bmanager\b|\blead\b|\bteam leader\b|\bsupervisor\b"),
]
_RULES = [(tier, re.compile(rx, re.I)) for tier, rx in _RULES]

# Used only when no current role is known.
_OCCUPATION_RULES = [
    ("professional", r"entrepreneur|business|executive|founder|investor|industrialist|banker|financier"),
    ("public_office", r"politician|diplomat|judge|civil servant|military|statesperson|statesman|monarch|officer"
                      r"|president|minister|senator|governor|queen|king of|prince"),
    ("arts_sport_media", r"actor|actress|singer|musician|rapper|composer|film|writer|author|novelist|poet|journalist|presenter|model"
                         r"|player|athlete|swimmer|coach|golfer|cricketer|artist|photographer|comedian|youtuber|blogger|screenwriter|dancer"),
    ("academia", r"professor|researcher|scientist|mathematician|physicist|chemist|biologist|economist|academic|historian|philosopher"
                 r"|linguist|teacher|sociologist|psychologist|statistician|anthropologist|astronomer"),
    ("professional", r"."),
]
_OCCUPATION_RULES = [(tier, re.compile(rx, re.I)) for tier, rx in _OCCUPATION_RULES]


def classify(title):
    """Map a job title to a seniority tier, or None when nothing matches."""
    for tier, rx in _RULES:
        if rx.search(title or ""):
            return tier
    return None


def classify_person(person):
    """Return (tier, basis). A current role beats an occupation."""
    role = person.get("current_role") or {}
    if role.get("title"):
        tier = classify(role["title"])
        if tier:
            return tier, "current role"
        return "professional", "current role"
    tier = main_activity(person)
    return (tier, "occupation") if tier else ("unclassified", "none")


def main_activity(person):
    """What the person is mainly known for. The one-line description says it best."""
    for text in [person.get("description")] + (person.get("occupations") or []):
        for tier, rx in _OCCUPATION_RULES:
            if text and rx.pattern != "." and rx.search(text):
                return tier
    return "professional" if person.get("occupations") else None


# ------------------------------------------------------------ contact policy

DIRECT = {"email", "phone", "whatsapp", "press_contact"}
PROFILE = {"linkedin", "website", "portfolio", "company_page", "x", "github", "instagram", "facebook",
           "youtube", "google_scholar", "orcid", "contact_form"}
PUBLISHED_BASIS = {"self_published", "employer_published", "press_office"}
PROFILE_BASIS = PUBLISHED_BASIS | {"wikidata", "public_profile"}

# People-search, data-broker and breach sites. Details there were not published
# by the person, so a link to one of them is not a valid source.
BLOCKED_SOURCES = {
    "rocketreach.co", "zoominfo.com", "apollo.io", "contactout.com", "lusha.com", "signalhire.com", "hunter.io",
    "spokeo.com", "whitepages.com", "beenverified.com", "truecaller.com", "intelius.com", "peoplefinders.com",
    "truepeoplesearch.com", "fastpeoplesearch.com", "radaris.com", "mylife.com", "pipl.com", "snov.io",
    "leadiq.com", "kaspr.io", "dehashed.com", "intelx.io", "leakcheck.io", "leak-lookup.com", "clearbit.com",
    "pastebin.com", "thatsthem.com", "nuwber.com", "usphonebook.com", "skrapp.io", "adapt.io", "seamless.ai",
}


def host_of(url):
    try:
        parsed = urllib.parse.urlparse(url or "")
    except ValueError:
        return ""
    return (parsed.hostname or "").lower() if parsed.scheme in ("http", "https") else ""


def check_contact(contact, living=True):
    """Return None when the contact may be kept, or the reason to drop it."""
    kind, value = contact.get("type"), str(contact.get("value") or "").strip()
    basis, source = contact.get("basis"), contact.get("source_url")
    if kind not in DIRECT | PROFILE:
        return "unknown contact type %r" % kind
    if not value:
        return "empty value"
    if kind not in {"email", "phone", "whatsapp", "press_contact", "orcid"} and not host_of(value):
        return "%s must be a full http(s) URL" % kind
    host = host_of(source)
    if not host:
        return "no source_url"
    if any(host == b or host.endswith("." + b) for b in BLOCKED_SOURCES):
        return "source is a people-search or leak site (%s)" % host
    if basis not in (PUBLISHED_BASIS if kind in DIRECT else PROFILE_BASIS):
        return "basis %r is not accepted for %s" % (basis, kind)
    if kind in DIRECT and not living:
        return "person is deceased"
    if kind == "email" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", value):
        return "not a complete email address"
    if kind in ("phone", "whatsapp") and not host_of(value) and not 7 <= len(re.sub(r"\D", "", value)) <= 15:
        return "not a complete phone number"
    return None


# --------------------------------------------------------------------- http

class AlumniderError(Exception):
    pass


CACHE = Path(os.environ.get("ALUMNIDER_CACHE") or Path.home() / ".cache" / "alumnider")
CACHE_DAYS = 7
_cache_ready = threading.Lock()


def _cached(key):
    """Path of the cache file for a request. Files older than a week are deleted."""
    with _cache_ready:
        if not getattr(_cached, "clean", False):
            _cached.clean = True
            try:
                CACHE.mkdir(parents=True, exist_ok=True)
                os.chmod(CACHE, 0o700)
                for old in CACHE.glob("*.json"):
                    if time.time() - old.stat().st_mtime > CACHE_DAYS * 86400:
                        old.unlink()
            except OSError:
                pass
    return CACHE / (hashlib.sha256(key.encode()).hexdigest()[:40] + ".json")


def _load(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _save(path, value):
    try:
        path.write_text(json.dumps(value), encoding="utf-8")
    except OSError:
        pass  # a read-only home folder only costs speed


_slots = {}          # limits how many requests run at once for each service
_pause_until = {}    # a service that says "slow down" is left alone by every thread


def _body(response, limit=None):
    data = response.read(limit) if limit else response.read()
    if response.headers.get("Content-Encoding") == "gzip":
        data = zlib.decompressobj(31).decompress(data)  # also reads a stream that was cut short
    return data


def fetch_json(url, params, post=False, headers=None, attempts=4, body=None):
    data = urllib.parse.urlencode(params)
    cache = _cached("json" + url + data + json.dumps(body))
    hit = _load(cache)
    if hit is not None:
        return hit
    sent = {"User-Agent": USER_AGENT, "Accept": "application/sparql-results+json, application/json", "Accept-Encoding": "gzip"}
    sent.update(headers or {})
    last, service = None, host_of(url)
    with _cache_ready:
        slot = _slots.setdefault(service, threading.Semaphore(1 if service.endswith(("wikipedia.org", "wikidata.org")) else 6))
    for attempt in range(attempts):
        time.sleep(max(0, _pause_until.get(service, 0) - time.time()))
        if body is not None:
            request = urllib.request.Request(url, data=json.dumps(body).encode(), headers=dict(sent, **{"Content-Type": "application/json"}))
        elif post:
            request = urllib.request.Request(url, data=data.encode(), headers=sent)
        else:
            request = urllib.request.Request(url + ("?" + data if data else ""), headers=sent)
        wait = 2 ** attempt
        try:
            with slot, urllib.request.urlopen(request, timeout=75) as response:
                value = json.loads(_body(response))
            _save(cache, value)
            return value
        except urllib.error.HTTPError as err:
            last = err
            if err.code not in (429, 500, 502, 503, 504):
                break
            retry_after = err.headers.get("Retry-After", "")
            if retry_after.isdigit():
                wait = min(int(retry_after), 60)
            if err.code == 429:
                _pause_until[service] = max(_pause_until.get(service, 0), time.time() + wait)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as err:
            last = err
        if attempt < attempts - 1:
            time.sleep(wait)
    raise AlumniderError("request to %s failed: %s" % (host_of(url), last))


def sparql(query):
    rows = fetch_json(SPARQL, {"query": query, "format": "json"}, post=True)["results"]["bindings"]
    return [{k: v["value"] for k, v in row.items() if not (k.endswith("Label") and "/.well-known/genid/" in v["value"])}
            for row in rows]


def year(value):
    """Year of a Wikidata date. "Unknown value" comes back as a URL, so it gives None."""
    match = re.match(r"(\d{4})-", value or "")
    return match.group(1) if match else None


def qid(uri):
    return uri.rsplit("/", 1)[-1]


def chunks(items, size):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def values(ids):
    return " ".join("wd:" + i for i in ids)


def log(message):
    print("[alumnider] " + message, file=sys.stderr)


def norm(text):
    """Lower case, without accents and punctuation."""
    text = unicodedata.normalize("NFKD", (text or "").lower())
    return re.sub(r"[^\w]+", " ", "".join(c for c in text if not "\u0300" <= c <= "\u036f")).strip()


def parallel(function, items, workers=6):
    """Run function on each item. A failed item gives None, so one bad page cannot stop a run."""
    def safe(item):
        try:
            return function(item)
        except Exception as err:  # noqa: BLE001
            log("skipped one item: %s" % str(err)[:120])
            return None
    with concurrent.futures.ThreadPoolExecutor(workers) as pool:
        return list(pool.map(safe, items))


# ------------------------------------------------------------------ web pages

# These sites need a login or do not allow automated reading. Links to them are
# recorded, and their pages are never opened by the script.
NEVER_OPEN = ("linkedin.com", "facebook.com", "instagram.com", "x.com", "twitter.com", "tiktok.com", "threads.net", "whatsapp.com",
              "wa.me", "t.me", "youtube.com", "crunchbase.com")
_robots, _robots_lock = {}, threading.Lock()
_host_locks = {}


def on_site(host, sites):
    return any(host == s or host.endswith("." + s) for s in sites)


def allowed(url):
    parsed = urllib.parse.urlparse(url)
    if not host_of(url) or on_site(host_of(url), NEVER_OPEN) or on_site(host_of(url), BLOCKED_SOURCES):
        return False
    base = "%s://%s" % (parsed.scheme, parsed.netloc)
    with _robots_lock:
        rules = _robots.get(base)
    if rules is None:
        rules = urllib.robotparser.RobotFileParser()
        try:
            request = urllib.request.Request(base + "/robots.txt", headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(request, timeout=10) as response:
                rules.parse(response.read(200000).decode("utf-8", "replace").splitlines())
        except Exception:  # noqa: BLE001  no readable robots.txt means no stated limits
            rules.parse([])
        with _robots_lock:
            _robots[base] = rules
    return rules.can_fetch("alumnider", url)


def fetch_page(url, browser=False):
    """Return {"url", "html"} or None. Obeys robots.txt and does not retry a refusal."""
    cache = _cached(("browser" if browser else "page") + url)
    hit = _load(cache)
    if hit is not None:
        return hit or None
    page = None
    if allowed(url):
        if browser:
            page = _browser_page(url)
        else:
            with _robots_lock:
                lock = _host_locks.setdefault(host_of(url), threading.Lock())
            with lock:  # one request at a time for each site
                try:
                    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html", "Accept-Encoding": "gzip"})
                    with urllib.request.urlopen(request, timeout=15) as response:
                        if "html" in response.headers.get("Content-Type", ""):
                            charset = response.headers.get_content_charset() or "utf-8"
                            raw = _body(response, 3000000)
                            try:
                                text = raw.decode(charset, "replace")
                            except LookupError:
                                text = raw.decode("utf-8", "replace")
                            page = {"url": response.geturl(), "html": text}
                    time.sleep(0.2)
                except Exception:  # noqa: BLE001  a dead or refusing site is normal here
                    page = None
    _save(cache, page or {})
    return page


_browser = {}


def browser_ready():
    """Start Chromium through Playwright when it is installed."""
    if "page" not in _browser:
        _browser["page"] = None
        try:
            from playwright.sync_api import sync_playwright
            _browser["play"] = sync_playwright().start()
            try:
                _browser["app"] = _browser["play"].chromium.launch()
            except Exception:  # noqa: BLE001  no bundled Chromium: use the installed Chrome
                _browser["app"] = _browser["play"].chromium.launch(channel="chrome")
            _browser["page"] = _browser["app"].new_context(user_agent=USER_AGENT).new_page()
        except Exception as err:  # noqa: BLE001
            log("no browser, pages that need JavaScript are skipped (%s)" % str(err).splitlines()[0][:90])
    return _browser["page"] is not None


def close_browser():
    if _browser.get("app"):
        _browser["app"].close()
    if _browser.get("play"):
        _browser["play"].stop()
    _browser.clear()


def _browser_page(url):
    if not browser_ready():
        return None
    page = _browser["page"]
    try:
        response = page.goto(url, timeout=25000, wait_until="domcontentloaded")
        if not response or not response.ok:
            return None
        page.wait_for_timeout(2500)
        return {"url": page.url, "html": page.content()}
    except Exception:  # noqa: BLE001
        return None


class _Reader(html.parser.HTMLParser):
    """One pass over a page: lines of text, links, and the lines shown as headings, bold text or captions."""
    SKIP = {"script", "style", "noscript", "svg", "template"}
    MENU = {"nav", "header", "footer"}
    BREAK = {"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "td", "th", "tr", "section", "article", "a", "span", "strong", "b", "br", "figcaption"}
    MARK = {"h1", "h2", "h3", "h4", "h5", "h6", "strong", "b", "figcaption", "a", "td"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.text, self.body, self.links, self.marked = [], [], [], []
        self.skip = self.menu = 0
        self.link, self.open = None, []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        if tag in self.MENU:
            self.menu += 1
        if tag in self.BREAK:
            self._line()
        if tag == "a":
            self.link = [dict(attrs).get("href") or "", []]
        if tag in self.MARK and len(self.open) < 50:
            self.open.append([tag, []])

    def handle_startendtag(self, tag, attrs):
        if tag in self.BREAK:
            self._line()

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
        if tag in self.MENU:
            self.menu = max(0, self.menu - 1)
        if tag in self.BREAK:
            self._line()
        if tag == "a" and self.link:
            self.links.append((self.link[0], " ".join(" ".join(self.link[1]).split())))
            self.link = None
        for i in range(len(self.open) - 1, -1, -1):
            if self.open[i][0] == tag:
                self.marked.append(" ".join(" ".join(self.open[i][1]).split()))
                del self.open[i:]
                break

    def handle_data(self, data):
        if self.skip:
            return
        self.text.append(data)
        if not self.menu:
            self.body.append(data)
        if self.link:
            self.link[1].append(data)
        for item in self.open:
            item[1].append(data)

    def _line(self):
        self.text.append("\n")
        self.body.append("\n")


def _lines(parts):
    return "\n".join(x for x in (" ".join(line.split()) for line in "".join(parts).split("\n")) if x)


def parsed(page):
    """Text, links and highlighted lines of a page, worked out once."""
    if "text" not in page:
        reader = _Reader()
        try:
            reader.feed(page["html"][:1500000])
            reader.close()
        except Exception:  # noqa: BLE001  keep what was read before the broken part
            pass
        page["text"], page["body"], page["marked"] = _lines(reader.text), _lines(reader.body), reader.marked
        page["links"] = []
        for href, text in reader.links:
            if href and not href.startswith("#"):
                try:
                    page["links"].append((urllib.parse.urljoin(page["url"], href.strip()), text))
                except ValueError:
                    pass
    return page


def page_text(page):
    return parsed(page)["text"]


def page_links(page):
    """[(absolute url, link text)]"""
    return parsed(page)["links"]


def needs_browser(page):
    """True for a page that is an empty shell until its JavaScript runs."""
    return bool(page) and len(page_text(page)) < 400 and "<script" in page["html"].lower()
