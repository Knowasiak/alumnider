# Working in this repository

- The skill is `skills/alumnider/`. Everything an installed copy needs must live in that folder.
- The script uses the Python standard library only and supports Python 3.9+. Do not add dependencies.
- Run the tests with `python3 -m unittest discover -s tests`. They work offline.
- The contact rule in `check_contact()` is the core promise of the project. Changes that loosen it are not accepted. See `RESPONSIBLE_USE.md`.
- Keep the version the same in `alumnider.py`, `SKILL.md`, `pyproject.toml`, `CITATION.cff` and the plugin manifests.
- Never commit a generated alumni list. `examples/` is the only exception.
