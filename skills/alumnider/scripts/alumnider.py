#!/usr/bin/env python3
"""Alumnider: find a university's notable alumni from open data, with sources.

Standard library only. Python 3.9+. No API keys.

  alumnider.py search "IIT Bombay" --location Mumbai --limit 50 --out out/
  alumnider.py set    out/alumni.json Q123 --title CEO --org Acme --source https://acme.example/team
  alumnider.py render out/alumni.json --out out/

Run `alumnider.py --help` for every command.
"""
import argparse
import csv
import datetime as dt
import html
import json
import re
import sys
import urllib.parse
from pathlib import Path

from alumnider_check import check_all, review_lines
from alumnider_common import (TIER_LABEL, TIER_ORDER, TIERS, WD_API, AlumniderError, __version__, check_contact, chunks, classify,
                              classify_person, close_browser, fetch_json, host_of, log, main_activity, norm, parallel, qid, sparql, values, year)
from alumnider_sources import (SENIOR, all_categories, blank_person, country_names, engine, github_people, orcid_people, people_from_results,
                               profile, ror_search, run_query, search_queries, site_leads, text_search)

# --------------------------------------------------------------- university

def resolve(name, location=None):
    """Return candidate universities, best first."""
    hits = {}
    queries = [name] if re.search(r"universi|college|institut|school", name, re.I) else [name, name + " university"]
    for query in queries:
        found = fetch_json(WD_API, {"action": "wbsearchentities", "search": query, "language": "en", "uselang": "en",
                                    "type": "item", "limit": 20, "format": "json"})["search"]
        for item in found:
            hits.setdefault(item["id"], item)
    # Also search all languages, so "東京大学" and "Universidad de Guanajuato" work.
    for item in fetch_json(WD_API, {"action": "query", "list": "search", "srsearch": name, "srlimit": 10, "format": "json"})["query"]["search"]:
        hits.setdefault(item["title"], {"id": item["title"]})
    registry = []
    try:
        registry = ror_search(name)
    except AlumniderError as err:
        log("ROR skipped: %s" % err)
    for item in registry[:8]:
        if item["qid"] and item["education"]:
            hits.setdefault(item["qid"], {"id": item["qid"], "label": item["name"]})
    rows = [] if not hits else sparql("""
SELECT ?u ?uLabel ?uDescription ?links ?countryLabel ?cityLabel ?regionLabel ?native ?higher WHERE {
  VALUES ?u { %s }
  FILTER EXISTS { ?u wdt:P31/wdt:P279* wd:Q2385804 }
  ?u wikibase:sitelinks ?links.
  OPTIONAL { ?u wdt:P17 ?country }
  OPTIONAL { ?u wdt:P159|wdt:P131 ?city. OPTIONAL { ?city wdt:P131 ?region } }
  OPTIONAL { ?u wdt:P1448|wdt:P1705 ?native }
  BIND(EXISTS { ?u wdt:P31/wdt:P279* wd:Q38723 } AS ?higher)
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en,mul,es,fr,pt,de,ru,ar,zh,ja" }
}""" % values(hits))
    found = {}
    for row in rows:
        key = qid(row["u"])
        uni = found.setdefault(key, {"qid": key, "name": row.get("uLabel", key), "description": row.get("uDescription", ""),
                                     "country": "", "places": [], "sitelinks": int(row["links"]),
                                     "higher": row.get("higher") == "true", "native": set()})
        uni["native"].add(norm(row.get("native")))
        if row.get("countryLabel") and row["countryLabel"] not in uni["country"]:
            uni["country"] = " / ".join(filter(None, [uni["country"], row["countryLabel"]]))
        for place in (row.get("cityLabel"), row.get("regionLabel")):
            if place and place not in uni["places"]:
                uni["places"].append(place)
    wanted = norm(name)
    for key, uni in found.items():
        names = {norm(uni["name"]), norm(hits[key].get("label")), norm(hits[key].get("match", {}).get("text"))} | uni.pop("native")
        names |= {norm(n) for item in registry if item["qid"] == key for n in item["names"]}
        uni["called"], uni["exact"] = names, wanted in names
        where = norm(" ".join([uni["name"], uni["description"], uni["country"]] + uni["places"]))
        uni["location_match"] = bool(location) and all(w in where.split() for w in norm(location).split())
    # Institutions that Wikidata does not know, or knows without a link to ROR.
    known = {norm(u["name"]) for u in found.values()}
    for item in registry:
        names = {norm(n) for n in item["names"]}
        if item["education"] and item["qid"] not in found and not names & known:
            where = norm(" ".join([item["name"], item["country"]] + item["places"])).split()
            found[item["ror"]] = {"qid": None, "ror": item["ror"], "website": item["website"], "name": item["name"], "names": item["names"],
                                  "description": "", "country": item["country"], "places": item["places"], "sitelinks": 0, "higher": True,
                                  "exact": wanted in names,
                                  "location_match": bool(location) and all(w in where for w in norm(location).split())}
    ranked = sorted(found.values(), key=lambda u: (not u["location_match"], not u["exact"], not u["higher"], -u["sitelinks"]))
    called = {}
    for uni in ranked:
        for text in uni.pop("called", ()) or {norm(n) for n in uni.get("names", [])}:
            called.setdefault(text, set()).add(uni["qid"] or uni["ror"])
    for uni in ranked:
        uni["shared"] = sorted(text for text, owners in called.items() if text and len(owners) > 1)
    return ranked


