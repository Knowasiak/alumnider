# Responsible use

Alumnider builds lists of people who are notable in public life. It is made for alumni offices, event organisers, journalists, researchers, founders and students.

## What it collects

Facts already published about a person's public role: name, degree, job, work city, official profiles, and contact details that the person or their office put online so the public can use them.

## What it leaves out

| Left out | How |
|---|---|
| Home addresses, family, health, religion and similar | There is no field for them |
| Details from data brokers, people-search and leak sites | Known sites are blocked in code, and the skill tells agents to reject others |
| Anything behind a login, such as LinkedIn or Facebook pages | Never opened in code |
| Pages a site asks robots not to read | Skipped in code, following `robots.txt` |
| Guessed email addresses | Dropped in code |
| Private mailboxes, such as Gmail, that researchers show on ORCID | Skipped in code |
| Direct contacts with no source page | Dropped in code |
| Direct contacts of people who have died | Dropped in code |
| Anyone recorded as under 18 | Skipped in code |

The code checks the source that the agent records. It cannot check that the agent read the page correctly, so look at the links before you rely on a detail.

## What you must not use it for

Stalking, harassment, doxxing, discrimination, bulk unsolicited messages, identity fraud, or finding someone who does not want to be found.

## Your duties

Once you save a list, you are responsible for it. Laws such as the GDPR (EU and UK), the DPDP Act (India) and the CCPA (California) may apply, even to public information. In general: have a clear reason, keep only what you need, say where you got an address, honour opt-outs, and delete old lists and the cache folder `~/.cache/alumnider`. This is not legal advice.

## Ask to be left out

Alumnider has no database and no server. Lists exist only on the computers of the people who run it.

- **You appear in the example in this repository:** [open an issue](https://github.com/Knowasiak/alumnider/issues/new/choose) and the entry will be removed. Do not post private details in the issue.
- **Your Wikidata entry is wrong or has too much detail:** fix it there, or use the [Wikidata rules on living people](https://www.wikidata.org/wiki/Wikidata:Living_people). Every tool that reads Wikidata benefits.
- **You hold a list and someone opts out:** put their name or Wikidata ID in a text file and pass it with `--suppress`.
