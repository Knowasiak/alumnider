"""Check roles and find published contacts by reading pages. No language model is involved."""
import re
import urllib.parse

from alumnider_common import WD_API, chunks, classify, fetch_json, fetch_page, host_of, log, main_activity, needs_browser, norm, page_links, page_text, parallel
from alumnider_sources import link_type, plain, studied_here, wiki_texts

PAST = re.compile(r"\b(former|formerly|ex-|erstwhile|previously|was|were|had been|served|until|past|retired|late|stepped down|resigned"
                  r"|ex[- ]?presidente|ancien|ancienne|ehemalig\w*|antig[uo]a?)\b", re.I)
ROLE_IN_LEAD = re.compile(
    r"\b(?:is|serves as|currently)\b[^.]{0,160}?\b((?:(?:co-?)?founder|chief [a-z]+(?: [a-z]+)? officer|chief executive|C[ETFO]O|chair(?:man|woman|person)?"
    r"|president|managing director|executive director|vice[- ]chancellor|director|dean)"
    r"(?:(?:,| and|, and| &) (?:(?:co-?)?founder|chief [a-z]+(?: [a-z]+)? officer|chief executive|C[ETFO]O|chair(?:man|woman|person)?"
    r"|president|managing director))*)\s+(?:of|at)\s+(?:the\s+)?([A-Z0-9][\w&'-]*(?:\.[\w&'-]+)*(?:\s+(?:of|and|for|the|&|[A-Z0-9][\w&'-]*(?:\.[\w&'-]+)*))*)")
JOB = re.compile(r"\b(?:(?:associate|assistant|full|distinguished|emeritus|visiting|senior|managing|executive|vice|deputy) )*(?:professor(?: emeritus)?|lecturer"
                 r"|researcher|dean|provost|rector|president|chancellor|director|head|chair|partner|manager|founder|co-founder|chief [a-z]+ officer)\b", re.I)
LEADING = {"founder", "c_suite", "board", "director"}
LEADERS = re.compile(r"leader|management|team|board|director|governance|executive|people|about|who-we-are|our-story|vorstand|direction|equipo|"
                     r"directiva|gobierno|diretoria|quienes", re.I)
CONTACT = re.compile(r"contact|about|press|media|booking|speak|bio|contacto|kontakt|impressum", re.I)


def lead(wikitext):
    """Opening paragraphs of an article, without templates."""
    text = wikitext[:30000]
    for _ in range(6):
        text, n = re.subn(r"\{\{[^{}]*\}\}", " ", text)
        if not n:
            break
    text = re.sub(r"(?s)^\s*\{\|.*?\|\}", " ", text).split("\n==")[0]
    text = re.sub(r"\((?:[A-Z]{2,6}|\W*)\)", " ", re.sub(r"‹[^›]*›", "", plain(text)))
    return re.sub(r"\s+([,.;)])", r"\1", re.sub(r"\s+", " ", text)).strip()[:1800]


def offices(wikitext):
    """Offices in the article's info box: [(title, has ended)]."""
    box = {}
    for line in plain(wikitext[:20000]).split("\n|"):
        key, _, value = line.partition("=")
        if len(key) < 40:
            value = re.split(r"(?i)<br|\{\{(?:plainlist|ubl|small)|\n", value.strip())[0]
            value = re.sub(r"\s+", " ", re.sub(r"‹[^›]*›|<[^>]+>|\{\{[^{}|]*\|?|\}\}", " ", value)).strip(" |")
            box[key.strip().lower()] = value
    found = []
    for key, value in box.items():
        match = re.fullmatch(r"(office|order|jr/sr|title)(\d*)", key)
        if not match or not value or not (box.get("term_start" + match.group(2)) or box.get("term" + match.group(2))):
            continue
        end = box.get("term_end" + match.group(2), "") or (box.get("term" + match.group(2), "") if "term_start" + match.group(2) not in box else "")
        title = re.sub(r"^\d+(st|nd|rd|th) ", "", value.split("|")[0]).strip()
        if classify(title) and len(title) < 120:
            found.append((title, bool(re.search(r"\d{4}", end)) and not re.search(r"present|incumbent", end, re.I)))
    return found


