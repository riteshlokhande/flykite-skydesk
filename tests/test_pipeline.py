"""Tests of the release pipeline: data manifest, evaluation gate, version file, workflows and privacy scan."""
import json
import re
import subprocess
import sys
from pathlib import Path
import pytest
import yaml
import eval_gate
import fakes
import skydesk_core as core

ROOT = Path(__file__).resolve().parents[1]
ALLOWED_EMAILS = {'hr.ethics@flykiteair.com'}


def run(*args, cwd=ROOT):
    return subprocess.run([sys.executable, *args], cwd=cwd, capture_output=True, text=True)


def test_manifest_is_written_verified_and_detects_changes(tmp_path):
    data = fakes.make_data(tmp_path / 'data')
    assert core.verify_manifest(data)[0] is False                       # no manifest yet
    assert run('scripts/manifest.py', 'make', str(data)).returncode == 0
    assert core.verify_manifest(data) == (True, [])
    saved = json.load(open(data / 'MANIFEST.json'))
    assert saved['chunks'] == saved['vector_rows'] == 8 and len(saved['data_id']) == 12 and saved['created']
    (data / 'sections.json').write_text(json.dumps([{'id': '1', 'policy': 'x', 'title': 'x', 'page': 1, 'text': 'changed'}]))
    ok, problems = core.verify_manifest(data)
    assert not ok and 'sections.json changed since the manifest was written' in problems
    assert run('scripts/manifest.py', 'check', str(data)).returncode == 1


def test_manifest_check_can_skip_when_there_is_no_data_yet(tmp_path):
    assert run('scripts/manifest.py', 'check', str(tmp_path / 'nothing'), '--allow-missing').returncode == 0
    assert run('scripts/manifest.py', 'check', str(tmp_path / 'nothing')).returncode == 1


ROWS = [{'id': f'Q{i}', 'answered': True, 'seconds': 2.0, 'unfetched_citations': 0, 'unmatched_numbers': 0, 'same_sections': True} for i in range(49)]


def test_eval_summary_and_gate_pass_for_good_run(tmp_path):
    m = eval_gate.summarize(ROWS)
    assert m['n'] == 49 and m['answered_rate'] == 1.0 and m['retrieval_parity'] == 1.0 and m['median_seconds'] == 2.0
    ok, lines = eval_gate.check(m, json.load(open(ROOT / 'eval' / 'gate.json')), baseline=None)
    assert ok and all(line.startswith('PASS') for line in lines)


def test_eval_gate_fails_on_bad_retrieval_unfetched_citations_and_regression():
    gate = json.load(open(ROOT / 'eval' / 'gate.json'))
    bad = [dict(r) for r in ROWS]
    bad[0]['same_sections'] = False
    for r in bad[1:6]:
        r['unfetched_citations'] = 1
    ok, lines = eval_gate.check(eval_gate.summarize(bad), gate, baseline=None)
    assert not ok and any(line.startswith('FAIL retrieval_parity') for line in lines) and any(line.startswith('FAIL unfetched_citation_rate') for line in lines)
    base = eval_gate.summarize(ROWS)
    slower = eval_gate.summarize([{**r, 'seconds': 9.0} for r in ROWS])
    ok, lines = eval_gate.check(slower, gate, baseline=base)
    assert not ok and any('median_seconds' in line and line.startswith('FAIL') for line in lines)


def test_promote_copies_latest_to_baseline(tmp_path):
    (tmp_path / 'latest.json').write_text(json.dumps(eval_gate.summarize(ROWS)))
    assert run('scripts/eval_gate.py', 'promote', '--latest', str(tmp_path / 'latest.json'), '--baseline', str(tmp_path / 'baseline.json')).returncode == 0
    assert json.load(open(tmp_path / 'baseline.json'))['n'] == 49


def test_version_file_is_semantic_and_changelog_mentions_it():
    version = (ROOT / 'VERSION').read_text().strip()
    assert re.fullmatch(r'\d+\.\d+\.\d+', version)
    assert version in (ROOT / 'CHANGELOG.md').read_text()


@pytest.mark.parametrize('name', ['ci.yml', 'release.yml'])
def test_workflows_are_valid_yaml_with_jobs(name):
    wf = yaml.safe_load(open(ROOT / '.github' / 'workflows' / name))
    assert wf['jobs'] and (wf.get('on') or wf.get(True))


def test_ci_runs_lint_tests_manifest_and_gate():
    text = (ROOT / '.github' / 'workflows' / 'ci.yml').read_text()
    for step in ('ruff check', 'pytest', 'manifest.py check', 'eval_gate.py check'):
        assert step in text


def test_no_secrets_or_personal_details_in_tracked_text():
    """Keys, tokens and e-mail addresses other than the HR contact must never be committed (data files included)."""
    patterns = [r'gsk_[A-Za-z0-9]{20,}', r'AIza[0-9A-Za-z_-]{30,}', r'hf_[A-Za-z0-9]{30,}', r'gh[pousr]_[A-Za-z0-9]{30,}', r'github_pat_[A-Za-z0-9_]{30,}']
    skip = {'.git', '__pycache__', '.pytest_cache', '.ruff_cache'}
    for path in ROOT.rglob('*'):
        if not path.is_file() or skip & set(path.parts) or path.suffix in {'.npy', '.png', '.db', '.pyc'}:
            continue
        text = path.read_text(errors='ignore')
        for pat in patterns:
            assert not re.search(pat, text), f'possible key in {path.relative_to(ROOT)}'
        if 'tests' not in path.parts and 'data' in path.parts or path.name in ('sections.json', 'chunks.json'):
            emails = set(re.findall(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+', text)) - ALLOWED_EMAILS
            assert not emails, f'unexpected e-mail address in {path.relative_to(ROOT)}'
            assert not re.search(r'personal use', text, re.I), f'watermark line in {path.relative_to(ROOT)}'
