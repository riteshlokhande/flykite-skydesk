"""Evaluation gate: a release must not be worse than the rules in eval/gate.json or than the approved baseline.

  python scripts/eval_gate.py check   [--latest eval/latest.json] [--baseline eval/baseline.json] [--gate eval/gate.json]
  python scripts/eval_gate.py promote [--latest ...] [--baseline ...]      approve the latest run as the new baseline

eval/latest.json is written by the evaluation cell of the notebook (Section 9), which runs the 49 questions through the
application engine with the real models. The measures need no judge model: they test what the application adds around the models.
"""
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def summarize(rows):
    """rows: one dict per question with answered, seconds, unfetched_citations, unmatched_numbers, same_sections."""
    n = len(rows)
    rate = lambda f: round(sum(1 for r in rows if f(r)) / n, 4) if n else 0.0
    return {'n': n, 'answered_rate': rate(lambda r: r['answered']), 'retrieval_parity': rate(lambda r: r['same_sections']),
            'unfetched_citation_rate': rate(lambda r: r['unfetched_citations'] > 0), 'flagged_number_rate': rate(lambda r: r['unmatched_numbers'] > 0),
            'median_seconds': round(statistics.median(r['seconds'] for r in rows), 2) if rows else 0.0}


def check(metrics, gate, baseline=None):
    """Returns (passed, report lines)."""
    lines, passed = [], True

    def line(ok, text):
        nonlocal passed
        passed = passed and ok
        lines.append(('PASS ' if ok else 'FAIL ') + text)

    line(metrics['n'] >= gate['min_questions'], f"questions {metrics['n']} (needs at least {gate['min_questions']})")
    line(metrics['answered_rate'] >= gate['min_answered_rate'], f"answered_rate {metrics['answered_rate']} (at least {gate['min_answered_rate']})")
    line(metrics['retrieval_parity'] >= gate['min_retrieval_parity'], f"retrieval_parity {metrics['retrieval_parity']} (at least {gate['min_retrieval_parity']}): same sections as the notebook")
    line(metrics['unfetched_citation_rate'] <= gate['max_unfetched_citation_rate'], f"unfetched_citation_rate {metrics['unfetched_citation_rate']} (at most {gate['max_unfetched_citation_rate']})")
    line(metrics['flagged_number_rate'] <= gate['max_flagged_number_rate'], f"flagged_number_rate {metrics['flagged_number_rate']} (at most {gate['max_flagged_number_rate']})")
    line(metrics['median_seconds'] <= gate['max_median_seconds'], f"median_seconds {metrics['median_seconds']} (at most {gate['max_median_seconds']})")
    if baseline:
        reg = gate['max_regression']
        for key in ('unfetched_citation_rate', 'flagged_number_rate'):
            line(metrics[key] <= baseline[key] + reg[key], f"{key} {metrics[key]} against baseline {baseline[key]} (may rise by {reg[key]})")
        limit = round(baseline['median_seconds'] * reg['median_seconds_ratio'], 2)
        line(metrics['median_seconds'] <= limit, f"median_seconds {metrics['median_seconds']} against baseline {baseline['median_seconds']} (at most {limit})")
    return passed, lines


def _option(name, default):
    return Path(sys.argv[sys.argv.index(name) + 1]) if name in sys.argv else default


if __name__ == '__main__':
    if len(sys.argv) < 2 or sys.argv[1] not in ('check', 'promote'):
        sys.exit(__doc__)
    latest_path, baseline_path = _option('--latest', ROOT / 'eval' / 'latest.json'), _option('--baseline', ROOT / 'eval' / 'baseline.json')
    latest = json.load(open(latest_path))
    if sys.argv[1] == 'promote':
        json.dump(latest, open(baseline_path, 'w'), indent=2)
        print(f'Baseline updated from {latest_path.name}.')
        sys.exit(0)
    gate = json.load(open(_option('--gate', ROOT / 'eval' / 'gate.json')))
    baseline = json.load(open(baseline_path)) if baseline_path.exists() else None
    ok, report = check(latest, gate, baseline)
    print('\n'.join(report))
    print('Evaluation gate: ' + ('PASSED' if ok else 'FAILED'))
    sys.exit(0 if ok else 1)
