"""Where Alumnider looks for alumni. Every function returns plain data and never asks a language model."""
import os
import re
import urllib.parse

from alumnider_common import (WD_API, AlumniderError, chunks, classify, fetch_json, fetch_page, host_of, log, needs_browser, norm,
                              page_links, page_text, parallel, parsed, sparql, year)

# --------------------------------------------------------------- the university


def ror_search(name):
    """Research Organization Registry: more than 100,000 institutions in every country."""
    items = fetch_json("https://api.ror.org/v2/organizations", {"query": name}).get("items", [])
    found = []
    for item in items:
        place = (item.get("locations") or [{}])[0].get("geonames_details", {})
        ids = {x["type"]: x.get("preferred") or (x.get("all") or [None])[0] for x in item.get("external_ids", [])}
        names = [n["value"] for n in item["names"]]
        label = next((n["value"] for n in item["names"] if "ror_display" in n["types"]), names[0])
        found.append({"ror": item["id"], "name": label, "names": names, "qid": ids.get("wikidata"),
                      "country": place.get("country_name") or "", "places": [p for p in [place.get("name")] if p],
                      "website": next((x["value"] for x in item.get("links", []) if x["type"] == "website"), None),
                      "education": "education" in item.get("types", [])})
    return found


def usable_name(name):
    """Short or bare names such as "MIT" or "Oxford" match too much running text."""
    if re.search(r"[^\x00-ɏ]", name):
        return len(name) >= 3
    return len(name) >= 8 and " " in name


def profile(uni):
    """Add names in every useful language, website, ROR ID and alumni categories to the university."""
    uni.setdefault("names", [uni["name"]])
    uni.update({"languages": ["en"], "categories": {}, "website": uni.get("website"), "ror": uni.get("ror")})
    if uni.get("qid"):
        rows = sparql("""SELECT ?code ?site ?ror ?cat WHERE { VALUES ?u { wd:%s }
  { ?u wdt:P17/wdt:P37/wdt:P424 ?code } UNION { ?u wdt:P856 ?site } UNION { ?u wdt:P6782 ?ror } UNION { ?u wdt:P3876 ?cat } }""" % uni["qid"])
        for row in rows:
            if row.get("code") and row["code"] not in uni["languages"]:
                uni["languages"].append(row["code"])
            uni["website"] = uni["website"] or row.get("site")
            uni["ror"] = uni["ror"] or (row.get("ror") and "https://ror.org/" + row["ror"])
        ids = [uni["qid"]] + [r["cat"].rsplit("/", 1)[-1] for r in rows if r.get("cat")]
        entities = fetch_json(WD_API, {"action": "wbgetentities", "ids": "|".join(ids[:5]), "format": "json",
                                       "props": "labels|aliases|sitelinks"})["entities"]
        entity = entities[uni["qid"]]
        # Keep the country's languages in which the university has an article.
        uni["languages"] = [x for x in uni["languages"] if x == "en" or x.replace("-", "_") + "wiki" in entity.get("sitelinks", {})][:3]
        for code in uni["languages"] + ["mul"]:
            uni["names"] += [x["value"] for x in [entity.get("labels", {}).get(code)] if x]
            uni["names"] += [x["value"] for x in entity.get("aliases", {}).get(code, [])]
        for key in ids[1:5]:
            for site, link in entities.get(key, {}).get("sitelinks", {}).items():
                if site.endswith("wiki") and site != "commonswiki":
                    uni["categories"].setdefault(site[:-4].replace("_", "-"), link["title"])
    if not uni["ror"] or not uni["website"]:
        try:
            match = next((r for r in ror_search(uni["name"]) if r["qid"] == uni.get("qid") and r["qid"]
                          or norm(uni["name"]) in map(norm, r["names"]) and r["country"] in (uni.get("country") or r["country"])), None)
            if match:
                uni["ror"], uni["website"] = uni["ror"] or match["ror"], uni["website"] or match["website"]
                uni["names"] += match["names"]
        except AlumniderError as err:
            log("ROR skipped: %s" % err)
    shared = set(uni.get("shared") or ())  # names that other universities use too say nothing in running text
    uni["names"] = [n for n in dict.fromkeys(uni["names"]) if usable_name(n) and norm(n) not in shared][:12]
    return uni


