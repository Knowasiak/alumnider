<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <img src="assets/logo-light.svg" alt="Alumnider" width="440">
  </picture>
</p>

<p align="center"><strong>Type any university in the world. Get its notable alumni, what they do now, and how to reach them.</strong><br>
An open-source skill for Claude Code, Codex, Cursor, Gemini CLI and any agent that reads <code>SKILL.md</code>.</p>

<p align="center">
  <a href="https://github.com/Knowasiak/alumnider/actions/workflows/ci.yml"><img src="https://github.com/Knowasiak/alumnider/actions/workflows/ci.yml/badge.svg" alt="CI status"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-0B5D46" alt="MIT license"></a>
  <a href="https://agentskills.io"><img src="https://img.shields.io/badge/Agent%20Skills-compatible-0B5D46" alt="Agent Skills compatible"></a>
  <img src="https://img.shields.io/badge/python-3.9%2B-0B5D46" alt="Python 3.9 or later">
  <img src="https://img.shields.io/badge/API%20keys-none-F5B335" alt="No API keys">
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#use-it">Use it</a> ·
  <a href="#what-you-get">What you get</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#contacts-and-privacy">Privacy</a> ·
  <a href="#faq">FAQ</a>
</p>

```text
> Find founders and CEOs who studied at IIT Bombay, and the best way to reach each one.
```

![Searchable alumni report for IIT Bombay, with name, level, role, location and contact columns](assets/report.png)

<p align="center"><sub>Real output, checked on 16 December 2026. <a href="examples/iit-bombay/alumni.md">See the full example</a>.</sub></p>

## Why Alumnider

Ask a chatbot for a university's famous alumni and you get names from memory, some in jobs they left years ago. Alumnider splits the work so that it is reliable and cheap:

1. **Scripts search and check.** They read nine kinds of public source, merge duplicates, then open employer and personal websites to confirm roles. This uses no AI tokens.
2. **Your agent settles the doubts.** It reads one short file, about 1,000 to 2,000 tokens for 25 people, instead of dozens of web pages.

The checks matter. Wikidata still lists Abidali Neemuchwala as chief executive of Wipro, a job he left in 2020. The script notices that Wikipedia calls the role past, and flags it.

## Sources

| Source | Finds |
|---|---|
| ROR | the right institution, out of more than 100,000 worldwide |
| Wikidata | alumni, roles, employers and profile links |
| Wikipedia | alumni categories and articles, in English and the country's own languages |
| ORCID | professionals who list the degree themselves, with their current job |
| GitHub | well-followed developers who name the university |
| The university's website | names on alumni, award and success-story pages |
| Employer websites | proof that the person holds the role |
| Personal websites | the email, phone, WhatsApp and profiles they publish |
| Web search | public LinkedIn profiles and news, through your agent or a search key |

