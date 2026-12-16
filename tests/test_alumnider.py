"""Offline tests. Run: python3 -m unittest discover -s tests"""
import csv
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "alumnider" / "scripts"))
import alumnider as a  # noqa: E402
import alumnider_check as check  # noqa: E402
import alumnider_common as common  # noqa: E402
import alumnider_sources as src  # noqa: E402


def contact(**kw):
    base = {"type": "email", "value": "press@example.org", "basis": "press_office", "source_url": "https://example.org/press"}
    return dict(base, **kw)


def person(**kw):
    base = {"id": "Q1", "name": "Ada Example", "living": True, "fame_score": 5, "occupations": [], "contacts": [],
            "wikipedia_url": "https://en.wikipedia.org/wiki/Ada_(x)", "alumni_confidence": "high", "alumni_sources": ["wikidata"],
            "notes": [], "roles": [], "current_role": None, "description": "", "location": None}
    return dict(base, **kw)


class Seniority(unittest.TestCase):
    def test_titles(self):
        cases = {
            "Co-founder & CEO": "founder", "Chief Executive Officer": "c_suite", "chief technology officer": "c_suite",
            "CFO": "c_suite", "Managing Director": "c_suite", "President": "c_suite", "Chairperson": "board",
            "Member of the Board of Directors": "board", "Senior Vice President, Sales": "vp_head", "SVP Engineering": "vp_head",
            "Head of Product": "vp_head", "Director of Engineering": "director", "Product Manager": "manager",
            "Engineering Lead": "manager", "Professor of Physics": "academia", "Vice-Chancellor": "academia",
            "President of Harvard University": "academia", "Prime Minister of the United Kingdom": "public_office",
            "President of the United States": "public_office", "Vice President of the United States": "public_office",
            "President of Singapore": "public_office", "President of Sales": "c_suite", "member of Rajya Sabha": "public_office", "United States senator": "public_office", "Film director": "arts_sport_media",
        }
        for title, tier in cases.items():
            with self.subTest(title):
                self.assertEqual(a.classify(title), tier)
        self.assertIsNone(a.classify("Software engineer"))

    def test_role_beats_occupation(self):
        p = person(occupations=["actor"], current_role={"title": "CEO"})
        self.assertEqual(a.classify_person(p), ("c_suite", "current role"))
        self.assertEqual(a.classify_person(person(occupations=["actor"])), ("arts_sport_media", "occupation"))
        self.assertEqual(a.classify_person(person()), ("unclassified", "none"))


class ContactPolicy(unittest.TestCase):
    def test_published_contacts_are_kept(self):
        self.assertIsNone(a.check_contact(contact()))
        self.assertIsNone(a.check_contact(contact(type="whatsapp", value="+91 22 5550 1234", basis="self_published")))
        self.assertIsNone(a.check_contact(contact(type="linkedin", value="https://www.linkedin.com/in/x", basis="wikidata")))

    def test_unpublished_contacts_are_dropped(self):
        bad = [contact(source_url=None), contact(basis="inferred"), contact(basis="wikidata"), contact(value="press@"),
               contact(source_url="https://rocketreach.co/x"), contact(source_url="https://app.zoominfo.com/x"),
               contact(type="phone", value="12"), contact(type="home_address", value="1 Road"), contact(value=""),
               contact(type="website", value="javascript:alert(1)")]
        for item in bad:
            with self.subTest(item):
                self.assertIsNotNone(a.check_contact(item))

    def test_lookalike_domain_is_not_blocked(self):
        self.assertIsNone(a.check_contact(contact(source_url="https://notlusha.com/team")))

    def test_deceased_people_have_no_direct_contacts(self):
        self.assertIsNotNone(a.check_contact(contact(), living=False))