# ------------------------------------------------------------------- Wikipedia

def wiki_api(lang):
    return "https://%s.wikipedia.org/w/api.php" % lang


def category_members(lang, title, limit=2000):
    """Wikidata IDs of people in an alumni category and the categories directly below it."""
    found, queue, seen = set(), [(title, 0)], set()
    while queue and len(found) < limit:
        category, depth = queue.pop(0)
        if category in seen:
            continue
        seen.add(category)
        params = {"action": "query", "format": "json", "formatversion": 2, "generator": "categorymembers", "gcmtitle": category,
                  "gcmlimit": 500, "gcmtype": "page|subcat", "prop": "pageprops", "ppprop": "wikibase_item"}
        while len(found) < limit:
            data = fetch_json(wiki_api(lang), params)
            for page in data.get("query", {}).get("pages", []):
                if page["ns"] == 14 and depth < 1 and len(queue) < 60:
                    queue.append((page["title"], depth + 1))
                elif page["ns"] == 0 and page.get("pageprops", {}).get("wikibase_item"):
                    found.add(page["pageprops"]["wikibase_item"])
            if "continue" not in data:
                break
            params.update(data["continue"])
    return found


def all_categories(uni, enough):
    """Wikidata IDs from the alumni category in English and the country's languages, then in others while the list is short."""
    titles = dict(uni["categories"])
    if "en" not in titles:
        guesses = [t % n for n in uni["names"][:3] for t in ("Category:%s alumni", "Category:Alumni of %s", "Category:Alumni of the %s")]
        if guesses:
            pages = fetch_json(wiki_api("en"), {"action": "query", "titles": "|".join(guesses), "format": "json",
                                                "formatversion": 2})["query"]["pages"]
            titles.update({"en": p["title"] for p in pages if not p.get("missing")})
    first = [x for x in titles if x in uni["languages"]]
    others = sorted((x for x in titles if x not in first), key=lambda x: x not in ("de", "fr", "es", "ru", "ja", "it", "pt", "ar", "zh"))[:8]
    people = set()
    for lang in first + others:
        if lang in others and len(people) >= enough:
            break
        try:
            people |= category_members(lang, titles[lang])
        except AlumniderError as err:
            log("%s Wikipedia category skipped: %s" % (lang, err))
    return people


# Words that say "studied here", as opposed to "worked here" or "spoke here".
STUDIED = re.compile(
    r"graduat|alumn|alma.?mater|studied|studying|\bhis studies|\bher studies|\btheir studies|degree|bachelor|master'?s|\bB\.?A\.?\b|\bB\.?Sc|\bM\.?B\.?A\b|\bM\.?Sc|\bPh\.?D|doctorate"
    r"|\bLL\.?[BM]\b|\bB\.?Tech|\bM\.?Tech|\bdiplomas?\b|educated|\beducation\s*=|attended|enrol|estudi[óa]|estudiar|\bestudios\b|curs[óo]\b|egresad|licenciad|licenciatura|se tituló|bacharel"
    r"|formou|formad[oa]|estudou|estudante|mestrado|diplôm|étudi[éea]|\bétudes\b|licence|maîtrise|studier|studium|absolvent|promovier|abschluss|laurea|\bstudiò|\bsi è laureat"
    r"|\bkuliah|\blulus|\bsarjana|mezun|öğren|okudu|absolw|ukończy|\bstudia\b|studeer|afgestudeerd|tốt nghiệp|học tại|окончил|выпускни|учил"
    r"|закінчи|студе|обучал|تخرج|خريج|درس|شهادة|فارغ التحصیل|تعلیم حاصل|स्नातक|शिक्षा प्राप्त|पढ़ाई|স্নাতক|பட்டம்|毕业|畢業|就读|就讀|学位|學位|卒業|졸업|학사|จบการศึกษา"
    r"|สำเร็จการศึกษา|αποφοίτ|σπούδασ|בוגר|למד", re.I)