def apply_offices(person, listed):
    """Use the info box to confirm an office, replace an old one, or clear one that has ended."""
    role = person.get("current_role")
    if not listed or (role and classify(role["title"]) not in ("public_office", "board", "c_suite", None)):
        return
    small = {"of", "the", "and", "for", "member", "minister", "in"}
    words = lambda text: set(norm(text).split()) - small
    def alike(mine, title):
        a, b = words(mine["title"] + " " + (mine.get("organization") or "")), words(title)
        return len(a & b) >= 0.6 * max(1, min(len(a), len(b)))

    current = [title for title, ended in listed if not ended]
    match = next((r for r in ([role] if role else []) + person["roles"] if current and not r.get("past") and r["title"] and alike(r, current[0])), None)
    if match:  # the first office in the box is the main one, and Wikidata lists it too
        person["current_role"] = dict(match, corroborated=person["wikipedia_url"], verified=False)
    elif current:
        if role:
            person["notes"].append("Wikidata has: %s" % ", ".join(filter(None, [role["title"], role.get("organization")])))
        person["current_role"] = {"title": current[0], "organization": None, "since": None, "source_url": person["wikipedia_url"], "verified": False,
                                  "from": "wikipedia"}
    elif role and (classify(role["title"]) == "public_office" or any(alike(role, t) for t, _ in listed)):
        person["notes"].append("Wikipedia shows that this office has ended: %s" % role["title"])
        person["current_role"] = None


def same_org(a, b):
    drop = r"\b(inc|ltd|limited|llc|plc|corp|corporation|company|co|group|the|sa|ag|gmbh|pvt|private|technologies)\b"
    a, b = (re.sub(r"\s+", " ", re.sub(drop, "", norm(x))).strip() for x in (a, b))
    return bool(a and b) and (a == b or (len(min(a, b, key=len)) > 4 and (" %s " % a in " %s " % b or " %s " % b in " %s " % a)))


def names_match(name, text):
    """Position just after the name when the first and last name stand close together, else None."""
    parts = [p for p in norm(name).split() if len(p) > 1]
    if not parts:
        return None
    words = [(norm(m.group()), m.end()) for m in re.finditer(r"\w+", text)]
    for i, (word, end) in enumerate(words):
        if word == parts[0]:
            if len(parts) == 1:
                return end
            for other, stop in words[i + 1:i + 5]:
                if other == parts[-1]:
                    return stop
    return None


def check_wikipedia(people, uni):
    """Compare each role with the opening of the person's article. Also confirms the degree."""
    groups = {}
    for person in people:
        url = person.get("wikipedia_url")
        if url:
            lang = host_of(url).split(".")[0]
            groups.setdefault(lang, {})[urllib.parse.unquote(url.rsplit("/wiki/", 1)[-1]).replace("_", " ")] = person
    for lang, titles in groups.items():
        for title, (key, text) in wiki_texts(lang, list(titles)).items():
            person = titles.get(title) or next((p for p in titles.values() if p["id"] == key), None)
            if not person:
                continue
            sentence = studied_here(text, uni["names"])
            if sentence:
                person["evidence"] = person.get("evidence") or sentence
                if "wikipedia_text" not in person["alumni_sources"]:
                    person["alumni_sources"].append("wikipedia_text")
            if person["living"] and lang == "en":
                if main_activity(person) == "public_office":
                    apply_offices(person, offices(text))
                if not (person.get("current_role") or {}).get("corroborated"):
                    apply_lead(person, lead(text))
                if main_activity(person) != "public_office" and not (person.get("current_role") or {}).get("corroborated"):
                    apply_offices(person, offices(text))
                role = person.get("current_role")
                if role and not role["title"] and not role.get("since") and norm(role["organization"]) not in norm(lead(text)):
                    person["notes"].append("Wikidata lists the employer %s, with no date or title" % role["organization"])
                    person["current_role"] = None


