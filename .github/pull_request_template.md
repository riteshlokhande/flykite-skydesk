## What changes and why
<!-- One or two sentences. Link the issue if there is one. -->

## Type
- [ ] feature  - [ ] fix  - [ ] data or model change  - [ ] documentation  - [ ] pipeline

## Checklist
- [ ] `ruff check .` and `python -m pytest` pass locally (CI repeats them)
- [ ] No keys, tokens or personal details in the change (secrets stay in Streamlit secrets and Colab Secrets)
- [ ] Data or model change: `python scripts/manifest.py make` was run and `eval/latest.json` shows the gate passing
- [ ] User-facing change: a screenshot is attached
- [ ] `CHANGELOG.md` updated, and `VERSION` raised if this is a release
