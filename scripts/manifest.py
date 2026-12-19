"""Data manifest: a fingerprint of the approved data files.

  python scripts/manifest.py make  [data_dir]                 write data/MANIFEST.json (run after Section 8 of the notebook)
  python scripts/manifest.py check [data_dir] [--allow-missing]   exit 1 when the data differs from the manifest
"""
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import skydesk_core as core  # noqa: E402


def make(data_dir):
    m = core.data_manifest(data_dir)
    m['data_id'] = hashlib.sha256(''.join(f['sha256'] for f in m['files'].values()).encode()).hexdigest()[:12]
    m['created'] = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
    m['app_version'] = (ROOT / 'VERSION').read_text().strip() if (ROOT / 'VERSION').exists() else 'unknown'
    json.dump(m, open(Path(data_dir) / 'MANIFEST.json', 'w'), indent=2)
    print(f"Manifest written: data_id {m['data_id']}, {m['sections']} sections, {m['chunks']} chunks, combination {m['combination']}")
    return 0


def check(data_dir, allow_missing):
    if not (Path(data_dir) / 'config.json').exists():
        print('No data files in this checkout.' + (' Skipped.' if allow_missing else ' Run Section 8 of the notebook and copy the files into data/.'))
        return 0 if allow_missing else 1
    ok, problems = core.verify_manifest(data_dir)
    print('Data matches the manifest.' if ok else 'Data check failed: ' + '; '.join(problems))
    return 0 if ok else 1


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    if not args or args[0] not in ('make', 'check'):
        sys.exit(__doc__)
    folder = args[1] if len(args) > 1 else str(ROOT / 'data')
    sys.exit(make(folder) if args[0] == 'make' else check(folder, '--allow-missing' in sys.argv))