WORKED = re.compile(r"\bprofess|\blectur|\bfaculty\b|\bteach|\btaught|\bcouncil\b|\btrustee|\bdean\b|\bcoach|\bdirector\b|\bworked\b|\bappointed\b|\bjoined\b"
                    r"|\bmoved to\b|\bemployed\b|\bstaff\b|\bresearcher at\b|\bfellow\b|\bchancellor\b|\bspoke|\bspeech|\bvisit|profesor|docente|catedr|dozent"
                    r"|enseign|insegn|\bpublish|\bpress\b", re.I)
NOT_STUDIED = re.compile(r"honorary|honoris causa|honoraire|honorar|Ehrendoktor|名誉|\breject|\bdenied\b|\bdeclin|turned down|\bapplied (to|for)\b|\bfund\b|\bendow"
                         r"|\bdonat|summer (program|school|course)|rechaz|recus|mong muốn|\bproposal\b|founding faculty", re.I)
# The sentence is about a relative or a partner, not about the person.
RELATIVE = re.compile(r"\b(daughters?|sons?|wife|husband|brothers?|sisters?|father|mother|parents|children|couple|spouse|grand(?:father|mother|son|daughter)|fianc[eé]e?"
                      r"|hij[oa]s?|madre|padre|espos[oa]|herman[oa]s?|filh[oa]s?|mãe|pai|fille|fils|père|mère|épouse|tochter|sohn|ehefrau|ehemann|vater|mutter|bố|mẹ|cha|vợ|chồng"
                      r"|con (?:trai|gái)|родител\w*|мать|отец|отца|брат\w*|сестра|сын|дочь|жена|муж)\b", re.I)
AFTER_NAME = re.compile(r"^\W{0,3}(graduates?\b|alumn|class of)|^[^,;.|]{0,60}(studier|absolvier|promov|mezun|okudu|öğrenim gör)", re.I)


def plain(wikitext):
    text = re.sub(r"(?is)<ref[^>/]*/>|<ref.*?</ref>|<!--.*?-->", " ", wikitext)
    text = re.sub(r"(?is)\{\{\s*(?:cit|cytuj|literatur|ouvrage|article|lien web|internetquelle|webarchiv)[^{}]*\}\}", " ", text)
    text = re.sub(r"\[\[(?:File|Image|Category|Archivo|Fichier|Datei)[^\]]*\]\]", " ", text)
    text = re.sub(r"\[\[([^\]|]*)\|([^\]]*)\]\]", r"\2 ‹\1›", text)  # keep the link target: it is the full name
    return re.sub(r"\[\[|\]\]|'{2,}|&nbsp;", " ", text)


def mentions(text, names):
    """(sentence, start, end) wherever the university's name appears, skipping longer names such as "New York University"."""
    for part in re.split(r"(?<=[a-z\d\)›]{2}[.;])\s|[。\n]", text):
        for name in names:
            for match in re.finditer(re.escape(name), part, re.I):
                before = re.search(r"([^\W\d_]+)[\s-]$", part[:match.start()])
                word = before.group(1) if before else ""
                if word[:1].isupper() and word.lower() not in ("the", "at", "from", "in", "of", "and", "la", "el", "die", "der"):
                    continue
                if re.match(r"\w", part[match.end():]) and name.isascii():
                    continue
                yield part.strip(), match.start(), match.end()
                break