class Resolve(unittest.TestCase):
    def uni(self, key, links, exact=True, location=False):
        return {"qid": key, "name": key, "places": [], "country": "", "exact": exact, "higher": True, "location_match": location, "sitelinks": links}

    def test_clear_winner(self):
        self.assertEqual(a.pick([self.uni("Q1", 100), self.uni("Q2", 3)])["qid"], "Q1")

    def test_ambiguous_name_stops(self):
        with self.assertRaisesRegex(a.AlumniderError, "ambiguous"):
            a.pick([self.uni("Q1", 48), self.uni("Q2", 27)])

    def test_wrong_location_stops(self):
        with self.assertRaisesRegex(a.AlumniderError, "located in"):
            a.pick([self.uni("Q1", 48)], "Paris")


class Roles(unittest.TestCase):
    def role(self, **kw):
        return dict({"title": "Founder", "organization": "X", "since": None, "past": False, "hq": None}, **kw)

    def test_past_roles_are_ignored(self):
        self.assertIsNone(a.choose_current_role(person(roles=[self.role(past=True)])))

    def test_dated_role_wins_and_is_unverified(self):
        best = a.choose_current_role(person(description="", roles=[self.role(), self.role(title="Chief executive officer", since="2020")]))
        self.assertEqual(best["title"], "Chief executive officer")
        self.assertFalse(best["verified"])

    def test_side_founder_role_is_not_the_job(self):
        roles = [self.role(organization="A charity")]
        self.assertIsNone(a.choose_current_role(person(description="English actor", occupations=["entrepreneur"], roles=roles)))
        self.assertIsNotNone(a.choose_current_role(person(description="Indian entrepreneur", occupations=["writer"], roles=roles)))

    def test_unknown_dates(self):
        self.assertEqual(a.year("2019-01-01T00:00:00Z"), "2019")
        self.assertIsNone(a.year("http://www.wikidata.org/.well-known/genid/abc"))
        self.assertIsNone(a.year(None))


class Search(unittest.TestCase):
    def test_minors_and_deceased_are_left_out(self):
        this_year = a.dt.date.today().year
        details = {i: person(id=i, birth_year=y, living=l, roles=[], location=None)
                   for i, y, l in (("Q1", 1980, True), ("Q2", this_year - 17, True), ("Q3", 1800, True), ("Q4", 1950, False))}
        uni = {"qid": "Q9", "name": "U", "names": ["U"], "languages": ["en"]}
        args = SimpleNamespace(qid=None, university="U", location=None, limit=1, include_deceased=False, focus=None, quick=True, no_browser=True)
        with mock.patch.object(a, "resolve"), mock.patch.object(a, "pick", return_value=uni), \
                mock.patch.object(a, "profile", side_effect=lambda u: u), mock.patch.object(a, "site_leads", return_value=([], [])), \
                mock.patch.object(a, "engine", return_value=(None, None)), \
                mock.patch.object(a, "list_alumni", return_value=([(i, 1, ["wikidata"], None) for i in details], {})), \
                mock.patch.object(a, "load_details", return_value=details):
            self.assertEqual([p["id"] for p in a.search(args)["people"]], ["Q1"])


