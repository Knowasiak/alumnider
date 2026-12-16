#!/usr/bin/env python3
"""Alumnider: find a university's notable alumni from open data, with sources.

Standard library only. Python 3.9+. No API keys.

  alumnider.py resolve "IIT Bombay"
  alumnider.py search  "IIT Bombay" --location Mumbai --limit 50 --out out/
  alumnider.py render  out/alumni.json --out out/
"""
import argparse
import csv
import datetime as dt
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

__version__ = "1.0.0"

SPARQL = "https://query.wikidata.org/sparql"
WD_API = "https://www.wikidata.org/w/api.php"
WP_API = "https://en.wikipedia.org/w/api.php"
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


def _host(url):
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
    if kind not in {"email", "phone", "whatsapp", "press_contact", "orcid"} and not _host(value):
        return "%s must be a full http(s) URL" % kind
    host = _host(source)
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
    if kind in ("phone", "whatsapp") and not _host(value) and not 7 <= len(re.sub(r"\D", "", value)) <= 15:
        return "not a complete phone number"
    return None


# --------------------------------------------------------------------- http

class AlumniderError(Exception):
    pass


def fetch_json(url, params, post=False):
    data = urllib.parse.urlencode(params)
    headers = {"User-Agent": USER_AGENT, "Accept": "application/sparql-results+json, application/json"}
    last = None
    for attempt in range(4):
        request = (urllib.request.Request(url, data=data.encode(), headers=headers) if post
                   else urllib.request.Request(url + "?" + data, headers=headers))
        wait = 2 ** attempt
        try:
            with urllib.request.urlopen(request, timeout=75) as response:
                return json.load(response)
        except urllib.error.HTTPError as err:
            last = err
            if err.code not in (429, 500, 502, 503, 504):
                break
            retry_after = err.headers.get("Retry-After", "")
            if retry_after.isdigit():
                wait = min(int(retry_after), 60)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as err:
            last = err
        if attempt < 3:
            time.sleep(wait)
    raise AlumniderError("request to %s failed: %s" % (_host(url), last))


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


# --------------------------------------------------------------- university

def _norm(text):
    return re.sub(r"[^\w]+", " ", (text or "").lower()).strip()


def resolve(name, location=None):
    """Return candidate universities, best first."""
    hits = {}
    queries = [name] if re.search(r"universi|college|institut|school", name, re.I) else [name, name + " university"]
    for query in queries:
        found = fetch_json(WD_API, {"action": "wbsearchentities", "search": query, "language": "en", "uselang": "en",
                                    "type": "item", "limit": 20, "format": "json"})["search"]
        for item in found:
            hits.setdefault(item["id"], item)
    if not hits:
        return []
    rows = sparql("""
SELECT ?u ?uLabel ?uDescription ?links ?countryLabel ?cityLabel ?regionLabel ?cat WHERE {
  VALUES ?u { %s }
  FILTER EXISTS { ?u wdt:P31/wdt:P279* wd:Q2385804 }
  ?u wikibase:sitelinks ?links.
  OPTIONAL { ?u wdt:P17 ?country }
  OPTIONAL { ?u wdt:P159|wdt:P131 ?city. OPTIONAL { ?city wdt:P131 ?region } }
  OPTIONAL { ?u wdt:P3876 ?c. ?cat schema:about ?c; schema:isPartOf <https://en.wikipedia.org/> }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en,mul" }
}""" % values(hits))
    found = {}
    for row in rows:
        key = qid(row["u"])
        uni = found.setdefault(key, {"qid": key, "name": row.get("uLabel", key), "description": row.get("uDescription", ""),
                                     "country": "", "places": [], "sitelinks": int(row["links"]),
                                     "alumni_category": None})
        if row.get("countryLabel") and row["countryLabel"] not in uni["country"]:
            uni["country"] = " / ".join(filter(None, [uni["country"], row["countryLabel"]]))
        for place in (row.get("cityLabel"), row.get("regionLabel")):
            if place and place not in uni["places"]:
                uni["places"].append(place)
        if row.get("cat"):
            uni["alumni_category"] = urllib.parse.unquote(row["cat"].rsplit("/wiki/", 1)[-1]).replace("_", " ")
    wanted = _norm(name)
    for key, uni in found.items():
        names = {_norm(uni["name"]), _norm(hits[key].get("label")), _norm(hits[key].get("match", {}).get("text"))}
        uni["exact"] = wanted in names
        where = _norm(" ".join([uni["name"], uni["description"], uni["country"]] + uni["places"]))
        uni["location_match"] = bool(location) and all(w in where.split() for w in _norm(location).split())
    return sorted(found.values(), key=lambda u: (not u["location_match"], not u["exact"], -u["sitelinks"]))


