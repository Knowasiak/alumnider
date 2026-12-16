# When the list is short

The script reads Wikidata and the English Wikipedia category for the university. Both cover big, English-speaking universities best. To add people by hand, try these in order:

1. **The university's own pages.** Search `<university> notable alumni`, `distinguished alumni award` and `alumni hall of fame`. These are the strongest proof of attendance.
2. **Wikipedia lists.** Search `List of <university> people` or `List of alumni of <university>`. Also check the Wikipedia in the local language.
3. **Faculties, colleges and old names.** Alumni may be recorded under a business school, a constituent college or a former name. Run `resolve "<name>"` for each, then `search --qid`.
4. **Field lists.** Forbes lists, national honours, parliament biographies, company leadership pages, sports federations.
5. **News.** `"studied at <university>"` with `founder`, `chief executive` or `appointed`.

Confirm attendance with one strong source (the university, the employer's biography, the person's own site) or two independent weaker ones. Record the pages in `alumni_sources`.

Add each person to `people` in `alumni.json`. Only these fields are required:

```json
{"id": "manual-1", "name": "Full Name", "living": true, "description": "One line on why they are notable",
 "alumni_sources": ["https://example.edu/alumni/awards"], "alumni_confidence": "high", "contacts": []}
```

Leave out anyone under 18, and anyone who is not notable in public life. A classmate with a normal private job does not belong in this list.
