# Contributing

Thanks for helping. Small pull requests are the easiest to review.

## Good first contributions

- A job title that lands in the wrong level: add it to the test table in `tests/test_alumnider.py`, then fix the rule.
- A people-search or leak site missing from `BLOCKED_SOURCES`.
- Words for "graduated" and "alumni" in your language: `STUDIED` and `ALUMNI_LINK` in `alumnider_sources.py`.
- Install steps for an agent that you use and have tested.

## Setup

```bash
git clone https://github.com/Knowasiak/alumnider
cd alumnider
python3 -m unittest discover -s tests
python3 skills/alumnider/scripts/alumnider.py search "University of Lagos" --limit 10
```

There is nothing to install.

## Rules

- Standard library only, Python 3.9+.
- Add a test for each change in behaviour. Tests must run offline.
- Do not commit real alumni lists, emails or phone numbers. Use made-up people in tests.
- Changes that loosen the contact rule are not accepted. [RESPONSIBLE_USE.md](RESPONSIBLE_USE.md) explains why.

By contributing you agree that your work is released under the [MIT License](LICENSE) and that you follow the [Code of Conduct](CODE_OF_CONDUCT.md).