def pick(candidates, location=None):
    """Choose one university, or raise with the list when it is a real toss-up."""
    if not candidates:
        raise AlumniderError("no university found; try the full official name or add --location")
    best = candidates[0]
    if location and not best["location_match"]:
        raise AlumniderError("no match is located in %r. Candidates:\n%s\nPass --qid to choose one."
                             % (location, describe(candidates)))
    rivals = [c for c in candidates[1:] if c["location_match"] == best["location_match"] and c["exact"] == best["exact"]
              and c["sitelinks"] * 3 >= best["sitelinks"]]
    if rivals:
        raise AlumniderError("the name is ambiguous. Candidates:\n%s\nAdd --location or pass --qid."
                             % describe([best] + rivals))
    return best


def describe(candidates):
    return "\n".join("  %-11s %s (%s)" % (c["qid"], c["name"], ", ".join(filter(None, c["places"][:1] + [c["country"]])))
                     for c in candidates[:8])


# ------------------------------------------------------------------- alumni

def category_members(title, limit=3000):
    """QIDs of people in a Wikipedia alumni category and its alumni subcategories."""
    found, queue, seen = set(), [(title, 0)], set()
    while queue and len(found) < limit:
        category, depth = queue.pop(0)
        if category in seen:
            continue
        seen.add(category)
        params = {"action": "query", "format": "json", "formatversion": 2, "generator": "categorymembers",
                  "gcmtitle": category, "gcmlimit": 500, "gcmtype": "page|subcat", "prop": "pageprops",
                  "ppprop": "wikibase_item", "redirects": 1}
        while len(found) < limit:
            data = fetch_json(WP_API, params)
            for page in data.get("query", {}).get("pages", []):
                if page["ns"] == 14:
                    if depth < 1 and "alumni" in page["title"].lower():
                        queue.append((page["title"], depth + 1))
                elif page["ns"] == 0 and page.get("pageprops", {}).get("wikibase_item"):
                    found.add(page["pageprops"]["wikibase_item"])
            if "continue" not in data:
                break
            params.update(data["continue"])
    return found


# Businessperson, entrepreneur, business executive, CEO, manager, investor, banker,
# or anyone recorded as chief executive or chair of an organisation.
_BUSINESS = """FILTER(EXISTS { VALUES ?job { wd:Q43845 wd:Q131524 wd:Q2961975 wd:Q484876 wd:Q2462658 wd:Q557880 wd:Q806798 }
  ?p wdt:P106 ?job } || EXISTS { ?org wdt:P169|wdt:P488 ?p })"""


def list_alumni(uni, limit, include_deceased=False, focus=None):
    """Return [(qid, sitelinks, sources)] ordered by fame."""
    dead = "" if include_deceased else "FILTER NOT EXISTS { ?p wdt:P570 ?died }"
    if focus == "business":
        dead += " " + _BUSINESS
    rows = sparql("""
SELECT DISTINCT ?p ?links WHERE {
  { ?p wdt:P69 wd:%(u)s } UNION { ?part wdt:P361|wdt:P749 wd:%(u)s. ?p wdt:P69 ?part }
  ?p wdt:P31 wd:Q5; wikibase:sitelinks ?links. %(dead)s
} ORDER BY DESC(?links) LIMIT %(n)d""" % {"u": uni["qid"], "dead": dead, "n": max(limit * 3, 300)})
    fame = {qid(r["p"]): int(r["links"]) for r in rows}
    sources = {p: {"wikidata"} for p in fame}
    if uni.get("alumni_category"):
        try:
            members = category_members(uni["alumni_category"])
        except AlumniderError as err:
            log("Wikipedia category skipped: %s" % err)
            members = set()
        for person in members & set(fame):
            sources[person].add("wikipedia_category")
        for batch in chunks(sorted(members - set(fame)), 300):
            for r in sparql("SELECT ?p ?links WHERE { VALUES ?p { %s } ?p wdt:P31 wd:Q5; wikibase:sitelinks ?links. %s }"
                            % (values(batch), dead)):
                fame[qid(r["p"])] = int(r["links"])
                sources[qid(r["p"])] = {"wikipedia_category"}
    ranked = sorted(fame, key=lambda p: (-fame[p], p))[:limit]
    return [(p, fame[p], sorted(sources[p])) for p in ranked]