def studied_here(wikitext, names):
    """The sentence that shows the person studied here, or None. When in doubt, None: a wrong alumnus is worse than a missing one."""
    for sentence, start, end in mentions(plain(wikitext), names):
        after = sentence[end:]
        if re.match(r"\s*(›|‹[^›]*›)?\s*[–-]?\s*(?!(?:In|At|He|She|The|After|Before|With|Faculty|School|Law|College|Business|Medical)\b)[A-ZÀ-Þ][^\W\d_]+", after) \
                and not re.search(r"\|[^=|]{2,40}=", sentence[:start]):
            continue  # "Universidad del Pacífico Sur" is another university
        field = re.match(r"\s*\|[^=|]{2,40}=", sentence)  # an info box line such as "| alma_mater = ..."
        if field:
            if STUDIED.search(field.group(0)) and not re.match(r"\s*‹?[^›]*›?\s*[–-]\s*[A-Z]", after) and not NOT_STUDIED.search(sentence):
                return tidy(sentence)
            continue
        before = re.split(r"[|;•]", sentence[max(0, start - 110):start])[-1]
        cues = list(STUDIED.finditer(before))
        gap = before[cues[-1].end():] if cues else ""
        if cues and cues[-1].group(0).lower().startswith("alma") and len(gap) > 25:
            cues = []  # "her alma mater, X, and Y": Y is something else
        ok = bool(cues) and not WORKED.search(gap)
        if not ok and not WORKED.search(before):
            # Verb after the name: Japanese, Hindi, Turkish, German, or "a Babson College graduate".
            ok = bool(AFTER_NAME.search(after) or not sentence[start:end].isascii() and STUDIED.search(re.split(r"[、,;|।]", after[:50])[0]))
        if ok and not NOT_STUDIED.search(sentence[max(0, start - 160):end + 60]) and not RELATIVE.search(sentence[:start]):
            return tidy(sentence)
    return None


def tidy(sentence):
    return re.sub(r"\s+", " ", re.sub(r"‹[^›]*›|<[^>]+>|\{\{[^{}]*\}\}", " ", sentence)).strip(" |")[:240]


def wiki_texts(lang, titles):
    """{title: (wikidata id, wikitext)}"""
    def batch(group):
        data = fetch_json(wiki_api(lang), {"action": "query", "prop": "revisions|pageprops", "rvprop": "content", "rvslots": "main",
                                           "ppprop": "wikibase_item", "titles": "|".join(group), "redirects": 1, "format": "json",
                                           "formatversion": 2}, post=True)
        pages = data.get("query", {}).get("pages", [])
        return {p["title"]: (p.get("pageprops", {}).get("wikibase_item"), p["revisions"][0]["slots"]["main"]["content"])
                for p in pages if p.get("revisions")}
    found = {}
    for part in parallel(batch, list(chunks(titles, 50)), 1):
        found.update(part or {})
    return found


def text_search(uni, pages):
    """People whose Wikipedia article says they studied here: {wikidata id: (language, sentence)}."""
    if not uni["names"]:
        return {}
    living = fetch_json(WD_API, {"action": "wbgetentities", "sites": "enwiki", "titles": "Category:Living people", "props": "sitelinks",
                                 "format": "json"})["entities"]
    links = next(iter(living.values())).get("sitelinks", {})
    found = {}
    for lang in uni["languages"]:
        category = links.get(lang.replace("-", "_") + "wiki", {}).get("title")
        titles = []
        for name in uni["names"][:5]:
            query = '"%s"' % name.replace('"', "") + (' incategory:"%s"' % category.split(":", 1)[-1] if category else "")
            try:
                data = fetch_json(wiki_api(lang), {"action": "query", "list": "search", "srsearch": query, "srlimit": min(pages, 500),
                                                   "srsort": "incoming_links_desc", "srprop": "", "format": "json"}, attempts=2)
                titles += [x["title"] for x in data.get("query", {}).get("search", [])]
            except AlumniderError as err:
                log("%s Wikipedia search skipped: %s" % (lang, err))
        for person, text in wiki_texts(lang, list(dict.fromkeys(titles))[:pages]).values():
            sentence = person and person not in found and studied_here(text, uni["names"])
            if sentence:
                found[person] = (lang, sentence)
    return found


# ---------------------------------------------- self-published professional pages

SENIOR = {"founder", "c_suite", "board", "vp_head", "director", "manager", "public_office", "academia"}
_HOSTS = (("linkedin.com", "linkedin"), ("github.com", "github"), ("twitter.com", "x"), ("x.com", "x"), ("instagram.com", "instagram"),
          ("facebook.com", "facebook"), ("youtube.com", "youtube"), ("scholar.google.", "google_scholar"), ("orcid.org", "orcid"))


