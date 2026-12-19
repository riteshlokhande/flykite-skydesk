"""Stand-in embedder and models with invented handbook text, for tests and layout checks. No real handbook data, no API calls."""
import json, os, re, time, zlib
from pathlib import Path
import numpy as np
import skydesk_core as core

SECTIONS = [
    ('1.1', 'Employment Policies', 'Duration of Initial Probation', 1, 'Initial probation lasts 90 days for new employees.'),
    ('1.3', 'Employment Policies', 'Impact on Benefits', 1, 'During probation including an extension an employee is not eligible for annual leave encashment or performance bonuses.'),
    ('2.3', 'Equal Opportunity', 'Reporting Suspected Violations', 2, 'Report within 15 calendar days using the helpline or hr.ethics@flykiteair.com.'),
    ('3.1', 'Special Leave Policy', 'Covered Situations', 3, 'Bereavement of immediate family is covered.'),
    ('3.2', 'Special Leave Policy', 'Entitlement', 3, 'Up to 5 consecutive working days per incident. On probation the limit is 2 consecutive working days.'),
    ('3.7', 'Special Leave Policy', 'Notification Process', 3, 'Inform your direct supervisor at least 48 hours before planned leave. Emergency: verbal notice within 6 hours, written within 24 hours.'),
    ('7', 'Attendance and Absence Management', 'Attendance and Absence Management', 4, 'Email your supervisor at least 1 day before a planned absence. Call within 1 hour of shift start.'),
    ('10', 'Compensation and Benefits', 'Compensation and Benefits', 5, 'Health insurance starts after 30 days of service.'),
]


class FakeEmbedder:
    def encode(self, texts, normalize_embeddings=True):
        out = []
        for t in texts:
            v = np.zeros(128)
            for w in re.findall(r'[a-z]+', t.lower()):
                v[zlib.crc32(w.encode()) % 128] += 1
            out.append(v / (np.linalg.norm(v) or 1))
        return np.array(out)


def make_data(d):
    d = Path(d); d.mkdir(parents=True, exist_ok=True)
    secs = [{'id': i, 'policy': p, 'title': t, 'page': pg, 'text': tx} for i, p, t, pg, tx in SECTIONS]
    chunks = [{'id': s['id'] + '-0', 'text': f"Section {s['id']} | {s['policy']} | {s['title']}\n{s['text']}", 'sections': [s['id']], 'page': s['page']} for s in secs]
    np.save(d / 'vectors.npy', FakeEmbedder().encode([c['text'] for c in chunks]).astype('float32'))
    json.dump(secs, open(d / 'sections.json', 'w')); json.dump(chunks, open(d / 'chunks.json', 'w'))
    cfg = {'models': {'m1': {'provider': 'groq', 'id': 'x'}, 'm2': {'provider': 'gemini', 'id': 'y'}, 'm3': {'provider': 'ollama', 'id': 'z'}},
           'grid_order': ['m1', 'm2', 'm3'], 'embedding_model': 'fake', 'query_prompt': '', 'k': 3, 'extra': 1, 'temperature': 0.3,
           'combination': 'C9', 'combination_description': 'stand-in data', 'cache_threshold': 0.87, 'limits': {'m1': {'calls_per_minute': 50}},
           'rag_rules': 'Answer only from the handbook. Format: Answer: ... Sections used: ... Flag for HR: ...'}
    json.dump(cfg, open(d / 'config.json', 'w'))
    return d


class FakeProviders:
    """Stand-in models. Answers are invented and say so. SKYDESK_FAKE_DELAY slows them down for screenshots of the progress steps."""
    def __init__(self, models):
        self.models, self.calls, self.fail_next = models, [], {}

    def available(self):
        return ['m1', 'm2']

    def call(self, key, system, user, temperature=0.3, max_tokens=1024, json_mode=False):
        self.calls.append((key, user[:40]))
        time.sleep(float(os.environ.get('SKYDESK_FAKE_DELAY', 0)))
        if self.fail_next.get(key):
            self.fail_next[key] -= 1
            raise core.RateLimited(5)
        if core.FOLLOWUP_RULES[:30] in system:
            latest = user.split('LATEST MESSAGE:')[-1].lower()
            if 'probation' in latest:           # the stand-in model treats a message about probation as a follow-up
                return {'text': json.dumps({'follow_up': True, 'question': 'How much bereavement leave can I take if I am still on probation?'}), 'finish': 'stop'}
            return {'text': json.dumps({'follow_up': False, 'question': latest.strip()}), 'finish': 'stop'}
        if core.RADAR_RULES[:30] in system:
            if 'planned leave' in user.split('\n')[0].lower():
                return {'text': json.dumps({'conflicts': [{'topic': 'Planned leave notice', 'section_a': 'Section 3.7', 'quote_a': 'at least 48 hours before planned leave',
                                                           'section_b': '7', 'quote_b': 'at least 1 day before a planned absence'}]}), 'finish': 'stop'}
            return {'text': json.dumps({'conflicts': [{'topic': 'x', 'section_a': '3.2', 'quote_a': 'this sentence is invented by the model', 'section_b': '7', 'quote_b': 'also invented here'}]}), 'finish': 'stop'}
        if core.ENOUGH_RULES[:30] in system:
            return {'text': json.dumps({'enough': False, 'missing': 'maternity leave duration'}), 'finish': 'stop'}
        if 'probation' in user.lower():
            return {'text': 'Answer: Stand-in answer. On probation the limit is 2 consecutive working days and 99 hours of notice.\nSections used: 3.2; 4\nFlag for HR: None', 'finish': 'stop'}
        return {'text': 'Answer: Stand-in answer, not handbook text. Up to 5 consecutive working days. Notice within 6 hours and 24 hours.\n'
                        'Sections used: 3.2; 3.7\nFlag for HR: Notice rules differ between sections', 'finish': 'stop'}


def build_engine(tmp):
    make_data(Path(tmp) / 'data')
    hb = core.Handbook(Path(tmp) / 'data'); hb._embedder = FakeEmbedder()
    fp = FakeProviders(hb.config['models'])
    return core.SkyDesk(hb, fp, core.UsageDB(Path(tmp) / 'u.db')), fp


def patch_for_app(tmp):
    """Makes app.py use the stand-in data and models (for AppTest and the layout screenshots)."""
    data = make_data(Path(tmp) / 'data')
    os.environ['SKYDESK_DATA'] = str(data); os.environ['SKYDESK_DB'] = str(Path(tmp) / 'u.db')
    core.DATA_DIR = data
    original = core.Handbook.__init__

    def init(self, data_dir=None):
        original(self, data); self._embedder = FakeEmbedder()
    core.Handbook.__init__ = init
    core.Providers = FakeProviders
    return original