_PROFILE_URLS = {
    "P6634": ("linkedin", "https://www.linkedin.com/in/%s"),
    "P2002": ("x", "https://x.com/%s"),
    "P2037": ("github", "https://github.com/%s"),
    "P2003": ("instagram", "https://www.instagram.com/%s"),
    "P2013": ("facebook", "https://www.facebook.com/%s"),
    "P2397": ("youtube", "https://www.youtube.com/channel/%s"),
    "P1960": ("google_scholar", "https://scholar.google.com/citations?user=%s"),
    "P496": ("orcid", "https://orcid.org/%s"),
    "P856": ("website", "%s"),
}
_LEADERSHIP = {"P169": "Chief executive officer", "P488": "Chairperson", "P112": "Founder", "P1037": "Director",
               "P3320": "Board member"}


def load_details(ids, uni):
    people = {i: {"id": i, "name": i, "description": "", "wikidata_url": "https://www.wikidata.org/wiki/" + i,
                  "wikipedia_url": None, "living": True, "birth_year": None, "occupations": [], "citizenship": [],
                  "education": [], "roles": [], "current_role": None, "location": None, "contacts": []} for i in ids}

    def add(items, value):
        if value and value not in items:
            items.append(value)

    for batch in chunks(ids, 60):
        ctx = {"ids": values(batch), "u": uni["qid"],
               "label": 'SERVICE wikibase:label { bd:serviceParam wikibase:language "en,mul,fr,de,es,pt,it,hi,zh,ja" }'}
        for r in sparql("""
SELECT ?p ?pLabel ?pDescription ?k ?vLabel WHERE { VALUES ?p { %(ids)s }
  { BIND("self" AS ?k) BIND(?p AS ?v) }
  UNION { ?p wdt:P106 ?v BIND("occupation" AS ?k) }
  UNION { ?p wdt:P27 ?v BIND("citizenship" AS ?k) }
  %(label)s }""" % ctx):
            person = people[qid(r["p"])]
            person["name"], person["description"] = r.get("pLabel", person["id"]), r.get("pDescription", "")
            if r["k"] == "occupation":
                add(person["occupations"], r.get("vLabel"))
            elif r["k"] == "citizenship":
                add(person["citizenship"], r.get("vLabel"))

        branches = " UNION ".join('{ ?p wdt:%s ?v BIND("%s" AS ?k) }' % (p, p) for p in list(_PROFILE_URLS) + ["P569", "P570"])
        for r in sparql("""SELECT ?p ?k ?v WHERE { VALUES ?p { %s } { %s
  UNION { ?v schema:about ?p; schema:isPartOf <https://en.wikipedia.org/> BIND("wiki" AS ?k) } } }""" % (ctx["ids"], branches)):
            person, key, value = people[qid(r["p"])], r["k"], r["v"]
            if key == "wiki":
                person["wikipedia_url"] = value
            elif key == "P569":
                person["birth_year"] = int(year(value)) if year(value) else None
            elif key == "P570":
                person["living"] = False
            else:
                kind, pattern = _PROFILE_URLS[key]
                contact = {"type": kind, "value": pattern % value, "basis": "wikidata", "source_url": person["wikidata_url"],
                           "verified": False}
                if contact["value"] not in [c["value"] for c in person["contacts"]]:
                    person["contacts"].append(contact)

        for r in sparql("""
SELECT ?p ?schoolLabel ?degreeLabel ?fieldLabel ?end WHERE { VALUES ?p { %(ids)s }
  ?p p:P69 ?s. ?s ps:P69 ?school. FILTER(?school = wd:%(u)s || EXISTS { ?school wdt:P361|wdt:P749 wd:%(u)s })
  OPTIONAL { ?s pq:P512 ?degree } OPTIONAL { ?s pq:P812 ?field } OPTIONAL { ?s pq:P582 ?end }
  %(label)s }""" % ctx):
            add(people[qid(r["p"])]["education"], {"school": r.get("schoolLabel", uni["name"]), "degree": r.get("degreeLabel"),
                                                   "field": r.get("fieldLabel"), "year": year(r.get("end"))})

        # Statements with an end date, and roles at dissolved organisations, are past roles.
        # One query per pattern, and a separate one for the organisations: an OPTIONAL on ?o here
        # would match every organisation in Wikidata whenever a position has no organisation.
        patterns = [("position", "?p p:P39 ?s. ?s ps:P39 ?title. OPTIONAL { ?s pq:P642 ?o }"),
                    ("employer", "?p p:P108 ?s. ?s ps:P108 ?o. OPTIONAL { ?s pq:P39|pq:P3831 ?title }")]
        patterns += [(k, "?s ps:%s ?p. ?o p:%s ?s." % (k, k)) for k in _LEADERSHIP]
        rows = []
        for key, pattern in patterns:
            title_var = "" if key in _LEADERSHIP else "?titleLabel"
            for r in sparql("""
SELECT DISTINCT ?p ?o %(title)s ?oLabel ?start ?end ?rank WHERE { VALUES ?p { %(ids)s }
  %(pattern)s ?s wikibase:rank ?rank.
  OPTIONAL { ?s pq:P580 ?start } OPTIONAL { ?s pq:P582 ?end }
  %(label)s }""" % dict(ctx, pattern=pattern, title=title_var)):
                if not r["rank"].endswith("DeprecatedRank"):
                    rows.append(dict(r, k=key))
        offices = {}
        for group in chunks(sorted({qid(r["o"]) for r in rows if re.search(r"/Q\d+$", r.get("o", ""))}), 150):
            for r in sparql("""SELECT ?o ?gone ?cityLabel ?countryLabel WHERE { VALUES ?o { %s }
  OPTIONAL { ?o wdt:P576 ?gone } OPTIONAL { ?o wdt:P159 ?city. OPTIONAL { ?city wdt:P17 ?country } } %s }""" % (values(group), ctx["label"])):
                offices.setdefault(qid(r["o"]), {"city": r.get("cityLabel"), "country": r.get("countryLabel"),
                                                 "gone": bool(r.get("gone"))})
        for r in rows:
            person = people[qid(r["p"])]
            title = _LEADERSHIP.get(r["k"]) or r.get("titleLabel") or ""
            office = offices.get(qid(r.get("o", "")), {})
            role = {"title": title, "organization": r.get("oLabel"), "since": year(r.get("start")),
                    "past": bool(r.get("end") or office.get("gone")), "source_url": person["wikidata_url"],
                    "hq": {k: office[k] for k in ("city", "country")} if office.get("city") else None}
            key = (role["title"].lower(), role["organization"])
            if (title or role["organization"]) and key not in [(x["title"].lower(), x["organization"]) for x in person["roles"]]:
                person["roles"].append(role)

        for r in sparql("""
SELECT ?p ?cityLabel ?countryLabel WHERE { VALUES ?p { %(ids)s }
  ?p p:P937 ?s. ?s ps:P937 ?city. FILTER NOT EXISTS { ?s pq:P582 ?end } OPTIONAL { ?city wdt:P17 ?country } %(label)s }""" % ctx):
            person = people[qid(r["p"])]
            if not person["location"]:
                person["location"] = {"city": r.get("cityLabel"), "country": r.get("countryLabel"), "basis": "work location"}
    return people