def link_type(url):
    host = host_of(url)
    for needle, kind in _HOSTS:
        if host == needle or host.endswith("." + needle) or (needle.endswith(".") and needle in host):
            return kind
    return "website"


def blank_person(key, name, source_url, **extra):
    person = {"id": key, "name": name, "description": "", "wikidata_url": None, "wikipedia_url": None, "living": True, "birth_year": None,
              "occupations": [], "citizenship": [], "education": [], "roles": [], "current_role": None, "location": None, "contacts": [],
              "fame_score": 0, "source_url": source_url}
    person.update(extra)
    return person


FREE_MAIL = re.compile(r"@(gmail|googlemail|yahoo|ymail|hotmail|outlook|live|msn|icloud|me|aol|proton(mail)?|gmx|web|mail|yandex|qq|163|126|rediffmail)\.", re.I)


def orcid_people(uni, want):
    """Researchers and professionals who list a degree from this university on their own ORCID page."""
    if not uni["ror"] and not uni["names"]:
        return []
    terms = ['ror-org-id:"%s"' % uni["ror"]] if uni["ror"] else []
    terms += ['affiliation-org-name:"%s"' % n.replace('"', "") for n in uni["names"][:2]]
    titles = "Professor OR Director OR Founder OR CEO OR Dean OR Manager OR Head OR President OR Chief"
    ids = []
    for extra in (" AND (%s)" % titles, ""):  # people with a senior title somewhere in the record come first
        data = fetch_json("https://pub.orcid.org/v3.0/expanded-search/", {"q": "(%s)%s" % (" OR ".join(terms), extra), "rows": min(want * 5, 200)})
        ids += [x["orcid-id"] for x in data.get("expanded-result") or []]
    names = {norm(n) for n in uni["names"]}

    def here(org):
        listed = org.get("disambiguated-organization") or {}
        return norm(org.get("name")) in names or (uni["ror"] and listed.get("disambiguated-organization-identifier") == uni["ror"])

    def groups(record, section, key):
        for group in record["activities-summary"].get(section, {}).get("affiliation-group", []):
            for item in group.get("summaries", []):
                yield item[key]

    def read(orcid):
        record = fetch_json("https://pub.orcid.org/v3.0/%s/record" % orcid, {})
        schools = [e for e in groups(record, "educations", "education-summary") if here(e["organization"])]
        jobs = [e for e in groups(record, "employments", "employment-summary") if not e.get("end-date") and e.get("role-title")
                and classify(e["role-title"]) in SENIOR]
        about = record.get("person") or {}
        name = about.get("name") or {}
        full = (name.get("credit-name") or {}).get("value") or " ".join(
            (name.get(k) or {}).get("value", "") for k in ("given-names", "family-name")).strip()
        if not schools or not jobs or " " not in full:
            return None
        page = "https://orcid.org/" + orcid
        start = lambda e: ((e.get("start-date") or {}).get("year") or {}).get("value")
        job = max(jobs, key=lambda e: start(e) or "0")
        person = blank_person("orcid:" + orcid, full, page)
        person["education"] = [{"school": e["organization"]["name"], "degree": e.get("role-title"), "field": e.get("department-name"),
                                "year": ((e.get("end-date") or {}).get("year") or {}).get("value")} for e in schools]
        address = job["organization"].get("address") or {}
        person["roles"] = [{"title": job["role-title"].strip(), "organization": job["organization"]["name"], "since": start(job), "past": False,
                            "source_url": page, "hq": None, "from": "orcid"}]
        person["location"] = {"city": address.get("city"), "country": address.get("country"), "basis": "work location"}
        person["contacts"].append({"type": "orcid", "value": page, "basis": "self_published", "source_url": page, "verified": True})
        for link in (about.get("researcher-urls") or {}).get("researcher-url", []):
            url = (link.get("url") or {}).get("value")
            person["contacts"].append({"type": link_type(url), "value": url, "basis": "self_published", "source_url": page, "verified": True})
        # Addresses the person made public. Private mailboxes are left out: these are not always public figures.
        work = [m for m in (about.get("emails") or {}).get("email", []) if not FREE_MAIL.search(m["email"])]
        for mail in work[:1]:
            person["contacts"].append({"type": "email", "value": mail["email"], "basis": "self_published", "source_url": page, "verified": True})
        person["evidence"] = "Lists the degree on their own ORCID page"
        return person
    ids = list(dict.fromkeys(ids))[:want * 5]
    return [p for p in parallel(read, ids, 8) if p][:want]