def pick(candidates, location=None):
    """Choose one university, or raise with the list when it is a real toss-up."""
    if not candidates:
        raise AlumniderError("no university found; try the full official name or add --location")
    best = candidates[0]
    if location and not best["location_match"]:
        raise AlumniderError("no match is located in %r. Candidates:\n%s\nPass --qid to choose one."
                             % (location, describe(candidates)))
    rivals = [c for c in candidates[1:] if c["location_match"] == best["location_match"] and c["exact"] == best["exact"]
              and c["higher"] == best["higher"]
              and c["sitelinks"] * 3 >= best["sitelinks"]]
    if rivals:
        raise AlumniderError("the name is ambiguous. Candidates:\n%s\nAdd --location or pass --qid."
                             % describe([best] + rivals))
    return best


def describe(candidates):
    return "\n".join("  %-11s %s (%s)" % (c["qid"] or c["ror"], c["name"], ", ".join(filter(None, c["places"][:1] + [c["country"]])))
                     for c in candidates[:8])


# ------------------------------------------------------------------- alumni

# Businessperson, entrepreneur, business executive, CEO, manager, investor, banker,
# or anyone recorded as chief executive or chair of an organisation.
_BUSINESS = """FILTER(EXISTS { VALUES ?job { wd:Q43845 wd:Q131524 wd:Q2961975 wd:Q484876 wd:Q2462658 wd:Q557880 wd:Q806798 }
  ?p wdt:P106 ?job } || EXISTS { ?org wdt:P169|wdt:P488 ?p })"""


