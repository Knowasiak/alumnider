# What Alumnider searches

Every source is public and used through its official interface or an ordinary page visit. None needs a login.

| Source | What it adds | Key |
|---|---|---|
| ROR | finds the institution: more than 100,000 in every country | none |
| Wikidata | alumni, roles, employers, profile links | none |
| Wikipedia categories | alumni categories in English, the country's languages and, for short lists, up to 8 more | none |
| Wikipedia articles | people whose article says they studied there, in up to 3 languages | none |
| ORCID | researchers and professionals who list the degree themselves, with current job and work email | none |
| GitHub | developers with 100+ followers who name the school in their bio | none; `GITHUB_TOKEN` raises the limit |
| The university's website | names on alumni, award and success-story pages | none |
| Employer websites | confirms the person holds the role | none |
| Personal websites | published email, phone, WhatsApp link and profiles | none |
| Web search | public LinkedIn profiles and news | `SEARXNG_URL`, `BRAVE_API_KEY` or `SERPER_API_KEY`. Without one, your agent runs the searches |

ORCID and GitHub are used only while the list is shorter than `--limit`, so well-known people always come first.

## How it stays polite and cheap

- It obeys `robots.txt`, names itself honestly, and opens one page at a time on each site. Each Wikimedia site gets one request at a time, and the script waits as long as it is told to.
- It never opens LinkedIn, Facebook, Instagram, X or other sites that need a login. It only records links to them.
- Answers are cached for 7 days in `~/.cache/alumnider` (change it with `ALUMNIDER_CACHE`). A second run takes seconds. The cache holds public personal data, so delete the folder when you are done.

## How a role gets its status

| Status | Meaning |
|---|---|
| verified | the employer's website, or a page your agent opened, shows the person in that role |
| two sources agree | Wikidata and the opening of the Wikipedia article say the same |
| unverified | one source only |
| no current role found | nothing current, or the role on file has ended |

## What it cannot do

It cannot list every graduate. No public source has that. Coverage depends on how many alumni have a public profile somewhere, so a small college may give 5 to 15 people. Universities in countries with few pages online give the fewest.