class StudiedHere(unittest.TestCase):
    NAMES = ["Universidad del Pacífico", "Harvard University", "University of Tokyo", "Deep Springs College", "University of Malta", "Babson College", "York University", "National University of Samoa", "Universidad de Guanajuato", "東京大学"]

    def test_alumni_sentences(self):
        for text in ("In 2021 he graduated from the [[National University of Samoa]] with a Bachelor of Education.",
                     "| education = [[Babson College]] (BA)", "| alma_mater = Keio University<br>[[Babson College]]",
                     "She attended [[Babson College]] in Boston.", "He was a coach before he graduated from Babson College.",
                     "Estudió Derecho en la [[Universidad de Guanajuato]] y trabajó como abogado.", "1990年、[[東京大学]]法学部卒業。", "He studied at Harvard University and York University.",
                     "She graduated from York University at the age of 17 where her father was a scientist.", "He is a Babson College graduate.",
                     "He holds a BA from McGill University and an MBA from [[Harvard University]]."):
            self.assertTrue(src.studied_here(text, self.NAMES), text)

    def test_staff_guests_and_other_schools_are_rejected(self):
        for text in ("She moved to the National University of Samoa in 2015 to join the Centre for Samoan Studies.",
                     "He is a professor at Babson College, having earned a PhD at Harvard.", "He graduated from New York University.",
                     "He received an honorary degree from York University.", "| workplaces = Babson College",
                     "Xi and Peng have a daughter, who graduated from Harvard University in 2015.",
                     "Many institutions gave her honorary degrees, including her alma mater, the University of Exeter, and Harvard University, where she spoke.",
                     "Following several rejections from the University of Tokyo, Kishida studied law at Waseda University and graduated in 1982.",
                     "In 2008 he completed his maestría y se graduó en la Universidad del Pacífico Sur.",
                     "The couple donated $3 million to Deep Springs College, where her husband attended and graduated.",
                     "Родители Брина окончили Harvard University в 1970 году.",
                     "He became chairman of the Academy of Diplomatic Studies and lectures at the University of Malta.",
                     "She is a member of the National University of Samoa Council and the Institute of Judicial Studies Board.",
                     "{{Cita libro|título=Un estudio|editorial=Universidad de Guanajuato}}"):
            self.assertIsNone(src.studied_here(text, self.NAMES), text)

    def test_short_names_are_not_searched(self):
        self.assertFalse(src.usable_name("MIT"))
        self.assertFalse(src.usable_name("Cambridge"))
        self.assertTrue(src.usable_name("IIT Bombay"))
        self.assertTrue(src.usable_name("東京大学"))


class SearchResults(unittest.TestCase):
    UNI = {"name": "Ashesi University", "names": ["Ashesi University"]}

    def one(self, title, snippet="Education: Ashesi University", url="https://gh.linkedin.com/in/ama-x?trk=1"):
        return src.people_from_results([{"title": title, "url": url, "snippet": snippet}], self.UNI)

    def test_senior_profile_is_read(self):
        person = self.one("Ama Mensah - Founder & CEO - Kente Labs | LinkedIn")[0]
        self.assertEqual((person["name"], person["roles"][0]["title"], person["roles"][0]["organization"]), ("Ama Mensah", "Founder & CEO", "Kente Labs"))
        self.assertEqual(person["contacts"][0]["value"], "https://www.linkedin.com/in/ama-x")
        self.assertIsNone(a.check_contact(person["contacts"][0]))

    def test_others_are_skipped(self):
        self.assertEqual(self.one("Ama Mensah - Student - Ashesi University | LinkedIn"), [])
        self.assertEqual(self.one("Ama Mensah - CEO - Kente Labs | LinkedIn", snippet="Lives in Accra"), [])
        self.assertEqual(self.one("Ama Mensah - CEO - Kente Labs", url="https://example.org/ama"), [])


def page(body, url="https://acme.example/team"):
    return {"url": url, "html": "<html><body>%s</body></html>" % body}


class Orcid(unittest.TestCase):
    def test_degree_job_and_work_email_only(self):
        org = {"name": "Ashesi University", "disambiguated-organization": None}
        job = {"organization": {"name": "Acme", "address": {"city": "Accra", "country": "GH"}}, "role-title": "Director", "start-date": None, "end-date": None}
        record = {"person": {"name": {"given-names": {"value": "Ama"}, "family-name": {"value": "Mensah"}},
                             "emails": {"email": [{"email": "ama@gmail.example"}, {"email": "ama@acme.example"}]}},
                  "activities-summary": {"educations": {"affiliation-group": [{"summaries": [{"education-summary": {
                      "organization": org, "role-title": "BSc", "end-date": {"year": {"value": "2012"}}}}]}]},
                      "employments": {"affiliation-group": [{"summaries": [{"employment-summary": job}]}]}}}
        reply = lambda url, *a, **k: record if url.endswith("/record") else {"expanded-result": [{"orcid-id": "0000"}]}
        with mock.patch.object(src, "fetch_json", side_effect=reply):
            found = src.orcid_people({"ror": None, "names": ["Ashesi University"]}, 5)
            other = src.orcid_people({"ror": None, "names": ["Another University"]}, 5)
        self.assertEqual([c["value"] for c in found[0]["contacts"]], ["https://orcid.org/0000", "ama@acme.example"])
        self.assertEqual(other, [])


