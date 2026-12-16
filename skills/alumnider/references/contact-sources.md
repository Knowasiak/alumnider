# Where to find published contacts

Try the sources in this order. The first ones are the most reliable and the most likely to get a reply.

| Order | Source | What it usually gives | `basis` |
|---|---|---|---|
| 1 | The person's own website, contact or about page | email, contact form, agent, sometimes WhatsApp for business | `self_published` |
| 2 | Employer's leadership or team page | title, biography, office location | `employer_published` |
| 3 | Employer's newsroom or investor page | press email, switchboard | `press_office` |
| 4 | University faculty page | work email, office phone, lab site | `employer_published` |
| 5 | Parliament or government directory | office email and phone | `employer_published` |
| 6 | Agent, publisher, speaker bureau or team | booking contact | `press_office` |
| 7 | Public bio on LinkedIn, X, GitHub or Instagram | profile link, business email in the bio | `public_profile` for the link, `self_published` for an email in the bio |

## Search patterns

```text
"<name>" contact OR press OR media site:<their own domain>
"<name>" <employer> leadership
"<name>" <employer> "media contact"
"<name>" speaker OR agent OR booking
"<name>" site:linkedin.com/in <employer>
```

## Contact types

| `type` | Record | Do not record |
|---|---|---|
| `linkedin`, `x`, `github`, `instagram`, `facebook`, `youtube` | full profile URL | fan, parody or namesake accounts |
| `website`, `portfolio`, `company_page`, `contact_form` | full URL | parked or expired domains |
| `email` | address shown on a page you opened | guessed patterns, personal addresses found in leaks |
| `phone` | office or switchboard number, with country code | personal mobiles, unless the person lists the number for business |
| `whatsapp` | number or `wa.me` link the person or office offers for contact | a phone number you only tested or assumed is on WhatsApp |
| `press_contact` | newsroom, agent or assistant contact | an employee's private details |
| `google_scholar`, `orcid` | profile URL | |

## Sources that are never valid

- People-search and data-broker sites, such as RocketReach, ZoomInfo, Apollo, Lusha, ContactOut, Truecaller and Spokeo
- Breach dumps, paste sites and "leaked database" search tools
- Search result snippets that you did not open
- Other people's contact books, chat groups or screenshots

The script blocks the common ones. The list is not complete, so apply the same test to any site: did this person, or their office, put this here so the public can reach them?

## If the user will contact people

Tell them once, briefly: rules on storing personal data and sending unsolicited messages depend on the country (for example GDPR in the EU and UK, the DPDP Act in India, CAN-SPAM in the US). They should say where they found the address, offer a way to opt out, and delete the record when asked. This is general information, not legal advice.