def country_names():
    return {r["code"]: r["cLabel"] for r in sparql("""SELECT ?code ?cLabel WHERE { ?c wdt:P297 ?code; wdt:P31 wd:Q3624078.
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en" } }""") if r.get("cLabel")}


def github_people(uni, want):
    """Well-followed developers who name the university as their school in their public bio."""
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    headers = {"Authorization": "Bearer " + token} if token else {}
    logins = []
    for name in uni["names"][:2]:
        data = fetch_json("https://api.github.com/search/users", {"q": '"%s" in:bio followers:>=100' % name.replace('"', ""), "sort": "followers",
                                                                 "per_page": want}, headers=headers, attempts=1)
        logins += [x["login"] for x in data.get("items", []) if x["type"] == "User"]
    people = []
    for login in list(dict.fromkeys(logins))[:want]:
        user = fetch_json("https://api.github.com/users/" + urllib.parse.quote(login), {}, headers=headers, attempts=1)
        bio, page = re.sub(r"\s+", " ", user.get("bio") or ""), user["html_url"]
        if not re.search(r"alum|grad|studied|\bex\b|'\d\d|degree|\bB\.?S|\bM\.?S|\bPh\.?D", bio, re.I) or " " not in (user.get("name") or ""):
            continue
        if re.search(r"student|undergrad|sophomore|freshman|junior at|pursuing", bio, re.I):
            continue
        person = blank_person("github:" + login, user["name"], page, description=bio[:160], evidence="GitHub bio: " + bio[:200])
        if user.get("company") and classify(bio):
            title = next((p.strip() for p in re.split(r"[|,.;•·]| at | of | @", bio) if classify(p)), "")
            title = re.sub(r"^(I am|I'm|Currently)( an?| the)?\s+", "", title, flags=re.I)[:80]
            person["roles"] = [{"title": title, "organization": user["company"].strip(" @"), "since": None, "past": False, "source_url": page,
                                "hq": None, "from": "github"}]
        if user.get("location"):
            person["location"] = {"city": user["location"][:80], "country": None, "basis": "work location"}
        person["contacts"].append({"type": "github", "value": page, "basis": "self_published", "source_url": page, "verified": True})
        for kind, value in (("email", user.get("email")), ("website", user.get("blog"))):
            if value:
                value = value if kind == "email" or host_of(value) else "https://" + value
                person["contacts"].append({"type": kind if kind == "email" else link_type(value), "value": value, "basis": "self_published",
                                           "source_url": page, "verified": True})
        people.append(person)
    return people


# ---------------------------------------------------------------- search engines

def search_queries(uni):
    """Queries that find public profiles through a search engine. The profile sites themselves are not opened."""
    name = uni["names"][0] if uni["names"] else uni["name"]
    local = next((n for n in uni["names"] if not n.isascii()), None)
    queries = ['site:linkedin.com/in "%s" (%s)' % (name, roles) for roles in
               ('founder OR "co-founder"', 'CEO OR "chief executive" OR "managing director"', 'CTO OR CFO OR COO OR "chief officer"',
                '"vice president" OR "head of"', 'director', 'manager')]
    queries += ['"%s" "distinguished alumni" OR "notable alumni"' % name, '"graduated from %s" founder OR CEO OR minister OR director' % name]
    if local:
        queries.append('"%s" site:linkedin.com/in' % local)
    return queries


def engine():
    for name, key in (("searxng", "SEARXNG_URL"), ("brave", "BRAVE_API_KEY"), ("serper", "SERPER_API_KEY")):
        if os.environ.get(key):
            return name, os.environ[key]
    return None, None