def choose_current_role(person):
    """Best guess at the current role; the agent has to verify it."""
    def rank(role):
        tier = classify(role["title"])
        complete = role["organization"] or tier == "public_office"  # "Senator" needs no employer, "CEO" does
        return (tier is None, not complete, not role["since"], TIER_ORDER.get(tier, 99), -int(role["since"] or 0))
    live = [r for r in person["roles"] if not r["past"]]
    # Politicians, actors and scholars often co-founded a charity or a society. That is
    # not their current job, so "founder" counts only for people known for business.
    if main_activity(person) in ("public_office", "arts_sport_media", "academia"):
        live = [r for r in live if classify(r["title"]) != "founder"]
    if not live:
        return None
    best = min(live, key=rank)
    return dict(best, verified=False)


def search(args):
    if args.qid:
        uni = next((u for u in resolve(args.university, args.location) if u["qid"] == args.qid), None) or _by_qid(args.qid)
    else:
        uni = pick(resolve(args.university, args.location), args.location)
    log("university: %s (%s)" % (uni["name"], uni["qid"]))
    # With a focus, read three times as many: people mainly known for something else are removed below.
    ranked = list_alumni(uni, args.limit * (3 if args.focus else 1), args.include_deceased, args.focus)
    if not ranked:
        raise AlumniderError("no alumni recorded for %s in open data; use web search instead" % uni["name"])
    log("alumni listed: %d, loading details" % len(ranked))
    details = load_details([r[0] for r in ranked], uni)
    people, this_year = [], dt.date.today().year
    for person_id, links, sources in ranked:
        person = details[person_id]
        if person["birth_year"]:
            age = this_year - person["birth_year"]
            if age <= 18:  # never profile minors
                continue
            if age > 115:
                person["living"] = False
        if not person["living"] and not args.include_deceased:
            continue
        if args.focus == "business" and main_activity(person) in ("public_office", "arts_sport_media"):
            continue
        person["fame_score"] = links
        person["alumni_sources"] = sources
        person["alumni_confidence"] = "high" if len(sources) > 1 else "medium"
        person["current_role"] = choose_current_role(person) if person["living"] else None
        hq = (person["current_role"] or {}).get("hq")
        if not person["location"] and hq:
            person["location"] = dict(hq, basis="employer headquarters")
        people.append(person)
    return {"tool": "alumnider " + __version__, "generated": dt.date.today().isoformat(),
            "university": {k: uni.get(k) for k in ("qid", "name", "description", "country", "places")},
            "people": people[:args.limit]}


