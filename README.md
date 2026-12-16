<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <img src="assets/logo-light.svg" alt="Alumnider" width="440">
  </picture>
</p>

<p align="center"><strong>Type a university. Get its notable alumni, what they do now, and how to reach them.</strong><br>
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

Ask a chatbot for a university's famous alumni and you get names from memory, some in jobs they left years ago. Alumnider does it in two passes:

1. **A script finds the people.** It reads Wikidata and Wikipedia, so the list is repeatable and does not depend on what a model remembers.
2. **Your agent checks each one.** It opens current pages, corrects the job, and records the link that proves it.

The second pass matters. When this example was built, open data still listed Abidali Neemuchwala as chief executive of Wipro, a job he left in 2020.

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

Or run the script yourself. It gives you the first pass, with every role marked unverified:

```bash
python3 skills/alumnider/scripts/alumnider.py search "Stanford University" --focus business --limit 50
```

| Command | What it does |
|---|---|
| `resolve "<name>"` | Shows which universities match a name |
| `search "<name>" [--location] [--focus business] [--limit] [--tier] [--country]` | Builds the list |
| `render alumni.json` | Checks an edited list and rebuilds the files |

## What you get

Four files: `alumni.html` (searchable page), `alumni.csv` (opens in Excel and Google Sheets), `alumni.md` and `alumni.json`.

| Field | Details |
|---|---|
| **Level** | Founder, C-suite, Board, VP, Director, Manager. Also public office, academia, and arts, sport and media |
| **Current role** | Title and organisation, marked verified with a link, or unverified |
| **Location** | City and country of work |
| **Profiles** | LinkedIn, website, portfolio, X, GitHub, Instagram, YouTube, Google Scholar, ORCID |
| **Direct contact** | Email, phone, WhatsApp or press office, when the person or their office publishes it |
| **Education** | School, degree, field and year, when recorded |
| **Confidence** | High when two sources agree that the person attended |

## How it works

```mermaid
flowchart LR
  A[University name<br>and location] --> B[Match the right<br>university]
  B --> C[Find alumni in<br>Wikidata and Wikipedia]
  C --> D[Rank by fame,<br>sort by seniority]
  D --> E[Agent verifies<br>each current role]
  E --> F[Agent finds<br>published contacts]
  F --> G[Contact rule drops<br>guesses and leaks]
  G --> H[HTML, CSV,<br>Markdown, JSON]
```

- **Fame** is the number of Wikimedia sites, mostly Wikipedia languages, with a page about the person.
- **Shared names stop the run.** "Trinity College" exists in Cambridge, Oxford, Dublin and Hartford, so Alumnider asks instead of guessing.
- **The script has nothing to install.** It is one Python file that uses the standard library.

<details>
<summary><strong>Files in this repository</strong></summary>

```text
skills/alumnider/
  SKILL.md                     the workflow your agent follows
  scripts/alumnider.py         search, checks and output
  references/                  contact sources, finding more alumni, data format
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

It works for any university with alumni on Wikidata or Wikipedia. Big, English-speaking universities have the best coverage. For smaller ones the skill tells the agent how to search award pages, local Wikipedias and news.
</details>

<details>
<summary><strong>Is it free?</strong></summary>

Yes. Wikidata and Wikipedia are free and need no key. Your agent's own usage costs whatever it normally does. Checking people one by one takes many web searches, so start with 10 to 25.
</details>

<details>
<summary><strong>Why are roles marked unverified?</strong></summary>

They come straight from open data, which can be years old. Ask your agent to verify them, or open the links yourself.
</details>

<details>
<summary><strong>Does it scrape LinkedIn?</strong></summary>

No. It records public profile links from Wikidata or from search results.
</details>

<details>
<summary><strong>A person is missing or wrong. What can I do?</strong></summary>

Fix the entry on [Wikidata](https://www.wikidata.org). The next search picks it up, and so does every other tool that uses Wikidata.
</details>

## Roadmap

- [ ] Alumni categories from Wikipedia in other languages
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
- [Agent Skills](https://agentskills.io), the open format this skill uses
- [vercel-labs/skills](https://github.com/vercel-labs/skills), the installer
- [Superpowers](https://github.com/obra/superpowers), [Sherlock](https://github.com/sherlock-project/sherlock) and [Maigret](https://github.com/soxoj/maigret), whose repositories shaped this one

Alumnider is independent. It is not affiliated with any university, person or company named here.

## License

[MIT](LICENSE). The licence covers the code and logo, not the data you collect with it.
