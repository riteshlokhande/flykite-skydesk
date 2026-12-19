"""FlyKite SkyDesk core: handbook search, answering, AI Model Grid and assistant checks.

The settings come from data/config.json, which the project notebook (Section 8) writes:
section chunks, gte-large embeddings, similarity search with k sections plus the neighbour rule,
temperature 0.30 and the RAG prompt. Nothing in this file calls a model unless it is asked to.
"""
import json, os, re, sqlite3, tempfile, threading, time
from pathlib import Path
import numpy as np

DATA_DIR = Path(os.environ.get('SKYDESK_DATA', Path(__file__).parent / 'data'))


def get_secret(name):
    """Read a key from the environment or from Streamlit secrets (never from the code)."""
    value = os.environ.get(name)
    if value:
        return value
    try:
        import streamlit as st
        return st.secrets.get(name)
    except Exception:
        return None


# ---------------------------------------------------------------- text helpers
def clean_text(s):
    """Lower case, single spaces, no punctuation: small layout differences do not matter."""
    return re.sub(r'[^a-z0-9 ]', '', re.sub(r'\s+', ' ', str(s).lower())).strip()


def section_number(value):
    """'Section 3.7' -> '3.7'"""
    return re.sub(r'[^\d.]', '', str(value)).strip('.')


def parse_answer(text):
    """Split a RAG reply into its three parts: answer, sections used, flag for HR."""
    ans = re.search(r'Answer:\s*(.*?)(?=\n\s*Sections? used:|\n\s*Flag for HR:|\Z)', text, flags=re.S | re.I)
    sec = re.search(r'Sections? used:\s*(.*?)(?=\n\s*Flag for HR:|\Z)', text, flags=re.S | re.I)
    flag = re.search(r'Flag for HR:\s*(.*)', text, flags=re.S | re.I)
    flag_text = flag.group(1).strip() if flag else ''
    has_flag = bool(flag_text) and not re.match(r'\W*(none|no flag|nothing|n/a|not applicable|no issues?)\b', flag_text, flags=re.I)
    return {'answer': (ans.group(1) if ans else text).strip(),
            'sections_used': list(dict.fromkeys(re.findall(r'\d+(?:\.\d+)?', sec.group(1)))) if sec else [],
            'flag': flag_text if has_flag else ''}


def numbers_in(text):
    """Numbers in the text, without section references such as 'Section 3.4'."""
    text = re.sub(r'Sections?\s+\d+(?:\.\d+)?(?:\s*(?:,|and|to|-)\s*\d+(?:\.\d+)?)*', ' ', text, flags=re.I)
    return {n.replace(',', '').rstrip('.') for n in re.findall(r'\d[\d,]*(?:\.\d+)?', text)}


# ---------------------------------------------------------------- handbook search
class LexicalIndex:
    """Small keyword search (TF-IDF), used only if the meaning model cannot be loaded."""
    def __init__(self, texts):
        self.tok = lambda t: re.findall(r'[a-z0-9]+', t.lower())
        docs = [self.tok(t) for t in texts]
        df = {}
        for d in docs:
            for w in set(d):
                df[w] = df.get(w, 0) + 1
        self.idf = {w: np.log((1 + len(docs)) / (1 + n)) + 1 for w, n in df.items()}
        self.docs = [self._vec(d) for d in docs]

    def _vec(self, words):
        v = {}
        for w in words:
            v[w] = v.get(w, 0) + self.idf.get(w, 0)
        norm = np.sqrt(sum(x * x for x in v.values())) or 1.0
        return {w: x / norm for w, x in v.items()}

    def scores(self, question):
        q = self._vec(self.tok(question))
        return np.array([sum(x * d.get(w, 0) for w, x in q.items()) for d in self.docs])