class Pages(unittest.TestCase):
    def test_closed_sites_are_never_opened(self):
        with mock.patch.object(common.urllib.request, "urlopen", side_effect=AssertionError("opened")):
            for url in ("https://www.linkedin.com/in/x", "https://x.com/y", "https://rocketreach.co/z", "file:///etc/passwd"):
                self.assertFalse(common.allowed(url), url)

    def test_robots_txt_is_obeyed(self):
        rules = common.urllib.robotparser.RobotFileParser()
        rules.parse(["User-agent: *", "Disallow: /private"])
        with mock.patch.dict(common._robots, {"https://acme.example": rules}):
            self.assertFalse(common.allowed("https://acme.example/private/a"))
            self.assertTrue(common.allowed("https://acme.example/team"))

    def test_broken_html_is_read_quickly(self):
        bad = page("<a href='x" + "<a " * 200000 + "<script>" * 1000)
        start = common.time.time()
        common.page_text(bad), common.page_links(bad)
        self.assertLess(common.time.time() - start, 10)

    def test_names_on_an_alumni_page(self):
        found = src.names_on_page(page("<nav><a>Prof Contact</a></nav><h3>Ana Cruz MBA’08</h3><p>Co-founder, AllizHealth</p>"
                                       "<h3>Student Life</h3><p>Director of fun</p><h3>José Núñez</h3><p>Likes tea</p>"))
        self.assertEqual([x["name"] for x in found], ["Ana Cruz"])

    def test_javascript_shell(self):
        self.assertTrue(common.needs_browser(page("<div id=app></div><script src=a.js></script>")))
        self.assertFalse(common.needs_browser(page("word " * 200 + "<script></script>")))


