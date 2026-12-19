# MLOps for FlyKite SkyDesk

SkyDesk is a retrieval-augmented assistant, so a release changes three things that must be tracked together: the **code**, the **data** (handbook sections, chunks and their vectors) and the **settings** (selected model combination, temperature, prompt, model order). The pipeline treats a change in any of them as a release.

```mermaid
flowchart LR
  A[Notebook: tuning and selection<br/>Sections 5 to 7] --> B[Section 8 export<br/>data + config]
  B --> C[manifest.py make<br/>fingerprint of the data]
  C --> D[Feature branch and pull request]
  D --> E{CI: quality}
  E -->|ruff, pytest, privacy scan,<br/>manifest, evaluation gate| F[Merge to main]
  F --> G[Streamlit Community Cloud<br/>redeploys main]
  G --> H[Smoke test]
  H --> I[Monitoring and feedback<br/>Admin page]
  I -->|problems found| A
```

## Stages
| Stage | What happens | Where |
|---|---|---|
| Experiment tracking | Every combination C1 to C14, the judge scores and the selected combination C9 are recorded in the notebook and saved as `model_scores.csv` and `config.json`. | Notebook Sections 5 to 8 |
| Data and model versioning | `scripts/manifest.py make` writes `data/MANIFEST.json` with a SHA-256 hash of every data file, the counts and a short `data_id`. The app and CI compare the files with it, so changed data cannot be released unnoticed. | `scripts/manifest.py` |
| Continuous integration | On every pull request: lint (`ruff`), 35 tests with stand-in models (engine, page, pipeline, privacy scan), manifest check, evaluation gate. No secrets and no handbook text are needed. | `.github/workflows/ci.yml` |
| Evaluation gate | The notebook runs the 49 questions through the application engine with the real models and writes `eval/latest.json`. The gate requires: same sections as the notebook retriever for every question, at least 98% answered, citations to unfetched sections at most 6%, unmatched figures at most 6%, median time at most 15 s, and no worse than the approved baseline (`eval/baseline.json`) by more than the allowed margin. | `scripts/eval_gate.py`, `eval/gate.json` |
| Continuous delivery | Merging to `main` redeploys the app on Streamlit Community Cloud. A tag `vX.Y.Z` publishes a GitHub release after the Release workflow checks that the tag equals `VERSION`. | `.github/workflows/release.yml` |
| Monitoring | The Admin page shows the app version, whether the data matches its manifest, and from the running copy: questions, answers reused, handovers between models, flags for HR, conflicts shown, figure or citation warnings, answers without a model, median time and the share of thumbs up. | Admin page |
| Feedback loop | Every answer has thumbs up or down. Answers marked not helpful are listed on the Admin page; they become new test questions or prompt changes in the next notebook round. | Admin page |
| Rollback | Revert the pull request on `main` (Streamlit redeploys the previous state), or redeploy a tag. | Git |

## Smoke test after a deployment
1. Open the app, sign in, check the Admin page: version is the new one and **Data check** says *Matches manifest*.
2. Ask one topic card and one free-text question: the answer arrives, sources are listed, no error box.
3. Ask a follow-up chip and give a thumbs up: the Admin page counts the question and the feedback.

## Releasing new data or a new model setting
1. Re-run Sections 5 to 8 in the notebook (a new combination or new handbook version).
2. Copy the files of `app/data` into `data/` on a `data/<topic>` branch and run `python scripts/manifest.py make`.
3. Run the evaluation cell of the notebook. If it passes, run `python scripts/eval_gate.py promote` to approve the run as the new baseline, and commit `eval/latest.json` and `eval/baseline.json`.
4. Open the pull request, wait for CI, merge, tag.

## Limits of this setup (honest notes)
- The model providers are external services; their behaviour and limits can change without a release. The evaluation gate catches the effects, it does not prevent them.
- Streamlit Community Cloud keeps the usage database only while the app is running, so monitoring figures restart after a redeploy.
- The gate measures what the application adds (retrieval parity, citations, figures, time). Answer quality in the sense of the judge model is measured in the notebook, not in CI.