def _by_qid(identifier):
    if not re.fullmatch(r"Q\d+", identifier):
        raise AlumniderError("--qid must look like Q1661242")
    rows = sparql("""SELECT ?uLabel ?cat WHERE { VALUES ?u { wd:%s }
  OPTIONAL { ?u wdt:P3876 ?c. ?cat schema:about ?c; schema:isPartOf <https://en.wikipedia.org/> }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en,mul" } }""" % identifier)
    category = rows[0].get("cat") if rows else None
    return {"qid": identifier, "name": rows[0].get("uLabel", identifier) if rows else identifier,
            "alumni_category": urllib.parse.unquote(category.rsplit("/wiki/", 1)[-1]).replace("_", " ") if category else None}


# ------------------------------------------------------------------- output

def load_suppressed(path):
    if not path:
        return set()
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return {_norm(line) for line in lines if line.strip() and not line.lstrip().startswith("#")}


def clean(data, suppressed=(), tiers=None, country=None):
    """Apply the contact policy, opt-outs and filters. Returns (data, dropped)."""
    dropped, people = [], []
    for person in data["people"]:
        if _norm(person.get("id")) in suppressed or _norm(person.get("name")) in suppressed:
            continue
        person = dict(person)
        kept = []
        for contact in person.get("contacts") or []:
            reason = check_contact(contact, person.get("living", True))
            if reason:
                dropped.append("%s: %s dropped, %s" % (person.get("name"), contact.get("type"), reason))
            else:
                kept.append(contact)
        person["contacts"] = kept
        person["tier"], person["tier_basis"] = classify_person(person)
        if tiers and person["tier"] not in tiers:
            continue
        place = person.get("location") or {}
        if country and _norm(country) != _norm(place.get("country")):
            continue
        people.append(person)
    people.sort(key=lambda p: (TIER_ORDER[p["tier"]], -(p.get("fame_score") or 0)))
    return dict(data, people=people), dropped