def apply_lead(person, opening):
    role = person.get("current_role")
    org = (role or {}).get("organization")
    if role and not org and " of " in role["title"]:
        org = re.sub(r"^the ", "", role["title"].split(" of ", 1)[1])  # "Governor of Guanajuato", "member of the Lok Sabha"
    if role and org:
        for sentence in re.split(r"(?<=[a-z\)]{2}\.)\s", opening):
            position = re.search(re.escape(org.split(",")[0]), sentence, re.I)
            if not position:
                continue
            before = re.split(r",| and (?=is|was)| who | before ", sentence[:position.start()])[-1]
            # "has served as governor since 2024" is current, although it uses a past form.
            now = re.search(r"\bis\b|\bcurrent|\bhas (been|served)|\bserving\b", before) or re.search(
                r"\bsince\b", sentence[position.end():position.end() + 60]) and not re.search(r"\bformer", before)
            after = sentence[position.end():position.end() + 60]
            if re.search(r"\b(former|formerly|ex|retired|emeritus)\b", before[-90:], re.I):
                now = None  # "is a former director at X"
            if not now and re.search(r"\b(from|between)\b.{0,40}\b(19|20)\d\d\b.{0,12}\b(to|until|and|–)\b", after) or PAST.search(before) and not now:
                person["notes"].append("Wikipedia describes the role at %s as past" % org)
                person["current_role"] = role = None
            elif not role["title"] and classify(before):
                # Wikidata has the employer, Wikipedia adds the job: "is a professor of physics at X".
                found = [m.group(0) for m in JOB.finditer(before)]
                if found:
                    role.update({"title": found[-1], "corroborated": person["wikipedia_url"]})
            elif classify(before) and (classify(before) == classify(role["title"]) or {classify(before), classify(role["title"])} <= LEADING):
                found = [m.group(0) for m in JOB.finditer(before)]
                if found and classify(before) != classify(role["title"]):
                    role["title"] = found[-1]  # "President", where Wikidata only says "Chairperson"
                role["corroborated"] = person["wikipedia_url"]
            break
    if not role or not role.get("corroborated"):
        person["hint"] = next((x for x in re.split(r"(?<=[a-z\)]{2}\.)\s", opening) if re.search(r"\b(is|serves|currently|since)\b", x) and classify(x)), "")
        match = ROLE_IN_LEAD.search(opening)
        if match and not PAST.search(opening[match.start():match.start(1)][-40:]):
            title, name = match.group(1).strip(), re.sub(r"\s+(of|and|for|the|&)$", "", match.group(2)).strip(" .,'")
            if not role or not role.get("organization"):
                person["current_role"] = {"title": title, "organization": name, "since": None, "source_url": person["wikipedia_url"],
                                          "verified": False, "from": "wikipedia"}
            elif not same_org(name, role["organization"]):
                person["notes"].append("Wikipedia says: %s of %s" % (title, name))


def find_websites(people):
    """Employer websites for roles that came from Wikipedia text."""
    roles = [p["current_role"] for p in people if p.get("current_role") and p["current_role"].get("organization") and not p["current_role"].get("website")]
    for group in chunks(sorted({r["organization"] for r in roles}), 50):
        data = fetch_json(WD_API, {"action": "wbgetentities", "sites": "enwiki", "titles": "|".join(group), "props": "claims|sitelinks", "format": "json"})
        for entity in data.get("entities", {}).values():
            title = entity.get("sitelinks", {}).get("enwiki", {}).get("title")
            claims = [c["mainsnak"].get("datavalue", {}).get("value") for c in entity.get("claims", {}).get("P856", []) if c["rank"] != "deprecated"]
            for role in roles:
                if title and claims and norm(role["organization"]) == norm(title):
                    role["website"] = claims[0]


def read(url):
    return fetch_page(url)


def employer_pages(site, limit=5):
    """Home page and the pages that list the people in charge."""
    home = read(site)
    if not home:
        return []
    pages, seen = [home], {home["url"].rstrip("/")}
    domain = re.sub(r"^www\d?\.", "", host_of(home["url"]))
    queue = [home]
    for page in queue[:3]:
        links = [(u.split("#")[0], t) for u, t in page_links(page) if host_of(u).endswith(domain) and LEADERS.search(urllib.parse.urlparse(u).path + " " + t)
                 and not re.search(r"\.(pdf|jpe?g|png)$|career|job|login", u, re.I)]
        links.sort(key=lambda x: not re.search(r"leader|management|board|executive|directors", " ".join(x), re.I))
        for url, _ in links:
            if len(pages) >= limit:
                return pages
            if url.rstrip("/") not in seen:
                seen.add(url.rstrip("/"))
                found = read(url)
                if found:
                    pages.append(found)
                    queue.append(found)
    return pages