class Checks(unittest.TestCase):
    def role(self, **kw):
        return dict({"title": "Chief executive officer", "organization": "Wipro", "past": False, "source_url": "https://www.wikidata.org/wiki/Q1"}, **kw)

    def test_wikipedia_agrees(self):
        p = person(current_role=self.role())
        check.apply_lead(p, "Ada Example is an engineer. She is the chief executive officer of Wipro, a company.")
        self.assertEqual(a.status_text(p), "two sources agree")

    def test_wikipedia_says_the_role_is_over(self):
        p = person(current_role=self.role())
        check.apply_lead(p, "Ada Example is an investor. She was the chief executive officer of Wipro until 2020.")
        self.assertIsNone(p["current_role"])
        self.assertIn("past", p["notes"][0])

    def test_public_office_and_professors(self):
        for title, org, text, status in (
                ("Governor of Guanajuato", None, "Ada Example is a politician who has served as Governor of Guanajuato since 2024.", "two sources agree"),
                ("Governor of Guanajuato", None, "Ada Example is a politician who served as Governor of Guanajuato from 2012 to 2018.", "no current role found"),
                ("", "Reed College", "Ada Example is a professor of physics at Reed College.", "two sources agree"),
                ("director", "McKinsey", "Ada Example is an Indian former senior partner and director at McKinsey.", "no current role found"),
                ("", "Reed College", "Ada Example is a physicist. She was a professor at Reed College.", "no current role found")):
            p = person(current_role=self.role(title=title, organization=org))
            check.apply_lead(p, text)
            self.assertEqual(a.status_text(p), status, text)

    def test_info_box_offices(self):
        box = "{{Infobox officeholder\n| name = Ada\n| office = [[Governor of Guanajuato|Governor]] of Guanajuato\n| term_start = 2024\n| term_end = %s\n}}"
        self.assertEqual(check.offices(box % ""), [("Governor of Guanajuato", False)])
        self.assertEqual(check.offices(box % "5 May 2025"), [("Governor of Guanajuato", True)])
        for end, title, expected, status in (("", "Governor of Guanajuato", "Governor of Guanajuato", "two sources agree"),
                                             ("", "Member of the Chamber of Deputies", "Governor of Guanajuato", "unverified"),
                                             ("2025", "Governor of Guanajuato", None, "no current role found")):
            p = person(current_role=self.role(title=title, organization=None))
            check.apply_offices(p, check.offices(box % end))
            self.assertEqual(((p["current_role"] or {}).get("title"), a.status_text(p)), (expected, status))

    def test_different_word_for_the_same_job(self):
        p = person(current_role=self.role(title="Chairperson", organization="Central Reserve Bank of Peru"))
        check.apply_lead(p, "Ada Example is a banker who has been the President of the Central Reserve Bank of Peru since 2006.")
        self.assertEqual((p["current_role"]["title"], a.status_text(p)), ("President", "two sources agree"))

    def test_role_is_taken_from_wikipedia_but_not_verified(self):
        p = person()
        check.apply_lead(p, "Ada Example is an engineer who is co-founder and CEO of Parallel Web Systems. She lives in Goa.")
        self.assertEqual((p["current_role"]["title"], p["current_role"]["organization"]), ("co-founder and CEO", "Parallel Web Systems"))
        self.assertEqual(a.status_text(p), "unverified")

    def test_employer_website(self):
        def run(html, **kw):
            p = person(current_role=self.role(website="https://acme.example", **kw))
            with mock.patch.object(check, "employer_pages", return_value=[page(html)]):
                check.check_employers([p], use_browser=False)
            return p
        self.assertTrue(run("<h3>Ada M. Example</h3><p>Chief Executive Officer</p>")["current_role"]["verified"])
        self.assertFalse(run("<h3>Ada Example</h3><p>Product Manager</p>")["current_role"].get("verified"))
        self.assertFalse(run("<h3>Ada Example</h3><p>Former Chief Executive Officer</p>")["current_role"].get("verified"))
        self.assertFalse(run("<h3>Bo Other</h3><p>Chief Executive Officer</p>")["current_role"].get("verified"))

    def test_contacts_from_own_site(self):
        p = person(name="Ada Example")
        html = ("<a href='mailto:hello@adaexample.example'>mail</a><a href='https://wa.me/911234567890'>chat</a><a href='mailto:bob@other.example'>Bob</a>"
                "<a href='https://www.linkedin.com/in/ada-example'>in</a><a href='https://www.linkedin.com/company/acme'>co</a>")
        check.collect(p, page(html, "https://adaexample.example/contact"), shared=False)
        self.assertEqual({c["type"]: c["value"] for c in p["contacts"]}, {
            "email": "hello@adaexample.example", "whatsapp": "https://wa.me/911234567890", "linkedin": "https://www.linkedin.com/in/ada-example"})
        self.assertTrue(all(a.check_contact(c) is None for c in p["contacts"]))


    def test_colleague_at_a_family_firm(self):
        p = person(name="Nadir Godrej")
        html = "<a href='mailto:bob@godrej.example'>Bob</a><a href='mailto:press@godrej.example'>Press</a>"
        check.collect(p, page(html, "https://www.godrej.example/nadir"), shared=False)
        self.assertEqual([(c["type"], c["value"]) for c in p["contacts"]], [("press_contact", "press@godrej.example")])