def role_text(person):
    role = person.get("current_role") or {}
    title = (role.get("title") or "").strip()
    return ", ".join(filter(None, [title[:1].upper() + title[1:], role.get("organization")]))


def place_text(person):
    place = person.get("location") or {}
    text = ", ".join(dict.fromkeys(filter(None, [place.get("city"), place.get("country")])))
    return text + (" (employer HQ)" if text and place.get("basis") == "employer headquarters" else "")


def status_text(person):
    if not person.get("living", True):
        return "deceased"
    if not person.get("current_role"):
        return "no current role found"
    return "verified" if person["current_role"].get("verified") else "unverified"


CSV_CONTACTS = ["linkedin", "email", "phone", "whatsapp", "press_contact", "contact_form", "website", "portfolio",
                "company_page", "x", "github", "instagram", "facebook", "youtube", "google_scholar", "orcid"]


def csv_safe(value):
    """Stop spreadsheet apps from running a cell as a formula."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def write_csv(data, path):
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        out = csv.writer(handle)
        out.writerow(["name", "tier", "current_role", "organization", "role_status", "location", "occupations", "education",
                      "alumni_confidence"] + CSV_CONTACTS + ["contact_sources", "wikipedia", "wikidata"])
        for p in data["people"]:
            role = p.get("current_role") or {}
            by_type = {}
            for c in p["contacts"]:
                by_type.setdefault(c["type"], []).append(c["value"])
            education = "; ".join(" ".join(filter(None, [e.get("degree"), e.get("field"), e.get("school"), e.get("year")]))
                                  for e in p.get("education") or [])
            row = [p["name"], TIER_LABEL[p["tier"]], role.get("title"), role.get("organization"), status_text(p), place_text(p),
                   "; ".join((p.get("occupations") or [])[:5]), education, p.get("alumni_confidence")]
            row += ["; ".join(by_type.get(kind, [])) for kind in CSV_CONTACTS]
            row += ["; ".join(sorted({c["source_url"] for c in p["contacts"]})), p.get("wikipedia_url"), p.get("wikidata_url")]
            out.writerow([csv_safe(cell) for cell in row])


def _md(text):
    return re.sub(r"([\\|\[\]<>*_`])", r"\\\1", str(text or "")).replace("\n", " ")


def safe_link(value):
    return value if _host(value) else None


def _md_url(url):
    for char, code in (("(", "%28"), (")", "%29"), ("|", "%7C"), (" ", "%20"), ("<", "%3C"), (">", "%3E")):
        url = url.replace(char, code)
    return url


_LABELS = {"linkedin": "LinkedIn", "x": "X", "github": "GitHub", "youtube": "YouTube", "orcid": "ORCID", "whatsapp": "WhatsApp",
           "google_scholar": "Google Scholar"}


def proof_link(person):
    """The page that confirms the current role, or None while it is unverified."""
    role = person.get("current_role") or {}
    return safe_link(role.get("source_url")) if role.get("verified") else None


def contact_links(person, fmt):
    parts = []
    for c in person["contacts"]:
        label = _LABELS.get(c["type"]) or c["type"].replace("_", " ").capitalize()
        link, shown = safe_link(c["value"]), label
        if not link:
            link, shown = c["source_url"], "%s: %s" % (label, c["value"])
        parts.append(fmt(shown, link))
    return parts


def write_markdown(data, path):
    uni = data["university"]
    lines = ["# Notable alumni of %s" % _md(uni["name"]), "",
             "%d people. Generated %s. Roles marked *unverified* come from open data and may be out of date."
             % (len(data["people"]), data.get("generated", "")), ""]
    for tier, label in TIERS:
        group = [p for p in data["people"] if p["tier"] == tier]
        if not group:
            continue
        lines += ["## %s (%d)" % (label, len(group)), "", "| Name | Role | Status | Location | Contact |", "|---|---|---|---|---|"]
        for p in group:
            link = safe_link(p.get("wikipedia_url")) or safe_link(p.get("wikidata_url"))
            name = "[%s](%s)" % (_md(p["name"]), _md_url(link)) if link else _md(p["name"])
            role = _md(role_text(p) or p.get("description"))
            contacts = contact_links(p, lambda text, url: "[%s](%s)" % (_md(text), _md_url(url)))
            proof = proof_link(p)
            status = "[verified](%s)" % _md_url(proof) if proof else status_text(p)
            lines.append("| %s | %s | %s | %s | %s |" % (name, role, status, _md(place_text(p)), " · ".join(contacts)))
        lines.append("")
    Path(path).write_text("\n".join(lines), encoding="utf-8")


HTML_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>__TITLE__</title><style>
:root{--bg:#f6f7f4;--card:#fff;--ink:#14231d;--mute:#5d6b64;--line:#dde3dd;--brand:#0b5d46;--warn:#8a5300}
@media(prefers-color-scheme:dark){:root{--bg:#0e1714;--card:#15211c;--ink:#e9f0ec;--mute:#9db0a7;--line:#26362f;--brand:#5fd3a8;--warn:#f0b65a}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,sans-serif}
main{max-width:1120px;margin:auto;padding:40px 20px}h1{font-size:30px;line-height:1.2;margin:0 0 6px;text-wrap:balance}
p{color:var(--mute);margin:0}form{display:flex;gap:10px;flex-wrap:wrap;margin:24px 0}
input,select{font:inherit;color:inherit;background:var(--card);border:1px solid var(--line);border-radius:8px;padding:9px 12px}
input{flex:1 1 240px}:focus-visible{outline:2px solid var(--brand);outline-offset:2px}
.wrap{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:12px}
table{width:100%;border-collapse:collapse;min-width:820px}th,td{text-align:left;vertical-align:top;padding:12px 14px;border-top:1px solid var(--line)}
th{border-top:0;font-size:13px;color:var(--mute)}td:first-child{font-weight:600}td:nth-child(2){white-space:nowrap}a{color:var(--brand)}
small{display:block;color:var(--mute);font-weight:400}.unverified{color:var(--warn)}td a{margin-right:10px;white-space:nowrap}
</style></head><body><main><h1>__TITLE__</h1><p id="n"></p>
<form onsubmit="return false"><input id="q" type="search" placeholder="Search name, role, company, place" aria-label="Search">
<select id="t" aria-label="Seniority"><option value="">All levels</option>__OPTIONS__</select></form>
<div class="wrap"><table><thead><tr><th>Name</th><th>Level</th><th>Role</th><th>Location</th><th>Contact</th></tr></thead>
<tbody>__ROWS__</tbody></table></div></main><script>
const q=document.getElementById('q'),t=document.getElementById('t'),n=document.getElementById('n'),rows=[...document.querySelectorAll('tbody tr')];
function f(){let c=0;const s=q.value.toLowerCase();for(const r of rows){const ok=(!t.value||r.dataset.t===t.value)&&r.textContent.toLowerCase().includes(s);r.hidden=!ok;c+=ok}
n.textContent=c+' of '+rows.length+' people. Generated __DATE__. Check unverified roles before you use them.'}
q.oninput=t.onchange=f;f()</script></body></html>"""


