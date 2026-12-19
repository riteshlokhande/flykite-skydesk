# Changelog

Versions follow semantic versioning. Each release is a Git tag `vX.Y.Z` made from `main` after the CI pipeline passes.

## 1.0.1
- Fix: the assistant first decides whether a message continues the conversation or is a new question. A new question stays as typed, so it cannot be turned into a follow-up on an earlier topic and answered from the answer cache of that topic.

## 1.0.0
- First release: tested with the seven models, evaluation gate passed (eval/latest.json), data manifest in data/MANIFEST.json.

## 0.9.0 (initial import)
- Streamlit web application for the Flykite Airlines HR Policy Handbook with the AI Model Grid, follow-up questions, answer reuse, conflict check and figure and citation check.
- Logo, topic cards, suggested follow-ups, progress steps, feedback buttons, admin page with quality monitoring.
- CI pipeline: lint, tests with stand-in models, data manifest, evaluation gate, privacy scan.
