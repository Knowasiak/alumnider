# alumni.json

```text
tool, generated            version and date of the run
university                 qid, name, description, country, places
sources                    how many people each source gave
leads, queries             names and searches shown in review.md
people[]                   one entry per person, most famous first
```

| Field in `people[]` | Meaning |
|---|---|
| `id` | Wikidata ID, or any unique text for people you add |
| `name`, `description` | description is used for the level when no role is known |
| `living` | `false` removes email, phone, WhatsApp and press contacts |
| `education[]` | `school`, `degree`, `field`, `year` |
| `roles[]` | everything found in open data, with `past: true` for roles that ended |
| `current_role` | `title`, `organization`, `since`, `source_url`, `verified`, and `corroborated` with the second source |
| `evidence` | the sentence that shows they studied there |
| `notes`, `hint` | what the checks found, shown in `review.md` |
| `location` | `city`, `country`, `basis` (`work location` or `employer headquarters`) |
| `contacts[]` | `type`, `value`, `basis`, `source_url`, `verified` |
| `fame_score` | number of Wikimedia sites (mostly Wikipedia languages) with a page on the person |
| `alumni_sources`, `alumni_confidence` | `high` means two independent sources agree that they attended |

`tier` is calculated by `render`. Do not set it by hand: correct the title instead.

## Levels

| Key | Shown as | Example titles |
|---|---|---|
| `founder` | Founder / Owner | Co-founder & CEO, Owner |
| `c_suite` | C-suite | CEO, CFO, President, Managing Director |
| `board` | Board / Chair | Chairperson, Board member |
| `vp_head` | VP / Head | SVP Engineering, Head of Product, Partner |
| `director` | Director | Director of Engineering |
| `manager` | Manager / Lead | Product Manager, Team Lead |
| `public_office` | Public office | Minister, Senator, Judge |
| `academia` | Academia / Research | Professor, Dean |
| `arts_sport_media` | Arts / Sport / Media | Film director, Actor, Cricketer |
| `professional` | Other professional | any other known job |
| `unclassified` | Unclassified | nothing known |

A person with several titles gets the highest one in this order. Outside business there is no common ladder, so those people are grouped by field.