def write_html(data, path):
    esc = lambda value: html.escape(str(value or ""), quote=True)
    rows = []
    for p in data["people"]:
        link = safe_link(p.get("wikipedia_url")) or safe_link(p.get("wikidata_url"))
        name = '<a href="%s" rel="noopener">%s</a>' % (esc(link), esc(p["name"])) if link else esc(p["name"])
        contacts = contact_links(p, lambda text, url: '<a href="%s" rel="noopener">%s</a>' % (esc(url), esc(text)))
        status, proof = status_text(p), proof_link(p)
        shown = '<a href="%s" rel="noopener">verified</a>' % esc(proof) if proof else esc(status)
        rows.append('<tr data-t="%s"><td>%s</td><td>%s</td><td>%s<small class="%s">%s</small></td><td>%s</td><td>%s</td></tr>' % (
            p["tier"], name, esc(TIER_LABEL[p["tier"]]), esc(role_text(p) or p.get("description")), esc(status.split()[0]),
            shown, esc(place_text(p)), " ".join(contacts)))
    present = {p["tier"] for p in data["people"]}
    options = "".join('<option value="%s">%s</option>' % (k, esc(label)) for k, label in TIERS if k in present)
    page = HTML_PAGE
    for token, value in (("__TITLE__", esc("Notable alumni of " + data["university"]["name"])), ("__OPTIONS__", options),
                         ("__DATE__", esc(data.get("generated"))), ("__ROWS__", "".join(rows))):
        page = page.replace(token, value)
    Path(path).write_text(page, encoding="utf-8")