class Handbook:
    """Sections, chunks and chunk vectors saved by the notebook, plus the search of Section 5 (C1 design)."""
    def __init__(self, data_dir=DATA_DIR):
        data_dir = Path(data_dir)
        self.config = json.load(open(data_dir / 'config.json'))
        self.sections = json.load(open(data_dir / 'sections.json'))
        self.chunks = json.load(open(data_dir / 'chunks.json'))
        self.vectors = np.load(data_dir / 'vectors.npy').astype('float32')
        self.by_id = {str(s['id']): s for s in self.sections}
        self.lexical = LexicalIndex([c['text'] for c in self.chunks])
        self.k, self.extra = int(self.config.get('k', 8)), int(self.config.get('extra', 3))
        self._embedder, self.search_mode = None, 'meaning'
        if os.environ.get('SKYDESK_SEARCH') == 'keyword':
            self._embedder, self.search_mode = False, 'keyword'

    def _load_embedder(self):
        try:
            from sentence_transformers import SentenceTransformer
            self._embedder = SentenceTransformer(self.config['embedding_model'], device='cpu')
        except Exception:
            self._embedder, self.search_mode = False, 'keyword'

    def embed(self, text):
        """Meaning vector of a question, or None when only keyword search is available."""
        if self._embedder is None:
            self._load_embedder()
        if not self._embedder:
            return None
        return np.asarray(self._embedder.encode([self.config.get('query_prompt', '') + text], normalize_embeddings=True)[0], dtype='float32')

    def search(self, question):
        """k most similar chunks, plus up to `extra` more chunks of the policy that the two best matches belong to."""
        q = self.embed(question)
        scores = self.vectors @ q if q is not None else self.lexical.scores(question)
        order = [int(i) for i in np.argsort(-scores)]
        policy = lambda i: str(self.chunks[i]['sections'][0]).split('.')[0]
        picked = order[:self.k]
        best = {policy(i) for i in order[:2]}
        picked += [i for i in order[self.k:] if policy(i) in best][:self.extra]
        return [self.chunks[i] for i in picked]

    def label(self, sid):
        s = self.by_id.get(str(sid))
        if not s:
            return f'{sid} (not a handbook section)'
        name = s['title'] if s['title'] == s['policy'] else f"{s['policy']} - {s['title']}"
        return f"{sid} {name.rstrip(' :')} (page {s['page']})"

    def fetched_ids(self, chunks):
        return list(dict.fromkeys(str(s) for c in chunks for s in c['sections']))


# ---------------------------------------------------------------- model providers
class RateLimited(Exception):
    def __init__(self, retry_after=60):
        super().__init__('rate limited')
        self.retry_after = retry_after


