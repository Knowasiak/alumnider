# Changelog

## 2.0.1 (2026-12-16)

- A colleague's email at a company named after the person is no longer recorded as theirs

## 2.0.0 (2026-12-16)

Works for universities of any size, and does most of the checking without AI tokens.

- New sources: ROR, Wikipedia in the country's languages, ORCID, GitHub, the university's website and web search
- University names can be typed in their own language
- Roles are checked on employer websites and against Wikipedia. Past roles are flagged
- Contacts are collected from personal websites
- Playwright reads pages that need JavaScript
- `review.md` gives the agent one short list. New commands: `set`, `add` and `ingest`
- Web answers are cached for 7 days. `robots.txt` and rate limits are respected
- Honorary degrees and staff are no longer mistaken for alumni

## 1.0.0 (2026-12-16)

First release.

- Agent skill that finds, ranks and verifies a university's notable alumni
- Python script with no dependencies: `resolve`, `search` and `render`
- Cross-check between Wikidata and Wikipedia alumni categories
- Eleven seniority levels and fields, from founder and C-suite to manager
- Contact rule that drops guessed, brokered and leaked details
- JSON, CSV, Markdown and searchable HTML output
