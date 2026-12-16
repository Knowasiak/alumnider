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


def contact(**kw):
    base = {"type": "email", "value": "press@example.org", "basis": "press_office", "source_url": "https://example.org/press"}
    return dict(base, **kw)


def person(**kw):
    base = {"id": "Q1", "name": "Ada Example", "living": True, "fame_score": 5, "occupations": [], "contacts": [],
            "wikipedia_url": "https://en.wikipedia.org/wiki/Ada_(x)", "alumni_confidence": "high"}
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
        return {"qid": key, "name": key, "places": [], "country": "", "exact": exact, "location_match": location, "sitelinks": links}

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
        uni = {"qid": "Q9", "name": "U"}
        args = SimpleNamespace(qid=None, university="U", location=None, limit=9, include_deceased=False, focus=None)
        with mock.patch.object(a, "resolve"), mock.patch.object(a, "pick", return_value=uni), \
                mock.patch.object(a, "list_alumni", return_value=[(i, 1, ["wikidata"]) for i in details]), \
                mock.patch.object(a, "load_details", return_value=details):
            self.assertEqual([p["id"] for p in a.search(args)["people"]], ["Q1"])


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