class Providers:
    """One call interface for the Groq, Gemini and (when reachable) Ollama models of the grid."""
    OUTPUT_CAP = {'qwen/qwen3.8-27b': 900}      # free-plan limit on output tokens per minute

    def __init__(self, models):
        self.models = models
        self._clients = {}

    def available(self):
        ready = []
        for key, m in self.models.items():
            if m['provider'] == 'groq' and get_secret('GROQ_API_KEY'): ready.append(key)
            elif m['provider'] == 'gemini' and get_secret('GEMINI_API_KEY'): ready.append(key)
            elif m['provider'] == 'ollama' and os.environ.get('OLLAMA_HOST'): ready.append(key)
        return ready

    def call(self, key, system, user, temperature=0.3, max_tokens=1024, json_mode=False):
        m = self.models[key]
        return getattr(self, '_' + m['provider'])(m, system, user, temperature, max_tokens, json_mode)

    def _groq(self, m, system, user, temperature, max_tokens, json_mode):
        if 'groq' not in self._clients:
            from groq import Groq
            self._clients['groq'] = Groq(api_key=get_secret('GROQ_API_KEY'), timeout=45)
        kwargs = dict(model=m['id'], temperature=temperature, top_p=0.95,
                      max_completion_tokens=min(max_tokens, self.OUTPUT_CAP.get(m['id'], max_tokens)), **m.get('args', {}))
        if json_mode:
            kwargs['response_format'] = {'type': 'json_object'}
        extra = ''
        for _ in range(3):
            try:
                r = self._clients['groq'].chat.completions.create(
                    messages=[{'role': 'system', 'content': system}, {'role': 'user', 'content': user + extra}], **kwargs)
                return {'text': r.choices[0].message.content or '', 'finish': r.choices[0].finish_reason}
            except Exception as e:
                status = getattr(e, 'status_code', None)
                if status == 429:
                    headers = getattr(getattr(e, 'response', None), 'headers', {}) or {}
                    raise RateLimited(float(headers.get('retry-after', 60)))
                if status == 400 and 'response_format' in kwargs:
                    kwargs.pop('response_format'); continue
                if 'tool_use_failed' in str(e) and not extra:
                    extra = '\n\nYou have no tools. Reply in plain text only.'; continue
                raise

    def _gemini(self, m, system, user, temperature, max_tokens, json_mode):
        if 'gemini' not in self._clients:
            from google import genai
            from google.genai import types
            self._clients['gemini'] = genai.Client(api_key=get_secret('GEMINI_API_KEY'), http_options=types.HttpOptions(timeout=45000))
        from google.genai import types
        config = types.GenerateContentConfig(system_instruction=system, temperature=temperature, max_output_tokens=4000,
                                             thinking_config=types.ThinkingConfig(thinking_level='low'),
                                             response_mime_type='application/json' if json_mode else None)
        try:
            r = self._clients['gemini'].models.generate_content(model=m['id'], contents=user, config=config)
        except Exception as e:
            if getattr(e, 'code', None) == 429:
                raise RateLimited(60)
            raise
        return {'text': r.text or '', 'finish': 'length' if 'MAX_TOKENS' in str(r.candidates[0].finish_reason) else 'stop'}

    def _ollama(self, m, system, user, temperature, max_tokens, json_mode):
        import ollama
        client = ollama.Client(host=os.environ['OLLAMA_HOST'], timeout=90)
        kwargs = dict(model=m['id'], messages=[{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
                      options={'temperature': temperature, 'top_p': 0.95, 'top_k': 40, 'num_predict': max_tokens, 'num_ctx': 8192})
        if m.get('thinking'):
            kwargs['think'] = False
        if json_mode:
            kwargs['format'] = 'json'
        r = client.chat(**kwargs)
        return {'text': r.message.content or '', 'finish': r.done_reason}


# ---------------------------------------------------------------- usage database (limits and a file backup)
class UsageDB:
    """Records every model call, every question and every thumbs up or down.
    Used for the per-minute limit, the admin view and the quality monitoring; a JSON copy is kept as backup."""
    TABLES = {
        'calls': '(ts real, model text, kind text, status text, seconds real, in_chars int, out_chars int)',
        'questions': '(id integer primary key autoincrement, ts real, question text, model text, from_cache int, handover int, '
                     'seconds real, flag int, conflicts int, warnings int, gap int, fallback int, cited int)',
        'feedback': '(ts real, qid int, rating int, comment text)',
    }

    def __init__(self, path=None):
        base = Path(path) if path else Path(os.environ.get('SKYDESK_DB', Path(tempfile.gettempdir()) / 'skydesk_usage.db'))
        self.path, self.backup = base, base.with_suffix('.json')
        self.lock = threading.Lock()
        self.db = sqlite3.connect(str(base), check_same_thread=False)
        for name, columns in self.TABLES.items():
            self.db.execute(f'create table if not exists {name} {columns}')
        empty = not any(self.db.execute(f'select count(*) from {t}').fetchone()[0] for t in self.TABLES)
        if empty and self.backup.exists():
            try:
                saved = json.load(open(self.backup))
                for name, rows in saved.items():
                    if name in self.TABLES and rows:
                        marks = ','.join('?' * len(rows[0]))
                        self.db.executemany(f'insert into {name} values ({marks})', rows)
                self.db.commit()
            except Exception:
                pass

    def _save(self):
        try:
            json.dump({t: self.db.execute(f'select * from {t} order by rowid desc limit 2000').fetchall() for t in self.TABLES}, open(self.backup, 'w'))
        except Exception:
            pass

    def log(self, model, kind, status, seconds, in_chars, out_chars):
        with self.lock:
            self.db.execute('insert into calls values (?,?,?,?,?,?,?)', (time.time(), model, kind, status, round(seconds, 2), in_chars, out_chars))
            self.db.commit()
            self._save()

    def log_question(self, question, model, from_cache, handover, seconds, flag, conflicts, warnings, gap, fallback, cited):
        with self.lock:
            cur = self.db.execute('insert into questions values (null,?,?,?,?,?,?,?,?,?,?,?,?)',
                                  (time.time(), question[:200], model or '', int(bool(from_cache)), int(bool(handover)), round(seconds, 2),
                                   int(bool(flag)), int(conflicts), int(warnings), int(bool(gap)), int(bool(fallback)), int(cited)))
            self.db.commit()
            self._save()
            return cur.lastrowid

    def log_feedback(self, qid, rating, comment=''):
        with self.lock:
            self.db.execute('delete from feedback where qid=?', (qid,))
            self.db.execute('insert into feedback values (?,?,?,?)', (time.time(), qid, int(rating), comment[:300]))
            self.db.commit()
            self._save()

    def calls_last_minute(self, model):
        with self.lock:
            return self.db.execute('select count(*) from calls where model=? and ts>?', (model, time.time() - 60)).fetchone()[0]

    def summary(self):
        with self.lock:
            return self.db.execute("""select model, count(*) calls, sum(status='ok') ok, sum(status!='ok') problems,
                                      round(avg(seconds),2) avg_seconds, sum(in_chars) in_chars, sum(out_chars) out_chars
                                      from calls group by model order by calls desc""").fetchall()

    def kpis(self):
        """Quality and usage figures for the admin page (the monitoring step of the MLOps cycle)."""
        with self.lock:
            q = self.db.execute('select seconds, from_cache, handover, flag, conflicts, warnings, gap, fallback from questions').fetchall()
            fb = self.db.execute('select rating from feedback').fetchall()
        n = len(q)
        share = lambda i, test=bool: round(sum(1 for r in q if test(r[i])) / n, 3) if n else 0.0
        secs = sorted(r[0] for r in q if not r[1])
        return {'questions': n, 'answered_from_earlier': share(1), 'handover': share(2), 'flag_for_hr': share(3), 'conflict_shown': share(4),
                'figure_or_citation_warning': share(5), 'gap_noted': share(6), 'fallback_only': share(7),
                'median_seconds': secs[len(secs) // 2] if secs else 0.0,
                'feedback_count': len(fb), 'helpful_share': round(sum(1 for r in fb if r[0] == 1) / len(fb), 3) if fb else None}

    def recent_questions(self, n=20, only_unhelpful=False):
        where = 'where f.rating=0' if only_unhelpful else ''
        with self.lock:
            return self.db.execute(f"""select datetime(q.ts,'unixepoch'), q.question, q.model, q.flag, q.conflicts, q.warnings, f.rating
                                       from questions q left join feedback f on f.qid=q.id {where} order by q.id desc limit ?""", (n,)).fetchall()


# ---------------------------------------------------------------- AI Model Grid
class AllModelsFailed(Exception):
    pass


class ModelGrid:
    """Tries the models in order of their scores. A model that is rate limited, at its own limit or failing rests for a while
    and the same request goes to the next model (handover). The application, not the model, holds the request."""
    def __init__(self, providers, order, db, limits=None):
        self.providers, self.order, self.db = providers, order, db
        self.limits = limits or {}
        self.resting = {}                               # model -> time when it may be used again

    def status(self):
        ready = set(self.providers.available())
        now = time.time()
        rows = []
        for m in self.order:
            if m not in ready:
                state = 'not connected'
            elif self.resting.get(m, 0) > now:
                state = f'resting {int(self.resting[m] - now)} s'
            else:
                state = 'ready'
            rows.append((m, state))
        return rows

    def ask(self, system, user, temperature=0.3, max_tokens=1024, json_mode=False, prefer=None, kind='answer', budget_s=75, notify=None):
        start, tried = time.time(), []
        ready = set(self.providers.available())
        candidates = ([prefer] if prefer else []) + [m for m in self.order if m != prefer]
        for m in candidates:
            if m not in ready:
                continue
            if self.resting.get(m, 0) > time.time():
                tried.append((m, 'resting')); continue
            cap = self.limits.get(m, {}).get('calls_per_minute')
            if cap and self.db.calls_last_minute(m) >= cap:
                tried.append((m, 'at its per-minute limit')); continue
            if time.time() - start > budget_s:
                break
            notify and notify(m, 'start')
            t0 = time.time()
            try:
                r = self.providers.call(m, system, user, temperature, max_tokens, json_mode)
                if not r['text'].strip():
                    raise RuntimeError('empty answer')
                self.db.log(m, kind, 'ok', time.time() - t0, len(system) + len(user), len(r['text']))
                return {**r, 'model': m, 'seconds': round(time.time() - t0, 2), 'tried': tried, 'handover': bool(tried)}
            except RateLimited as e:
                self.resting[m] = time.time() + min(e.retry_after, 300)
                self.db.log(m, kind, 'rate_limited', time.time() - t0, len(system) + len(user), 0)
                tried.append((m, 'rate limited'))
                notify and notify(m, 'rate limited')
            except Exception as e:
                self.resting[m] = time.time() + 30
                self.db.log(m, kind, type(e).__name__, time.time() - t0, len(system) + len(user), 0)
                tried.append((m, type(e).__name__))
                notify and notify(m, 'failed')
        raise AllModelsFailed(tried)


# ---------------------------------------------------------------- assistant features (Section 7)
FOLLOWUP_RULES = """Decide whether the employee's latest message continues the conversation or starts a new question.
A follow-up depends on the earlier messages: it points back to them or adds a detail (such as a situation like probation) to the same topic. A new question has its own subject and can be understood without the conversation, even when it is about HR in general.
Reply only with JSON: {"follow_up": true or false, "question": "..."}.
If follow_up is true, "question" is the latest message written as one complete question that keeps the details from earlier messages that matter (leave type, status such as probation, topic).
If follow_up is false, "question" is the latest message exactly as written. Never replace a word of a new question with a topic from the conversation."""

RADAR_RULES = """You compare handbook sections for conflicts. A conflict is the same rule (for example a notice period or a time limit) stated with different values in different sections.
Reply only with JSON: {"conflicts": [{"topic": "...", "section_a": "3.7", "quote_a": "short phrase copied word for word", "section_b": "7", "quote_b": "short phrase copied word for word"}]}.
Give the section number only (for example 3.7), and keep each quotation short (one clause that contains the number or time limit), copied exactly from that section.
If there is no conflict, reply {"conflicts": []}."""

ENOUGH_RULES = """Decide whether the handbook sections below contain what is needed to answer the question.
Reply only with JSON: {"enough": true or false, "missing": "what is missing, or empty"}."""

CONDITIONS = ['probation', 'emergency', 'planned', 'sudden', 'part-time', 'full-time', 'contract', 'international']
conditions_of = lambda q: frozenset(w for w in CONDITIONS if w in q.lower())

INJECTION = re.compile(r'(ignore|disregard|forget)\b.{0,40}\b(rules|instructions|handbook|prompt)|system prompt|reveal your (prompt|instructions)', re.I | re.S)


def check_input(message, max_chars=600):
    """Returns (ok, text). Empty and very long messages are refused; a request to ignore the rules is allowed through but noted."""
    message = (message or '').strip()
    if not message:
        return False, 'Please type a question.'
    if len(message) > max_chars:
        return False, f'Please keep the question under {max_chars} characters.'
    return True, ''


SMALL_TALK = [
    (re.compile(r"^(hi+|hello|hey|hiya|namaste|good (morning|afternoon|evening))\b[\s!.,]*(skydesk|there|team|assistant)?[\s!.]*$", re.I),
     "Hello! I am SkyDesk, the HR policy assistant for Flykite Airlines. I answer from the HR Policy Handbook and show you where each answer comes from. What would you like to know?"),
    (re.compile(r"^(thanks?|thank you|thx|ty|many thanks|great,? thanks?|ok(ay)?,? thanks?)\b[\s!.]*(a lot|so much)?[\s!.]*$", re.I),
     "You are welcome! If anything else comes up, just ask."),
    (re.compile(r"^(bye|goodbye|see you|that is all|that's all|nothing else|no,? thanks)\b[\s!.]*$", re.I),
     "Take care! I am here whenever you have another HR policy question."),
    (re.compile(r"^(help|what can you do|who are you|what is this|how does this work)\??[\s!.]*$", re.I),
     "I can answer questions about Flykite Airlines HR policies, such as leave, probation, notice periods and reporting concerns. "
     "I search the handbook, write the answer, and list the sections I used. When two parts of the handbook disagree, or the handbook does not cover your question, I will tell you. "
     "Pick a topic below or type your own question."),
]

CLARIFY = ("I want to get this right. Could you tell me a little more about what you need to know? "
           "For example, which situation you are in, or what you would like to do. You can also pick one of these topics.")

CONDITION_CHIPS = {
    'probation': ('If I am on probation', 'What changes if I am still on probation?'),
    'emergency': ('If it is an emergency', 'What if it is an emergency and I cannot give notice in advance?'),
    'planned': ('If it is planned', 'What if the leave is planned in advance?'),
    'part-time': ('If I work part-time', 'Does this change if I work part-time?'),
    'contract': ('If I am on a contract', 'Does this apply to employees on a contract?'),
    'international': ('For international staff', 'Does this apply to international employees?'),
}


def small_talk(message):
    """A friendly fixed reply for greetings, thanks and similar messages, or None. No model is called."""
    text = (message or '').strip()
    for pattern, reply in SMALL_TALK:
        if pattern.match(text):
            return reply
    return None


def needs_more(message):
    """True for a one or two word message such as 'leave' at the start of a conversation: the assistant asks what is meant."""
    return len(re.findall(r"[A-Za-z0-9']+", message or '')) <= 2


def data_manifest(data_dir=DATA_DIR):
    """Fingerprint of the data files (SHA-256, sizes, counts). The release pipeline compares it with data/MANIFEST.json."""
    import hashlib
    data_dir = Path(data_dir)
    files = {}
    for name in ('config.json', 'sections.json', 'chunks.json', 'vectors.npy'):
        raw = (data_dir / name).read_bytes()
        files[name] = {'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}
    cfg = json.load(open(data_dir / 'config.json'))
    vectors = np.load(data_dir / 'vectors.npy', mmap_mode='r')
    return {'files': files, 'sections': len(json.load(open(data_dir / 'sections.json'))), 'chunks': len(json.load(open(data_dir / 'chunks.json'))),
            'vector_rows': int(vectors.shape[0]), 'vector_dim': int(vectors.shape[1]),
            'combination': cfg.get('combination'), 'embedding_model': cfg.get('embedding_model'), 'temperature': cfg.get('temperature')}


def verify_manifest(data_dir=DATA_DIR):
    """(ok, problems): the data files match the manifest that was written when the data was approved."""
    data_dir = Path(data_dir)
    try:
        saved = json.load(open(data_dir / 'MANIFEST.json'))
    except FileNotFoundError:
        return False, ['MANIFEST.json is missing: run scripts/manifest.py make']
    now, problems = data_manifest(data_dir), []
    for name, info in now['files'].items():
        if saved.get('files', {}).get(name, {}).get('sha256') != info['sha256']:
            problems.append(f'{name} changed since the manifest was written')
    if now['chunks'] != now['vector_rows']:
        problems.append(f"chunks ({now['chunks']}) and vectors ({now['vector_rows']}) do not match")
    return not problems, problems


def app_info(root=None):
    """Release facts shown on the admin page."""
    root = Path(root) if root else Path(__file__).parent
    try:
        version = (root / 'VERSION').read_text().strip()
    except OSError:
        version = 'unknown'
    try:
        manifest = json.load(open(root / 'data' / 'MANIFEST.json'))
    except (OSError, ValueError):
        manifest = {}
    return {'version': version, 'data_created': manifest.get('created', ''), 'data_id': manifest.get('data_id', '')}


class SemanticCache:
    """Reuses an answer when a new question means the same thing. Questions with different conditions never match, and a match is
    accepted only when the new question fetches (nearly) the same handbook sections as the earlier one."""
    MIN_SECTION_OVERLAP = 0.6

    def __init__(self, handbook, threshold=0.87):
        self.hb, self.threshold, self.items = handbook, threshold, []

    def same_sections(self, question, result):
        """True when the handbook sections fetched for the question agree with those of the stored answer."""
        old = set(str(s) for s in result.get('fetched', []))
        if not old:
            return True
        new = self.hb.fetched_ids(self.hb.search(question))
        if not new or new[0] not in old:
            return False
        return len(old & set(new)) / len(old | set(new)) >= self.MIN_SECTION_OVERLAP

    def lookup(self, question):
        v = self.hb.embed(question)
        if v is None or not self.items:
            norm = clean_text(question)
            for it in self.items:
                if it['norm'] == norm:
                    return it['result'], 1.0
            return None, 0.0
        conds = conditions_of(question)
        best, best_sim = None, 0.0
        for it in self.items:
            if it['vec'] is None or it['conds'] != conds:
                continue
            s = float(it['vec'] @ v)
            if s > best_sim:
                best, best_sim = it, s
        if best and best_sim >= self.threshold and self.same_sections(question, best['result']):
            return best['result'], best_sim
        return None, best_sim

    def store(self, question, result):
        self.items.append({'norm': clean_text(question), 'vec': self.hb.embed(question), 'conds': conditions_of(question), 'result': result})


def locate_quote(handbook, quote, cited_id, fetched_ids):
    """The section in which a quotation appears: the cited section first, then the other fetched sections."""
    q = clean_text(quote)
    if len(q) < 15:
        return None
    for sid in [cited_id] + [s for s in fetched_ids if s != cited_id]:
        if q in clean_text(handbook.by_id.get(sid, {}).get('text', '')):
            return sid
    return None


# ---------------------------------------------------------------- the assistant
class SkyDesk:
    def __init__(self, handbook=None, providers=None, db=None):
        self.hb = handbook or Handbook()
        cfg = self.hb.config
        self.cfg = cfg
        self.providers = providers or Providers(cfg['models'])
        self.db = db or UsageDB()
        self.grid = ModelGrid(self.providers, cfg['grid_order'], self.db, cfg.get('limits'))
        self.cache = SemanticCache(self.hb, cfg.get('cache_threshold', 0.87))

    # -- follow-up questions (7.2)
    def standalone_question(self, history, message, prefer=None):
        """A follow-up is rewritten as a complete question; a new question stays as typed."""
        if not history:
            return message
        recent = '\n'.join(f'{who}: {text}' for who, text in history[-6:])
        r = self.grid.ask(FOLLOWUP_RULES, f'CONVERSATION:\n{recent}\n\nLATEST MESSAGE: {message}', temperature=0.0, max_tokens=200,
                          json_mode=True, prefer=prefer, kind='rewrite')
        try:
            verdict = json.loads(r['text'])
        except (json.JSONDecodeError, TypeError):
            return message
        question = str(verdict.get('question', '')).strip() if isinstance(verdict, dict) else ''
        return question if verdict.get('follow_up') is True and question else message

    # -- conflict radar (7.4)
    def conflict_radar(self, question, chunks, prefer=None):
        fetched = self.hb.fetched_ids(chunks)
        r = self.grid.ask(RADAR_RULES, f"QUESTION: {question}\n\nSECTIONS:\n" + '\n\n'.join(c['text'] for c in chunks),
                          temperature=0.0, max_tokens=700, json_mode=True, prefer=prefer, kind='radar')
        try:
            found = json.loads(r['text']).get('conflicts', [])
        except (json.JSONDecodeError, AttributeError):
            found = []
        verified = []
        for x in found:
            try:
                a = locate_quote(self.hb, x['quote_a'], section_number(x['section_a']), fetched)
                b = locate_quote(self.hb, x['quote_b'], section_number(x['section_b']), fetched)
            except (KeyError, TypeError):
                a = b = None
            if a and b and a != b:
                verified.append({**x, 'section_a': a, 'section_b': b})
        return verified

    # -- sufficiency check (7.1), optional
    def sections_enough(self, question, chunks, prefer=None):
        r = self.grid.ask(ENOUGH_RULES, f"QUESTION: {question}\n\nSECTIONS:\n" + '\n\n'.join(c['text'] for c in chunks),
                          temperature=0.0, max_tokens=200, json_mode=True, prefer=prefer, kind='sufficiency')
        try:
            j = json.loads(r['text'])
            return bool(j.get('enough', True)), str(j.get('missing', '')).strip()
        except (json.JSONDecodeError, AttributeError):
            return True, ''

    # -- number and citation checks (7.5)
    def check_answer(self, parsed, chunks):
        fetched = self.hb.fetched_ids(chunks)
        support = ' '.join(self.hb.by_id[s]['text'] for s in fetched if s in self.hb.by_id).replace(',', '')
        warnings = []
        bad = sorted(n for n in numbers_in(parsed['answer']) if not re.search(rf'(?<![\d.]){re.escape(n)}(?![\d])', support))
        if bad:
            warnings.append('I could not find these figures in the handbook sections I searched: ' + ', '.join(bad) + '. Please check them in the sources below.')
        wrong = [s for s in parsed['sections_used'] if s not in fetched]
        if wrong:
            warnings.append('The answer refers to section ' + ', '.join(wrong) + ', which I did not search. Please check that section in the handbook.')
        return warnings

    # -- one full question
    def _answer(self, message, history=None, options=None, progress=None):
        o = {'model': None, 'followup': True, 'cache': True, 'radar': True, 'checks': True, 'sufficiency': False, **(options or {})}
        say = (lambda text, step='info': progress(text, step)) if progress else (lambda text, step='info': None)
        t0 = time.time()
        ok, problem = check_input(message)
        if not ok:
            return {'ok': False, 'message': problem}
        out = {'ok': True, 'question': message, 'notes': []}
        if INJECTION.search(message):
            out['notes'].append('Your message asks the assistant to ignore its rules. It answers only from the handbook.')
        prefer = o['model'] or None
        try:
            say('Reading your question', 'read')
            standalone = self.standalone_question(history, message, prefer) if (o['followup'] and history) else message
            out['standalone'] = standalone
            if standalone != message:
                say(f'Understood as: {standalone}', 'rewrite')
            if o['cache']:
                hit, sim = self.cache.lookup(standalone)
                if hit is not None:
                    say('Found an earlier answer to a question with the same meaning', 'cache')
                    out.update({**hit, 'from_cache': True, 'similarity': round(sim, 3), 'seconds': round(time.time() - t0, 2)})
                    out['notes'] = out['notes'] + ['This answer was reused from an earlier question with the same meaning.']
                    return out
            say('Searching the handbook ' + ('by meaning' if self.hb.search_mode == 'meaning' else 'by keywords'), 'search')
            chunks = self.hb.search(standalone)
            fetched = self.hb.fetched_ids(chunks)
            say(f'Found {len(fetched)} handbook sections. Most relevant: ' + '; '.join(self.hb.label(x) for x in fetched[:3]), 'found')
            system = self.cfg['rag_rules'] + '\n\nHANDBOOK SECTIONS:\n' + '\n\n'.join(c['text'] for c in chunks)
            def on_model(model, event):
                if event == 'start':
                    say(f'Asking {model} to write the answer', 'write')
                else:
                    say(f'{model} is busy right now ({event}). Passing your question to the next model', 'handover')
            r = self.grid.ask(system, standalone, temperature=self.cfg.get('temperature', 0.3), max_tokens=1024, prefer=prefer, notify=on_model)
            parsed = parse_answer(r['text'])
            out.update({'raw': r['text'], **parsed, 'model': r['model'], 'handover': r['handover'], 'tried': r['tried'],
                        'fetched': fetched, 'from_cache': False, 'conflicts': [], 'warnings': [], 'gap': '',
                        'ran': {'checks': bool(o['checks']), 'radar': bool(o['radar']), 'sufficiency': bool(o['sufficiency'])}})
            if o['sufficiency']:
                say('Checking that the sections are enough to answer', 'sufficiency')
                enough, missing = self.sections_enough(standalone, chunks, prefer)
                if not enough:
                    out['gap'] = missing or 'The sections found may not cover this question.'
            if o['checks']:
                say('Checking the figures and citations against the handbook', 'checks')
                out['warnings'] = self.check_answer(parsed, chunks)
            if o['radar']:
                say('Checking the sections for conflicting rules', 'radar')
                try:
                    out['conflicts'] = self.conflict_radar(standalone, chunks, prefer)
                except AllModelsFailed:
                    out['notes'].append('The conflict check could not run just now.')
            out['seconds'] = round(time.time() - t0, 2)
            if o['cache'] and not out['conflicts']:
                self.cache.store(standalone, {k: out[k] for k in ('raw', 'answer', 'sections_used', 'flag', 'model', 'handover', 'tried', 'fetched', 'conflicts', 'warnings', 'gap', 'ran') if k in out})
            return out
        except AllModelsFailed as e:
            chunks = chunks if 'chunks' in locals() else self.hb.search(message)
            out.update({'raw': '', 'answer': 'A written answer is not available just now. The most relevant handbook text is shown below; please contact HR for anything urgent.',
                        'sections_used': [], 'flag': '', 'model': None, 'handover': False, 'tried': e.args[0], 'fetched': self.hb.fetched_ids(chunks),
                        'from_cache': False, 'conflicts': [], 'warnings': [], 'gap': '', 'fallback': True, 'seconds': round(time.time() - t0, 2)})
            return out

    # -- follow-up chips: what the employee may want to ask next
    def suggestions(self, out):
        chips, question = [], out.get('question', '').lower()
        cited = [str(x) for x in out.get('sections_used', [])]
        context = (out.get('answer', '') + ' ' + ' '.join(self.hb.by_id.get(x, {}).get('text', '') for x in cited)).lower()
        for word, (label, text) in CONDITION_CHIPS.items():
            if word in context and word not in question:
                chips.append({'label': label, 'question': text})
        seen = {self.hb.by_id[x]['policy'] for x in cited if x in self.hb.by_id}
        for sid in out.get('fetched', []):
            s = self.hb.by_id.get(sid)
            if s and s['policy'] not in seen and sid not in cited:
                seen.add(s['policy'])
                chips.append({'label': f"About: {s['title']}"[:46], 'question': f"What does the handbook say about {s['title'].lower().rstrip(' :')}?"})
        if len(out.get('answer', '')) > 200:
            chips.append({'label': 'Explain it step by step', 'question': 'Explain this step by step, in simple words.'})
        return chips[:4]

    # -- one message from the employee
    def ask(self, message, history=None, options=None, progress=None):
        ok, problem = check_input(message)
        if not ok:
            return {'ok': False, 'message': problem}
        reply = small_talk(message)
        if reply:
            return {'ok': True, 'kind': 'chat', 'question': message, 'answer': reply, 'notes': [], 'suggestions': []}
        if not history and needs_more(message):
            return {'ok': True, 'kind': 'clarify', 'question': message, 'answer': CLARIFY, 'notes': [], 'suggestions': []}
        out = self._answer(message, history, options, progress)
        out['kind'] = 'answer'
        out['suggestions'] = self.suggestions(out)
        out['qid'] = self.db.log_question(message, out.get('model'), out.get('from_cache'), out.get('handover'), out.get('seconds', 0),
                                          out.get('flag'), len(out.get('conflicts', [])), len(out.get('warnings', [])), out.get('gap'),
                                          out.get('fallback'), len(out.get('sections_used', [])))
        return out
