# When the list is short

The script has already read Wikidata, Wikipedia, ORCID, GitHub and the university's main website. These places are left for you, in this order:

1. **The university's own pages.** Alumni associations often have a separate site that the script does not see. Search `<university> alumni association`, `distinguished alumni award` and `alumni hall of fame`. These are the strongest proof of attendance.
2. **Wikipedia lists.** Search `List of <university> people` or `List of alumni of <university>`. Also check the Wikipedia in the local language.
3. **Faculties, colleges and old names.** Alumni may be recorded under a business school, a constituent college or a former name. Run `resolve "<name>"` for each, then `search --qid`.
4. **Field lists.** Forbes lists, national honours, parliament biographies, company leadership pages, sports federations.
5. **News.** `"studied at <university>"` with `founder`, `chief executive` or `appointed`.

Confirm attendance with one strong source (the university, the employer's biography, the person's own site) or two independent weaker ones.

Record the page as the source:

```bash
python3 <skill-folder>/scripts/alumnider.py add alumnider-out/alumni.json "Full Name" --source https://example.edu/alumni/awards --about "Why they are notable"
```

Leave out anyone under 18, and anyone who is not notable in public life. A classmate with a normal private job does not belong in this list.
