# FlyKite SkyDesk (private academic project)

HR policy assistant for Flykite Airlines employees. It answers only from the HR Policy Handbook, lists the sections used, tells the employee when two sections disagree or the handbook does not cover the question, and switches to another model when one is busy.

**Private use only.** The handbook text in `data/` is limited to the project owner. Keep the repository private and the app restricted to invited viewers.

## What an employee sees
Logo and welcome, four topic cards plus a free-text box, progress steps while SkyDesk works, the answer with a trust strip (sources, checks, conflicts, model and time), clear boxes for *confirm with HR*, *handbook may not cover this*, *two sections disagree* and *please double-check*, a sources panel with the exact handbook text, suggested follow-ups, thumbs up or down, and a download of the conversation.

## Repository
| Path | Purpose |
|---|---|
| `app.py`, `ui.py` | Streamlit page and its components (messages, cards, sources, feedback) |
| `skydesk_core.py` | Search, answer prompt, AI Model Grid, usage and feedback database, follow-ups, answer reuse, conflict and figure checks, manifest |
| `assets/` | Logo, icon and header artwork (SVG) |
| `data/` | Written by Section 8 of the notebook: `sections.json`, `chunks.json`, `vectors.npy`, `config.json`, `model_scores.csv`, `MANIFEST.json` |
| `tests/` | 35 tests with stand-in models and invented text (`python -m pytest`); `standin_app.py` shows the layout without any model |
| `scripts/` | `manifest.py` (data fingerprint), `eval_gate.py` (release gate) |
| `eval/` | `gate.json` (rules), `latest.json` and `baseline.json` (written by the notebook) |
| `.github/` | CI and release workflows, pull request template, code owners, dependabot |
| `docs/` | `GIT_WORKFLOW.md`, `MLOPS.md` |

## Settings (from the notebook tuning)
Whole handbook sections as chunks, gte-large embeddings, similarity search for 8 sections plus up to 3 neighbours of the best-matching policy, temperature 0.30, the RAG prompt. Models are tried in the order of their groundedness and relevance scores. Hosted models (Groq, Gemini) run on Streamlit; the Ollama models run only where `OLLAMA_HOST` is set.

## Deploy on Streamlit Community Cloud
1. Push `main` to the private GitHub repository (see `docs/GIT_WORKFLOW.md`).
2. On share.streamlit.io choose **Create app**, pick the repository, branch `main`, main file `app.py`. In **Advanced settings** choose Python 3.12 and paste the secrets (`.streamlit/secrets.toml.example`).
3. Under **Share**, make the app private and invite only your own e-mail address.
4. The first start takes about a minute because the search model is downloaded. If the app runs out of memory, set `SKYDESK_SEARCH = "keyword"` in the secrets.

## Run and test locally
```
pip install -r requirements.txt -r requirements-dev.txt
ruff check . && python -m pytest
export GROQ_API_KEY=... GEMINI_API_KEY=...        # optional: OLLAMA_HOST=http://localhost:11434
streamlit run app.py
streamlit run tests/standin_app.py                  # layout only, invented answers
```