def run_query(query):
    """[{"title", "url", "snippet"}] from the configured search service."""
    name, key = engine()
    if name == "searxng":
        data = fetch_json(key.rstrip("/") + "/search", {"q": query, "format": "json"}, attempts=2).get("results", [])
        return [{"title": r.get("title"), "url": r.get("url"), "snippet": r.get("content")} for r in data]
    if name == "brave":
        data = fetch_json("https://api.search.brave.com/res/v1/web/search", {"q": query, "count": 20},
                          headers={"X-Subscription-Token": key}, attempts=2)
        return [{"title": r.get("title"), "url": r.get("url"), "snippet": r.get("description")} for r in data.get("web", {}).get("results", [])]
    if name == "serper":
        data = fetch_json("https://google.serper.dev/search", {}, headers={"X-API-KEY": key}, body={"q": query, "num": 20}, attempts=2)
        return [{"title": r.get("title"), "url": r.get("link"), "snippet": r.get("snippet")} for r in data.get("organic", [])]
    return []


def people_from_results(results, uni):
    """Turn "Name - Title - Company | LinkedIn" results into people, when the result itself names the university."""
    people, names = [], [norm(n) for n in uni["names"]] or [norm(uni["name"])]
    for result in results:
        url, title = result.get("url") or "", re.sub(r"<[^>]+>", "", result.get("title") or "")
        snippet = re.sub(r"<[^>]+>", "", result.get("snippet") or "")
        match = re.match(r"https?://(?:[a-z]+\.)?linkedin\.com/in/([^/?#]+)", url)
        if not match or not any(n in norm(title + " " + snippet) for n in names):
            continue
        parts = [p.strip() for p in re.split(r"\s+[-–—|]\s+", re.sub(r"\s*[|·-]\s*LinkedIn.*$", "", title)) if p.strip(" .…")]
        if not parts or " " not in parts[0]:
            continue
        role = next((p for p in parts[1:] if classify(p)), None) or next(
            (m.group(0).strip() for m in re.finditer(r"[^.·|]{3,90}", snippet) if classify(m.group(0)) in SENIOR), "")
        tier = classify(role)
        if tier not in SENIOR or re.search(r"\bstudent\b|intern\b|former|\bex-", role, re.I):
            continue
        split = re.split(r"\s+(?:at|@|chez|bei|en)\s+|,\s+", role, maxsplit=1)
        org = split[1] if len(split) > 1 else next((p for p in parts[1:] if p != role), None)
        profile_url = "https://www.linkedin.com/in/" + match.group(1)
        person = blank_person("linkedin:" + urllib.parse.unquote(match.group(1)).lower(), re.sub(r",.*| \(.*", "", parts[0]), profile_url,
                              evidence="Search result: " + snippet[:200])
        person["roles"] = [{"title": split[0][:90], "organization": org and org[:90], "since": None, "past": False, "source_url": profile_url,
                            "hq": None, "from": "search"}]
        person["contacts"] = [{"type": "linkedin", "value": profile_url, "basis": "public_profile", "source_url": profile_url, "verified": False}]
        people.append(person)
    return people


# ------------------------------------------------------- the university's own site

ALUMNI_LINK = re.compile(r"alumn|distinguished|notable|hall.?of.?fame|success.?stor|famous|egresad|ex-?alunos|anciens|absolvent|ehemalige|laureati"
                         r"|mezun|absolwen|выпускник|випускник|خريج|دانش.?آموخت|पूर्व छात्र|校友|卒業|동문|ศิษย์เก่า|cựu sinh viên", re.I)