Pages that need JavaScript are read with [Playwright](https://playwright.dev) if you have it. Details: [sources.md](skills/alumnider/references/sources.md).

## Tested on 26 universities

From Harvard to the National University of Samoa, in 23 countries, asking for 25 living alumni each, without an AI agent (16 December 2026):

| Measure | Result |
|---|---|
| Universities that gave a list | 26 of 26 |
| Lists that reached 25 people | 22. The other four gave 9, 10, 16 and 23 |
| Attendance backed by two or more sources | 67% of 608 people |
| Current roles the scripts confirmed alone | 75 of 250. The rest wait in `review.md` for your agent |
| Size of `review.md` | 600 to 2,500 tokens, typically 1,300 |
| Time | usually 1 to 5 minutes, then seconds from the cache |

We also read every entry that rested on a single article, 77 in all. About 1 in 10 was wrong, for example a parent's degree read as the person's own. We fixed the patterns behind those errors, but others will remain, and that is why `review.md` quotes those sentences for a check. Three colleges that Wikidata does not list gave 10, 1 and 0 people.

## Install

With [Node.js](https://nodejs.org), one command covers Claude Code, Codex, Cursor, Gemini CLI, GitHub Copilot, OpenCode, Windsurf and [many more](https://github.com/vercel-labs/skills/blob/main/docs/agents.md):

```bash
npx skills add Knowasiak/alumnider
```

<details>
<summary><strong>Claude Code plugin</strong></summary>

```text
/plugin marketplace add Knowasiak/alumnider
/plugin install alumnider@alumnider
```
</details>

<details>
<summary><strong>Claude app (web and desktop)</strong></summary>

Download `alumnider.skill` from the [latest release](https://github.com/Knowasiak/alumnider/releases/latest) and upload it where you manage your skills. The script needs network access to Wikidata and Wikipedia. If your plan or admin blocks that, Claude can still follow the skill with web search.
</details>

<details>
<summary><strong>Gemini CLI extension</strong></summary>

```bash
gemini extensions install https://github.com/Knowasiak/alumnider
```
</details>

<details>
<summary><strong>Command line only, no agent</strong></summary>

```bash
uvx --from git+https://github.com/Knowasiak/alumnider alumnider search "IIT Bombay" --limit 25
```
</details>

Every other agent, with folder paths: **[docs/install.md](docs/install.md)**.
LangChain, CrewAI, OpenAI Agents SDK, Claude Agent SDK or your own code: **[docs/frameworks.md](docs/frameworks.md)**.

## Use it

Ask in plain words:

| You want | Say |
|---|---|
| Famous graduates | `Who are the most famous living alumni of the University of Lagos?` |
| Executives only | `List 30 founders and C-suite alumni of Stanford with their LinkedIn.` |
| A shared name | `Notable alumni of Trinity College, Dublin.` |
| One country | `Cambridge alumni who work in India, grouped by seniority.` |
| Speakers | `Find 10 NYU alumni in film we could invite, with their agent or press contact.` |

Or run the script yourself:

```bash
python3 skills/alumnider/scripts/alumnider.py search "Stanford University" --focus business --limit 50
```

| Command | What it does |
|---|---|
| `resolve "<name>"` | Shows which universities match a name |
| `search "<name>" [--location] [--focus business] [--limit] [--tier] [--country]` | Builds the list |
| `set alumni.json <id> --title --org --source` | Records a role or contact you confirmed |
| `add alumni.json "<name>" --source` | Adds a person you found |
| `ingest alumni.json results.json` | Reads saved web search results |
| `render alumni.json` | Applies the contact rule and rebuilds the files |

<details>
<summary><strong>Optional extras</strong></summary>

- **Playwright**, for pages that need JavaScript: `pip install playwright && playwright install chromium`. An installed Google Chrome works too.
- **A search key**, so the script finds public LinkedIn profiles without your agent: set `BRAVE_API_KEY`, `SERPER_API_KEY`, or `SEARXNG_URL` for your own free [SearXNG](https://docs.searxng.org) server.
- **`GITHUB_TOKEN`**, for a higher GitHub limit.
</details>

## What you get

`alumni.html` (searchable page), `alumni.csv` (opens in Excel and Google Sheets), `alumni.md`, `alumni.json`, and `review.md`, the short list of open questions.

| Field | Details |
|---|---|
| **Level** | Founder, C-suite, Board, VP, Director, Manager. Also public office, academia, and arts, sport and media |
| **Current role** | Title and organisation, marked verified, two sources agree, or unverified, with the link |
| **Location** | City and country of work |
| **Profiles** | LinkedIn, website, portfolio, X, GitHub, Instagram, YouTube, Google Scholar, ORCID |
| **Direct contact** | Email, phone, WhatsApp or press office, when the person or their office publishes it |
| **Education** | School, degree, field and year, when recorded |
| **Confidence** | High when two sources agree that the person attended |

## How it works

```mermaid
flowchart LR
  A[University name<br>and location] --> B[Match the right<br>university]
  B --> C[Search all sources<br>and merge people]
  C --> D[Check roles on<br>employer websites]
  D --> E[Collect contacts from<br>personal websites]
  E --> F[Agent settles the<br>short review list]
  F --> G[Contact rule drops<br>guesses and leaks]
  G --> H[HTML, CSV,<br>Markdown, JSON]
```

- **Fame** is the number of Wikimedia sites, mostly Wikipedia languages, with a page about the person.
- **Shared names stop the run.** "Trinity College" exists in Cambridge, Oxford, Dublin and Hartford, so Alumnider asks instead of guessing.
- **The scripts have nothing to install.** They use the Python standard library.
- **A second run takes seconds.** Answers are cached for 7 days.

<details>
<summary><strong>Files in this repository</strong></summary>

```text
skills/alumnider/
  SKILL.md                     the workflow your agent follows
  scripts/                     search, checks and output
  references/                  sources, contacts, finding more alumni, data format
  evals/                       test prompts for the skill
docs/                          install and framework guides
examples/iit-bombay/           real output
tests/                         offline tests
assets/                        logo and images
.claude-plugin/ .codex-plugin/ .cursor-plugin/ gemini-extension.json
```
</details>

## Contacts and privacy

Alumnider records a contact detail **only if the person or their office published it so that people can get in touch**, and it keeps the link. The script drops guessed emails, and anything from known data brokers, people-search sites or leaks. It has no field for home addresses.

So expect gaps. Most famous people do not publish a phone or WhatsApp number, and you will get a press office, agent, contact form or LinkedIn instead.

Laws on storing personal data and on unsolicited messages differ by country. Read [RESPONSIBLE_USE.md](RESPONSIBLE_USE.md) before you contact people. It also explains how to ask to be left out.

## FAQ

<details>
<summary><strong>Does it work for any university?</strong></summary>

It can look up any institution in ROR or Wikidata, in any country, and you can type the name in its own language. How many people it finds depends on how many have a public profile. Tiny colleges may give 5 to 15. No public source lists every graduate, so no tool can promise all of them.
</details>

<details>
<summary><strong>Is it free?</strong></summary>

Yes. Wikidata and Wikipedia are free and need no key. Your agent's own usage costs whatever it normally does. The scripts do most of the checking, so the agent reads about 1,000 to 2,000 tokens for 25 people, plus any searches it runs.
</details>

<details>
<summary><strong>Why are roles marked unverified?</strong></summary>

Only one source mentions the role, and the employer's website did not confirm it. Ask your agent to verify them, or open the links yourself.
</details>

<details>
<summary><strong>Does it scrape LinkedIn?</strong></summary>

No. Collecting people from inside LinkedIn breaks its rules and can get your account closed. Alumnider records public profile links that appear in Wikidata, on personal websites or in search results, and never opens them.
</details>

<details>
<summary><strong>A person is missing or wrong. What can I do?</strong></summary>

Fix the entry on [Wikidata](https://www.wikidata.org). The next search picks it up, and so does every other tool that uses Wikidata.
</details>

## Roadmap

- [x] Wikipedia in other languages, ORCID, GitHub, university and employer websites
- [ ] MCP server
- [ ] Compare two universities side by side

Vote or suggest something in [issues](https://github.com/Knowasiak/alumnider/issues).

## Contributing

Wrong job level? Missing agent? Both make good first pull requests. See [CONTRIBUTING.md](CONTRIBUTING.md).

If Alumnider saved you an afternoon, a star helps other people find it.

## Credits

Created by [Aditya Gaurav](https://github.com/Knowasiak), built with [Claude Code](https://claude.com/claude-code).

Thanks to:

- [Wikidata](https://www.wikidata.org) (CC0) and [Wikipedia](https://www.wikipedia.org) editors, whose work makes the list possible
- [ROR](https://ror.org) (CC0) and [ORCID](https://orcid.org) for open data on institutions and careers
- [Agent Skills](https://agentskills.io), the open format this skill uses
- [vercel-labs/skills](https://github.com/vercel-labs/skills), the installer
- [Superpowers](https://github.com/obra/superpowers), [Sherlock](https://github.com/sherlock-project/sherlock) and [Maigret](https://github.com/soxoj/maigret), whose repositories shaped this one

Alumnider is independent. It is not affiliated with any university, person or company named here.

## License

[MIT](LICENSE). The licence covers the code and logo, not the data you collect with it.