def find_role(person, page):
    """The words that follow the person's name on the page."""
    text = page_text(page)
    end = names_match(person["name"], text)
    if not end:
        return None
    after = text[end:end + 220].split("\n")
    nearby = " ".join(x.strip() for x in after[:4])[:160]
    return nearby


def check_employers(people, use_browser=True):
    """Look for each person on their employer's own website. Finding them there verifies the role."""
    jobs = []
    for person in people:
        if not person["living"] or (person.get("current_role") or {}).get("verified"):
            continue
        options = [person["current_role"]] if person.get("current_role") else []
        options += [dict(r, verified=False) for r in person["roles"] if not r["past"] and not any(
            norm(r["organization"]) in norm(note) for note in person["notes"] if r["organization"])]
        # A personal "website" is often the company's own site.
        options += [{"title": "", "organization": None, "since": None, "website": c["value"]} for c in person["contacts"] if c["type"] == "website"]
        seen = set()
        for role in options:
            if role.get("website") and role["website"] not in seen and len(seen) < 3:
                seen.add(role["website"])
                jobs.append((person, role))
    sites = sorted({role["website"] for _, role in jobs})
    pages = dict(zip(sites, parallel(employer_pages, sites, 10)))
    if use_browser:
        for site in sites:
            pages[site] = [fetch_page(p["url"], browser=True) or p if needs_browser(p) else p for p in pages[site] or []]
    for person, role in jobs:
        if (person.get("current_role") or {}).get("verified"):
            continue
        for page in pages.get(role["website"]) or []:
            nearby = find_role(person, page)
            if not nearby:
                continue
            title = next((x.strip(" ,-–") for x in re.split(r"[|•\n]|\. ", nearby) if classify(x)), None)
            if title and not role.get("title") and len(title) > 60:
                continue  # running text, not a job title
            if title and not PAST.search(nearby[:80]) and (not role.get("title") or classify(title) == classify(role["title"])
                                                         or {classify(title), classify(role["title"])} <= LEADING):
                if not role.get("title"):
                    role["title"] = title[:80]
                if not role.get("organization"):
                    name = re.search(r"(?is)<meta[^>]+og:site_name[^>]+content=[\"']([^\"']{2,60})", page["html"])
                    role["organization"] = name.group(1).strip() if name else host_of(page["url"]).replace("www.", "")
                role.update({"verified": True, "source_url": page["url"], "method": "employer website"})
                person["current_role"] = role
                person["contacts"].append({"type": "company_page", "value": page["url"], "basis": "employer_published", "source_url": page["url"],
                                           "verified": True})
            elif title:
                person["notes"].append("%s shows: %s (%s)" % (host_of(page["url"]), title[:80], page["url"]))
            break


def check_own_sites(people, use_browser=True):
    """Read each person's own website for the contacts they publish there."""
    def visit(person):
        sites = [c["value"] for c in person["contacts"] if c["type"] in ("website", "portfolio")][:2]
        for site in sites:
            home = read(site)
            if needs_browser(home):
                visits.append((person, site))
                continue
            use(person, site, home)

    def use(person, site, home):
        if not home or not names_match(person["name"], home["html"][:5000] + " " + page_text(home)[:20000]):
            person["notes"].append("Website not confirmed as theirs or not reachable: " + site)
            return
        domain = host_of(home["url"])
        extra = [u.split("#")[0] for u, t in page_links(home) if host_of(u) == domain and CONTACT.search(urllib.parse.urlparse(u).path + " " + t)]
        root = urllib.parse.urlparse(home["url"]).path.strip("/")
        shared = bool(root) and "~" not in home["url"]  # a profile page on a bigger site, such as a faculty page
        for page in [home] + [p for p in map(read, [] if shared else list(dict.fromkeys(extra))[:3]) if p]:
            collect(person, page, shared)

    visits = []
    parallel(visit, [p for p in people if p["living"]], 10)
    if use_browser:
        for person, site in visits:
            use(person, site, fetch_page(site, browser=True))