BEST_LINK = re.compile(r"distinguished|notable|hall.?of.?fame|award|famous|success|stories|profile|destacad|illustre|prominent|杰出|傑出|知名", re.I)
_NOT_A_NAME = re.compile(
    r"\b(universit\w*|college|institut\w*|school|faculty|department|alumni|alumnus|alumna|award\w*|news|event\w*|contact|about|office|center|centre|research|"
    r"program\w*|student\w*|campus|library|association|network|foundation|privacy|policy|read|more|our|the|your|of|and|for|in|to|with|view|all|home|"
    r"day|year|class|annual|board|committee|council|chapter\w*|career\w*|services|support|give|giving|donate|admission\w*|academic\w*|engineering|"
    r"science\w*|business|management|medicine|law|arts|technology|social|media|quick|links|follow|us|join|update|reunion|homecoming|magazine|"
    r"online|international|national|global|community|health|sports?|january|february|march|april|may|june|july|august|september|october|november|"
    r"december|facebook|twitter|linkedin|instagram|youtube|page|site|map|study|apply|life|degree\w*|courses?|message|vice|chancellor|president|"
    r"director|hall|fame|distinguished|notable|success|stories|story|shop|stars?|donor\w*|honou?r\w*|extensions?|eje|street|forever|bank|limited|ltd|inc|company|group|ministry|government|republic|"
    r"united|new|north|south|east|west|africa\w*|asia\w*|america\w*|europe\w*|india\w*)\b", re.I)
_NAME = re.compile(r"(?:(?:Dr|Prof|Mr|Mrs|Ms|Sir|Dame|Hon|Eng|Justice|Ambassador|Amb|Ing|Lic|Dra)\.?\s+)*"
                   r"([A-ZÀ-ÞŁŚŠŽ][\w'’.-]+(?:\s+(?:(?:de|da|del|dos|van|von|bin|al|el|la|ben|ibn)\s+)?[A-ZÀ-ÞŁŚŠŽ][\w'’.-]*){1,4})$")


def site_leads(uni, max_pages=12):
    """Names on the alumni pages of the university's own website. Returns (leads, pages)."""
    start = uni.get("website")
    if not start or not host_of(start):
        return [], []
    domain = re.sub(r"^www\d?\.", "", host_of(start))
    home = fetch_page(start) or fetch_page(start.replace("http://", "https://"))
    if needs_browser(home) or not home:
        home = fetch_page(start, browser=True) or home
    if not home:
        return [], []
    menu = {norm(x) for x in page_text(home).split("\n")}
    domains = {domain, re.sub(r"^www\d?\.", "", host_of(home["url"]))}
    queue, seen, leads, pages = [(home, 0)], {home["url"].rstrip("/")}, {}, []
    while queue and len(pages) < max_pages:
        page, depth = queue.pop(0)
        if depth:
            pages.append(page["url"])
            for lead in names_on_page(page, menu):
                leads.setdefault(norm(lead["name"]), lead)
        if depth >= 2:
            continue
        links = [(u.split("#")[0], t) for u, t in page_links(page) if ALUMNI_LINK.search(u + " " + t)
                 and any(host_of(u) == d or host_of(u).endswith("." + d) for d in domains)
                 and not re.search(r"\.(pdf|jpe?g|png|docx?|zip)$|login|signin|register|donat|calendar", u, re.I)]
        links.sort(key=lambda item: not BEST_LINK.search(" ".join(item)))
        for url, _ in links[:8 if depth else 10]:
            if url.rstrip("/") in seen or len(seen) > max_pages * 2:
                continue
            seen.add(url.rstrip("/"))
            found = fetch_page(url)
            if needs_browser(found):
                found = fetch_page(url, browser=True)
            if found:
                queue.append((found, depth + 1))
    return list(leads.values()), pages


def names_on_page(page, menu=()):
    """Names shown as headings, captions or bold text, with the words that follow them."""
    lines = parsed(page)["body"].split("\n")
    marked = {norm(x) for x in page["marked"] if len(x) < 80}
    leads = []
    for i, line in enumerate(lines):
        raw = line
        line = re.sub(r"[,\s]+[A-Z][\w./]*\s?[’'‘]\d\d.*$", "", line.strip(" ,:;-–•"))  # "Ana Cruz MBA’08"
        match = _NAME.match(line) if len(line) < 60 else None
        if not match or line.isupper() or norm(line) not in marked and norm(raw) not in marked or norm(line) in menu or _NOT_A_NAME.search(match.group(1)):
            continue
        after = " ".join(lines[i + 1:i + 4])[:140]
        if classify(after) or STUDIED.search(after) or re.search(r"\b(19|20)\d\d\b", after):
            leads.append({"name": match.group(1), "context": after, "url": page["url"]})
    return leads