class Editing(unittest.TestCase):
    def test_merge_same_person(self):
        people = [person(contacts=[contact(type="orcid", value="https://orcid.org/1")])]
        new = src.blank_person("orcid:1", "A. Example", "https://orcid.org/1", contacts=[contact(type="orcid", value="https://orcid.org/1")])
        self.assertEqual(a.add_people(people, [new, src.blank_person("x", "Zed Other", "https://z.example")], "orcid"), 1)
        self.assertEqual(people[0]["alumni_sources"], ["wikidata", "orcid"])

    def test_set_add_and_refuse(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch("builtins.print"):
            path = Path(tmp) / "alumni.json"
            path.write_text(json.dumps({"university": {"name": "U"}, "people": [person()]}))
            read = lambda: {p["name"]: p for p in json.loads(path.read_text())["people"]}
            self.assertEqual(a.main(["set", str(path), "Q1", "--title", "CEO", "--org", "Acme", "--source", "https://acme.example/team"]), 0)
            self.assertTrue(read()["Ada Example"]["current_role"]["verified"])
            self.assertEqual(a.main(["set", str(path), "Q1", "--title", "CEO"]), 2)  # no source
            self.assertEqual(a.main(["set", str(path), "Q1", "--contact", "phone=+911234567890", "--source", "https://truecaller.com/x"]), 2)
            self.assertEqual(read()["Ada Example"]["contacts"], [])
            self.assertEqual(a.main(["add", str(path), "Bo New", "--source", "https://uni.example/awards", "--title", "Founder", "--org", "B"]), 0)
            self.assertEqual(read()["Bo New"]["current_role"]["title"], "Founder")
            self.assertEqual(a.main(["set", str(path), "Q1", "--remove"]), 0)
            self.assertEqual(list(read()), ["Bo New"])
            self.assertEqual(a.main(["render", str(path), "--out", tmp]), 0)


class Output(unittest.TestCase):
    def render(self, people, *extra):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        out = Path(tmp.name)
        (out / "alumni.json").write_text(json.dumps({"university": {"name": "Test <U>"}, "generated": "2026-01-01", "people": people}))
        with mock.patch("builtins.print"):
            code = a.main(["render", str(out / "alumni.json"), "--out", str(out)] + list(extra))
        self.assertEqual(code, 0)
        return out

    def rows(self, out):
        with open(out / "alumni.csv", encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))

    def test_policy_is_enforced_and_text_is_escaped(self):
        out = self.render([person(name="<script>x</script>", current_role={"title": "=CEO()", "organization": "A|B"},
                                  contacts=[contact(), contact(value="guess@example.org", basis="inferred")])])
        page, table = (out / "alumni.html").read_text(), (out / "alumni.md").read_text()
        self.assertNotIn("<script>x", page)
        for text in (page, table, (out / "alumni.csv").read_text()):
            self.assertNotIn("guess@example.org", text)
        self.assertIn("press@example.org", page)
        self.assertIn("Ada_%28x%29", table)
        self.assertIn("A\\|B", table)
        self.assertTrue(self.rows(out)[0]["current_role"].startswith("'="))

    def test_filters_and_opt_out(self):
        people = [person(), person(id="Q2", name="Bo", current_role={"title": "CEO", "verified": True}, location={"country": "India"})]
        self.assertEqual([r["name"] for r in self.rows(self.render(people, "--tier", "c_suite"))], ["Bo"])
        self.assertEqual([r["name"] for r in self.rows(self.render(people, "--country", "india"))], ["Bo"])
        with tempfile.TemporaryDirectory() as tmp:
            listed = Path(tmp) / "s.txt"
            listed.write_text("# opted out\nQ2\n")
            self.assertEqual([r["name"] for r in self.rows(self.render(people, "--suppress", str(listed)))], ["Ada Example"])


class Repository(unittest.TestCase):
    def test_versions_match(self):
        for path in (".claude-plugin/plugin.json", ".codex-plugin/plugin.json", ".cursor-plugin/plugin.json", "gemini-extension.json"):
            self.assertEqual(json.loads((ROOT / path).read_text())["version"], a.__version__, path)
        self.assertIn('version = "%s"' % a.__version__, (ROOT / "pyproject.toml").read_text())

    def test_relative_links_exist(self):
        for doc in [p for p in ROOT.rglob("*.md") if not {".git", "evals"} & set(p.parts)]:
            text = re.sub(r"```.*?```", "", doc.read_text(encoding="utf-8"), flags=re.S)
            for link in re.findall(r"\]\(([^)\s]+)\)|(?:src|href|srcset)=\"([^\"]+)\"", text):
                target = (link[0] or link[1]).split("#")[0]
                if target and not re.match(r"[a-z]+:", target) and not target.startswith("../../"):
                    self.assertTrue((doc.parent / target).exists(), "%s -> %s" % (doc.relative_to(ROOT), target))


if __name__ == "__main__":
    unittest.main()