def list_alumni(uni, limit, include_deceased=False, focus=None):
    """Gather Wikidata IDs from Wikidata, Wikipedia categories and Wikipedia articles: [(id, sitelinks, sources, evidence)]."""
    dead = "" if include_deceased else "FILTER NOT EXISTS { ?p wdt:P570 ?died }"
    if focus == "business":
        dead += " " + _BUSINESS
    fame, sources, evidence = {}, {}, {}
    if uni.get("qid"):
        for r in sparql("""
SELECT DISTINCT ?p ?links WHERE {
  { ?p wdt:P69 wd:%(u)s } UNION { ?part wdt:P361|wdt:P749 wd:%(u)s. ?p wdt:P69 ?part }
  ?p wdt:P31 wd:Q5; wikibase:sitelinks ?links. %(dead)s
} ORDER BY DESC(?links) LIMIT %(n)d""" % {"u": uni["qid"], "dead": dead, "n": max(limit * 3, 300)}):
            fame[qid(r["p"])] = int(r["links"])
            sources[qid(r["p"])] = {"wikidata"}
    counts = {"wikidata": len(fame)}
    others = {}
    try:
        for person in all_categories(uni, limit * 3):
            others.setdefault(person, set()).add("wikipedia_category")
        counts["wikipedia_category"] = len(others)
    except AlumniderError as err:
        log("Wikipedia categories skipped: %s" % err)
    try:
        texts = text_search(uni, 100 if len(fame) + len(others) > limit * 3 else 400)
        counts["wikipedia_text"] = len(texts)
        for person, (lang, sentence) in texts.items():
            others.setdefault(person, set()).add("wikipedia_text")
            evidence[person] = sentence
    except AlumniderError as err:
        log("Wikipedia articles skipped: %s" % err)
    for person in set(others) & set(fame):
        sources[person] |= others[person]
    for batch in chunks(sorted(set(others) - set(fame)), 300):
        for r in sparql("SELECT ?p ?links WHERE { VALUES ?p { %s } ?p wdt:P31 wd:Q5; wikibase:sitelinks ?links. %s }" % (values(batch), dead)):
            fame[qid(r["p"])] = int(r["links"])
            sources[qid(r["p"])] = set(others[qid(r["p"])])
    ranked = sorted(fame, key=lambda p: (-fame[p], p))[:limit]
    return [(p, fame[p], sorted(sources[p]), evidence.get(p)) for p in ranked], counts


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
    wikis = ", ".join("<https://%s.wikipedia.org/>" % lang for lang in uni["languages"])

    def add(items, value):
        if value and value not in items:
            items.append(value)

    for batch in chunks(ids, 60):
        ctx = {"ids": values(batch), "u": uni.get("qid"),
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
  UNION { ?v schema:about ?p; schema:isPartOf ?w. FILTER(?w IN (%s)) BIND("wiki" AS ?k) } } }""" % (ctx["ids"], branches, wikis)):
            person, key, value = people[qid(r["p"])], r["k"], r["v"]
            if key == "wiki":
                if not person["wikipedia_url"] or "//en." in value:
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

        for r in [] if not uni.get("qid") else sparql("""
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
            for r in sparql("""SELECT ?o ?gone ?site ?cityLabel ?countryLabel WHERE { VALUES ?o { %s }
  OPTIONAL { ?o wdt:P576 ?gone } OPTIONAL { ?o wdt:P856 ?site } OPTIONAL { ?o wdt:P159 ?city. OPTIONAL { ?city wdt:P17 ?country } } %s }""" % (values(group), ctx["label"])):
                offices.setdefault(qid(r["o"]), {"city": r.get("cityLabel"), "country": r.get("countryLabel"),
                                                 "gone": bool(r.get("gone")), "site": r.get("site")})
        for r in rows:
            person = people[qid(r["p"])]
            title = _LEADERSHIP.get(r["k"]) or r.get("titleLabel") or ""
            office = offices.get(qid(r.get("o", "")), {})
            role = {"title": title, "organization": r.get("oLabel"), "since": year(r.get("start")),
                    "past": bool(r.get("end") or office.get("gone")), "source_url": person["wikidata_url"], "website": office.get("site"),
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


def add_people(people, new, source):
    """Merge people from a source without Wikidata IDs. The same name at the same school is the same person."""
    index = {}
    for person in people:
        index.setdefault(norm(person["name"]), person)
        for contact in person["contacts"]:
            index.setdefault(contact["value"].lower().rstrip("/"), person)
    added = 0
    for person in new:
        keys = [norm(person["name"])] + [c["value"].lower().rstrip("/") for c in person["contacts"] if c["type"] != "website"]
        match = next((index[k] for k in keys if k in index), None)
        if match is None:
            person.update({"alumni_sources": [source], "notes": []})
            people.append(person)
            added += 1
            for key in keys:
                index[key] = person
            continue
        if source not in match["alumni_sources"]:
            match["alumni_sources"].append(source)
        match["roles"] += person["roles"]
        match["contacts"] += [c for c in person["contacts"] if c["value"] not in [x["value"] for x in match["contacts"]]]
        match["evidence"] = match.get("evidence") or person.get("evidence")
        match["location"] = match["location"] or person["location"]
    return added


def attempt(label, function, default):
    """One source that is down or rate limited must not stop the others."""
    try:
        return function()
    except Exception as err:  # noqa: BLE001
        log("%s skipped: %s" % (label, str(err)[:140]))
        return default


def search(args):
    if args.qid:
        uni = next((u for u in resolve(args.university, args.location) if args.qid in (u["qid"], u.get("ror"))), None)
        if not uni:
            if not re.fullmatch(r"Q\d+", args.qid):
                raise AlumniderError("--qid must look like Q1661242, or be a ROR link from `resolve`")
            uni = {"qid": args.qid, "name": args.university, "country": "", "places": []}
    else:
        uni = pick(resolve(args.university, args.location), args.location)
    uni = profile(uni)
    log("university: %s (%s), languages: %s" % (uni["name"], uni["qid"] or uni["ror"], ", ".join(uni["languages"])))
    # With a focus, read three times as many: people mainly known for something else are removed below.
    ranked, counts = list_alumni(uni, args.limit * (3 if args.focus else 1), args.include_deceased, args.focus)
    log("found in Wikidata and Wikipedia: %d, loading details" % len(ranked))
    details = load_details([r[0] for r in ranked], uni)
    people, this_year = [], dt.date.today().year
    for person_id, links, sources, evidence in ranked:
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
        person.update({"fame_score": links, "alumni_sources": sources, "evidence": evidence, "notes": []})
        people.append(person)
    people = people[:args.limit]

    # Well-known people come first. Self-published professional pages fill the rest of the list.
    room = args.limit - len(people)
    if room > 0:
        log("looking for %d more on ORCID and GitHub" % room)
        found = attempt("ORCID", lambda: orcid_people(uni, room), [])
        codes = attempt("country names", country_names, {}) if found else {}
        for person in found:
            person["location"]["country"] = codes.get(person["location"]["country"], person["location"]["country"])
        if args.focus == "business":
            found = [p for p in found if classify(p["roles"][0]["title"]) not in ("academia", "public_office")]
        counts["orcid"] = len(found)
        add_people(people, found, "orcid")
        found = attempt("GitHub", lambda: github_people(uni, 10), [])
        counts["github"] = len(found)
        add_people(people, found, "github")
    queries = search_queries(uni)
    if engine()[0]:
        results = [x for batch in parallel(run_query, queries, 2) for x in batch or []]
        found = people_from_results(results, uni)
        counts["search_engine"] = len(found)
        add_people(people, found, "search_engine")
        queries = []
    leads, pages = attempt("university website", lambda: site_leads(uni), ([], []))
    counts["university_site"] = len(leads)
    listed = {norm(p["name"]): p for p in people}
    for lead in leads:
        if norm(lead["name"]) in listed:
            listed[norm(lead["name"])]["alumni_sources"].append("university_site")
    leads = [x for x in leads if norm(x["name"]) not in listed]
    people = people[:max(args.limit, 1)]

    for person in people:
        person["current_role"] = choose_current_role(person) if person["living"] else None
    if not args.quick:
        check_all(people, uni, not args.no_browser)
    for person in people:
        person["alumni_sources"] = sorted(set(person["alumni_sources"]))
        person["alumni_confidence"] = "high" if len(person["alumni_sources"]) > 1 else "medium"
        hq = (person["current_role"] or {}).get("hq")
        if not person["location"] and hq:
            person["location"] = dict(hq, basis="employer headquarters")
    if not people and not leads:
        log("no alumni found in any open source; use the searches in review.md")
    return {"tool": "alumnider " + __version__, "generated": dt.date.today().isoformat(),
            "university": {k: uni.get(k) for k in ("qid", "ror", "name", "names", "website", "description", "country", "places")},
            "sources": counts, "alumni_pages": pages, "leads": leads, "queries": queries, "people": people}


def edit(data, args):
    """Record what an agent or a person confirmed, without opening the JSON file."""
    people = data["people"]
    if args.command == "add":
        key = "manual:" + re.sub(r"\W+", "-", norm(args.name))
        person = blank_person(key, args.name, args.source)
        person.update({"description": args.about or "", "alumni_sources": [args.source], "alumni_confidence": "medium", "notes": []})
        if not any(p["id"] == key for p in people):
            people.append(person)
        data["leads"] = [x for x in data.get("leads", []) if norm(x["name"]) != norm(args.name)]
        args.id = key
    person = next((p for p in people if p["id"] == args.id), None)
    if not person:
        raise AlumniderError("no person with id %r" % args.id)
    if args.command == "set" and args.remove:
        people.remove(person)
        return
    if args.title or args.org:
        if not host_of(args.source):
            raise AlumniderError("--source must be the page that shows the role")
        person["current_role"] = {"title": args.title or "", "organization": args.org, "since": None, "source_url": args.source, "verified": True,
                                  "method": "checked by agent"}
    if args.no_role:
        person["current_role"] = None
    if args.city or args.country:
        person["location"] = {"city": args.city, "country": args.country, "basis": "work location"}
    for text in args.contact or []:
        kind, _, value = text.partition("=")
        contact = {"type": kind, "value": value, "basis": args.basis, "source_url": args.source, "verified": True}
        reason = check_contact(contact, person.get("living", True))
        if reason:
            raise AlumniderError("%s not added, %s" % (kind, reason))
        person["contacts"].append(contact)


# ------------------------------------------------------------------- output

def load_suppressed(path):
    if not path:
        return set()
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return {norm(line) for line in lines if line.strip() and not line.lstrip().startswith("#")}


def clean(data, suppressed=(), tiers=None, country=None):
    """Apply the contact policy, opt-outs and filters. Returns (data, dropped)."""
    dropped, people = [], []
    for person in data["people"]:
        if norm(person.get("id")) in suppressed or norm(person.get("name")) in suppressed:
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
        if country and norm(country) != norm(place.get("country")):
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
    role = person["current_role"]
    return "verified" if role.get("verified") else "two sources agree" if role.get("corroborated") else "unverified"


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
    return value if host_of(value) else None


def _md_url(url):
    for char, code in (("(", "%28"), (")", "%29"), ("|", "%7C"), (" ", "%20"), ("<", "%3C"), (">", "%3E")):
        url = url.replace(char, code)
    return url


_LABELS = {"linkedin": "LinkedIn", "x": "X", "github": "GitHub", "youtube": "YouTube", "orcid": "ORCID", "whatsapp": "WhatsApp",
           "google_scholar": "Google Scholar"}


def proof_link(person):
    """The page that confirms the current role, or None while it is unverified."""
    role = person.get("current_role") or {}
    return safe_link(role.get("source_url") if role.get("verified") else role.get("corroborated"))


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
            status = "[%s](%s)" % (status_text(p), _md_url(proof)) if proof else status_text(p)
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
        shown = '<a href="%s" rel="noopener">%s</a>' % (esc(proof), esc(status)) if proof else esc(status)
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
    (out / "review.md").write_text(review_lines(data["people"], data.get("leads") or [], data.get("queries") or []), encoding="utf-8")
    counts = {}
    for p in data["people"]:
        counts[p["tier"]] = counts.get(p["tier"], 0) + 1
    print(json.dumps({"university": data["university"]["name"], "people": len(data["people"]),
                      "tiers": {k: counts[k] for k, _ in TIERS if k in counts},
                      "roles": {k: sum(status_text(p) == k for p in data["people"])
                                for k in ("verified", "two sources agree", "unverified", "no current role found")},
                      "sources": data.get("sources"), "leads": len(data.get("leads") or []),
                      "contacts_kept": sum(len(p["contacts"]) for p in data["people"]), "contacts_dropped": len(dropped),
                      "files": [str(out / f) for f in ("alumni.html", "alumni.csv", "alumni.md", "alumni.json", "review.md")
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
    p.add_argument("--quick", action="store_true", help="skip the checks on employer, personal and Wikipedia pages")
    p.add_argument("--no-browser", action="store_true", help="do not use Playwright for pages that need JavaScript")

    facts = argparse.ArgumentParser(add_help=False)
    facts.add_argument("--title", help="current job title")
    facts.add_argument("--org", help="current organisation")
    facts.add_argument("--no-role", action="store_true", help="the role on file is wrong or has ended")
    facts.add_argument("--city")
    facts.add_argument("--country")
    facts.add_argument("--contact", action="append", metavar="TYPE=VALUE", help="for example email=press@example.org; can be repeated")
    facts.add_argument("--basis", default="self_published", help="self_published, employer_published, press_office or public_profile")

    p = sub.add_parser("set", parents=[facts], help="record a confirmed role, place or contact for one person")
    p.add_argument("input")
    p.add_argument("id", help="first column in review.md")
    p.add_argument("--source", help="the page that shows it")
    p.add_argument("--remove", action="store_true", help="not an alumnus: delete the person")

    p = sub.add_parser("add", parents=[facts], help="add a person, for example a name from the university's alumni page")
    p.add_argument("input")
    p.add_argument("name")
    p.add_argument("--source", required=True, help="the page that shows they studied there")
    p.add_argument("--about", help="one line on why they are notable")

    p = sub.add_parser("ingest", help="read saved web search results and add the people found")
    p.add_argument("input")
    p.add_argument("results", help='JSON list of {"title", "url", "snippet"}')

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
            data["people"] = [x for x in data["people"] if norm(x["id"]) not in suppressed and norm(x["name"]) not in suppressed]
            (Path(args.out) / "alumni.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
            write_outputs(data, args.out, args)
        else:
            data = json.loads(Path(args.input).read_text(encoding="utf-8"))
            if args.command == "render":
                write_outputs(data, args.out, args)
                return 0
            if args.command == "ingest":
                results = json.loads(Path(args.results).read_text(encoding="utf-8"))
                found = people_from_results(results, data["university"])
                before = len(data["people"])
                add_people(data["people"], found, "search_engine")
                for person in data["people"][before:]:
                    person["current_role"], person["alumni_confidence"] = choose_current_role(person), "medium"
                data["sources"] = dict(data.get("sources") or {}, search_engine=len(found))
                print("%d people read from %d results, %d new" % (len(found), len(results), len(data["people"]) - before))
            else:
                edit(data, args)
            Path(args.input).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    except (AlumniderError, OSError, json.JSONDecodeError) as err:
        print("alumnider: error: %s" % err, file=sys.stderr)
        return 2
    finally:
        close_browser()
    return 0


def cli():
    sys.exit(main())


if __name__ == "__main__":
    cli()