def collect(person, page, shared):
    """Keep links the page publishes as links: mailto, tel, wa.me and profiles."""
    plain_value = lambda v: re.sub(r"\D", "", v)[-8:] if re.fullmatch(r"[+\d\s().-]+", v) else v.lower().rstrip("/")
    have = {plain_value(c["value"]) for c in person["contacts"]}
    family = norm(person["name"]).split()[-1:]

    def add(kind, value):
        if plain_value(value) not in have and sum(c["type"] == kind for c in person["contacts"]) < 2:
            have.add(plain_value(value))
            person["contacts"].append({"type": kind, "value": value, "basis": "employer_published" if shared else "self_published",
                                       "source_url": page["url"], "verified": True})
    for url, text in page_links(page):
        scheme, _, rest = url.partition(":")
        rest = urllib.parse.unquote(rest.split("?")[0]).strip()
        mine = bool(family) and family[0] in norm(url + " " + text).replace(" ", "")
        if scheme == "mailto" and "@" in rest:
            # Compare the name with the part before the @: bob@godrej.com is not Nadir Godrej.
            mine = bool(family) and family[0] in norm(rest.split("@")[0]).replace(" ", "")
            own = mine or not shared and norm(person["name"]).replace(" ", "") in norm(host_of(page["url"])).replace(" ", "") and (
                host_of(page["url"]).replace("www.", "") in rest)
            if shared and not mine:
                continue
            if own or re.match(r"(info|contact|hello|press|media|office|booking|speak)", rest, re.I):
                add("press_contact" if re.match(r"press|media|booking", rest, re.I) else "email", rest)
        elif scheme == "tel" and not shared:
            add("phone", rest)
        elif re.match(r"https?://(wa\.me|api\.whatsapp\.com/send)", url) and not shared and not re.search(r"text=|share", url):
            add("whatsapp", url)
        elif mine and link_type(url) not in ("website",) and not re.search(r"share|intent|/company/|/status/", url):
            add(link_type(url), url.split("?")[0])


def check_all(people, uni, use_browser=True):
    check_wikipedia(people, uni)
    find_websites(people)
    log("checking employer websites")
    check_employers(people, use_browser)
    log("checking personal websites")
    check_own_sites(people, use_browser)


def review_lines(people, leads, queries):
    """The short list that still needs judgement, in as few words as possible."""
    lines = []
    for person in people:
        role, notes = person.get("current_role") or {}, person.get("notes") or []
        if not person["living"] or role.get("verified"):
            continue
        if not role and not notes and main_activity(person) == "arts_sport_media":
            continue  # a singer or footballer is already described by that
        job = ", ".join(filter(None, [role.get("title"), role.get("organization")])) or "role unknown"
        hint = "; ".join(notes[:2] + [person.get("hint") or ""]).strip("; ") or (person.get("description") or "" if not role else "")
        mark = "agrees with Wikipedia" if role.get("corroborated") else "Wikipedia only" if role.get("from") == "wikipedia" else "check"
        lines.append("- %s | %s | %s | %s%s" % (person["id"], person["name"], job[:110], mark, (" | " + hint[:220]) if hint else ""))
    doubt = [p for p in people if p.get("alumni_sources") == ["wikipedia_text"] and not re.match(r"[\w ]{3,40}=", p.get("evidence") or "")]
    text = ["# Needs a look", "", "Everyone not listed here was confirmed by a script. Format: id | name | role on file | state | hint", ""] + lines
    if doubt:
        text += ["", "# Did they study there?", "", "Found in one article only. Use `set <id> --remove` if the sentence does not show it.", ""]
        text += ["- %s | %s | %s" % (p["id"], p["name"], p["evidence"][:170]) for p in doubt]
    if leads:
        text += ["", "# Names on the university's own alumni pages", "", "Not in the list yet. Add the real alumni with `add`.", ""]
        text += ["- %s | %s | %s" % (x["name"], re.sub(r"\s+", " ", x["context"])[:110], x["url"]) for x in leads[:40]]
    if queries:
        text += ["", "# Searches to run", "", "No search key is set, so these were not run. Save results as JSON and use `ingest`.", ""]
        text += ["- " + q for q in queries]
    return "\n".join(text) + "\n"