def write_outputs(data, out, args):
    tiers = set(args.tier.split(",")) if args.tier else None
    if tiers and tiers - set(TIER_LABEL):
        raise AlumniderError("unknown tier. Use: " + ", ".join(TIER_LABEL))
    data, dropped = clean(data, load_suppressed(args.suppress), tiers, args.country)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    for line in dropped:
        log(line)
    write_csv(data, out / "alumni.csv")
    write_markdown(data, out / "alumni.md")
    write_html(data, out / "alumni.html")
    counts = {}
    for p in data["people"]:
        counts[p["tier"]] = counts.get(p["tier"], 0) + 1
    print(json.dumps({"university": data["university"]["name"], "people": len(data["people"]),
                      "tiers": {k: counts[k] for k, _ in TIERS if k in counts},
                      "unverified_roles": sum(status_text(p) == "unverified" for p in data["people"]),
                      "contacts_kept": sum(len(p["contacts"]) for p in data["people"]), "contacts_dropped": len(dropped),
                      "files": [str(out / f) for f in ("alumni.json", "alumni.csv", "alumni.md", "alumni.html")
                                if (out / f).exists()]}, indent=2, ensure_ascii=False))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="alumnider", description="Find a university's notable alumni from open data, with sources.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("resolve", help="list universities that match a name")
    p.add_argument("university")
    p.add_argument("--location", help="city, region or country")

    filters = argparse.ArgumentParser(add_help=False)
    filters.add_argument("--out", default="alumnider-out", help="output folder (default: alumnider-out)")
    filters.add_argument("--tier", help="keep only these levels, comma separated: " + ", ".join(TIER_LABEL))
    filters.add_argument("--country", help="keep only people located in this country")
    filters.add_argument("--suppress", help="text file of names or Wikidata IDs to leave out, one per line")

    p = sub.add_parser("search", parents=[filters], help="build the alumni list")
    p.add_argument("university")
    p.add_argument("--location", help="city, region or country")
    p.add_argument("--qid", help="Wikidata ID of the university, to skip name matching")
    p.add_argument("--limit", type=int, default=50, help="how many alumni, most famous first (default: 50, max: 500)")
    p.add_argument("--focus", choices=["business"], help="only executives, founders, managers and investors")
    p.add_argument("--include-deceased", action="store_true")

    p = sub.add_parser("render", parents=[filters], help="check an edited alumni.json and rebuild the CSV, Markdown and HTML")
    p.add_argument("input")

    args = parser.parse_args(argv)
    try:
        if args.command == "resolve":
            print(json.dumps(resolve(args.university, args.location)[:8], indent=2, ensure_ascii=False))
        elif args.command == "search":
            if not 1 <= args.limit <= 500:
                raise AlumniderError("--limit must be between 1 and 500")
            data = search(args)
            Path(args.out).mkdir(parents=True, exist_ok=True)
            suppressed = load_suppressed(args.suppress)
            data["people"] = [x for x in data["people"] if _norm(x["id"]) not in suppressed and _norm(x["name"]) not in suppressed]
            (Path(args.out) / "alumni.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            write_outputs(data, args.out, args)
        else:
            data = json.loads(Path(args.input).read_text(encoding="utf-8"))
            write_outputs(data, args.out, args)
    except (AlumniderError, OSError, json.JSONDecodeError) as err:
        print("alumnider: error: %s" % err, file=sys.stderr)
        return 2
    return 0


def cli():
    sys.exit(main())


if __name__ == "__main__":
    cli()
