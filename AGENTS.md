# Working in this repository

- The skill is `skills/alumnider/`. Everything an installed copy needs must live in that folder.
- The scripts use the Python standard library only and support Python 3.9+. Playwright is the one optional extra. Do not add dependencies.
- `alumnider_sources.py` finds people, `alumnider_check.py` confirms roles and contacts, `alumnider_common.py` holds web access and the contact rule, `alumnider.py` is the command line.
- Never open sites that need a login, get around a block, or skip `robots.txt`. See `NEVER_OPEN` and `allowed()`.
- Run the tests with `python3 -m unittest discover -s tests`. They work offline.
- The contact rule in `check_contact()` in `alumnider_common.py` is the core promise of the project. Changes that loosen it are not accepted. See `RESPONSIBLE_USE.md`.
- Keep the version the same in `alumnider_common.py`, `SKILL.md`, `pyproject.toml`, `CITATION.cff` and the plugin manifests.
- Never commit a generated alumni list. `examples/` is the only exception.
