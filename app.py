"""FlyKite SkyDesk: HR policy assistant for Flykite Airlines employees (private academic project)."""
import hmac

import pandas as pd
import streamlit as st

import skydesk_core as core
import ui

st.set_page_config(page_title='FlyKite SkyDesk', page_icon=str(ui.ICON), layout='wide')
st.logo(str(ui.LOGO), icon_image=str(ui.ICON), size='large')
ui.inject_style()


# ------------------------------------------------------------------ private access
def password_gate():
    """Optional password. Set APP_PASSWORD in the app secrets; without it the app relies on Streamlit's viewer list."""
    expected = core.get_secret('APP_PASSWORD')
    if not expected or st.session_state.get('authed'):
        return
    ui.hero()
    st.subheader('Welcome. Please sign in to continue.')
    st.caption('This assistant is private. Enter the password that you were given.')
    typed = st.text_input('Password', type='password')
    if typed and hmac.compare_digest(typed, str(expected)):
        st.session_state['authed'] = True
        st.rerun()
    elif typed:
        st.error('That password is not correct. Please try again.')
    st.stop()


@st.cache_resource(show_spinner='Getting SkyDesk ready: loading the handbook and the search model. The first start takes about a minute.')
def get_engine():
    return core.SkyDesk()


@st.cache_data(show_spinner=False)
def data_check():
    return core.verify_manifest()


password_gate()
try:
    engine = get_engine()
except FileNotFoundError as e:
    st.error(f'The data folder is incomplete: {e}. Copy the files written by Section 8 of the notebook into the data folder.')
    st.stop()

st.session_state.setdefault('messages', [])      # each item: {'role': 'user'|'assistant', 'text': str, 'result': dict|None}


def pick(question, fresh=False):
    st.session_state['pending'] = question
    st.session_state['fresh'] = fresh


def save_feedback(idx, qid):
    rating = st.session_state.get(f'fb{idx}')
    if rating is not None:
        engine.db.log_feedback(qid, rating)


# ------------------------------------------------------------------ sidebar
with st.sidebar:
    page = st.radio('Go to', ['💬 Ask SkyDesk', '🛠️ Admin'], label_visibility='collapsed', horizontal=True)
    with st.expander('How SkyDesk answers', icon=':material/help:'):
        st.markdown('1. **Understands** your question, including follow-ups\n2. **Searches** the HR Policy Handbook\n'
                    '3. **Writes** the answer and lists the sections used\n4. **Checks** figures, citations and conflicting rules')
    grid = engine.grid.status()
    ready = sum(1 for _, s in grid if s == 'ready')
    st.markdown(f'**🧠 AI Model Grid** · {ready} of {len(grid)} models ready')
    for m, state in grid:
        dot = '🟢' if state == 'ready' else '⚪' if state == 'not connected' else '🟡'
        st.caption(f'{dot} {m} · ' + ('not connected here' if state == 'not connected' else state))
    with st.expander('Settings', icon=':material/tune:'):
        choice = st.selectbox('Model', ['Auto (best available first)'] + [m for m, _ in grid], help='Auto tries the models in the order of their notebook scores and hands over when one is busy.')
        opt_followup = st.toggle('Understand follow-up questions', True, help='Lets you ask short follow-ups such as "and on probation?".')
        opt_cache = st.toggle('Reuse answers with the same meaning', True, help='Faster, and uses fewer model calls.')
        opt_radar = st.toggle('Check for conflicting rules', True, help='Tells you when two handbook sections disagree.')
        opt_checks = st.toggle('Check figures and citations', True, help='Warns when a number or a section in the answer is not in the handbook text.')
        opt_suff = st.toggle('Check the sections are enough', False, help='One extra model call per question.')
    if st.button('New conversation', icon=':material/add_comment:', use_container_width=True):
        st.session_state.messages = []
        st.rerun()
    if st.session_state.messages:
        st.download_button('Download this conversation', ui.transcript(st.session_state.messages, engine), file_name='skydesk-conversation.md',
                           icon=':material/download:', use_container_width=True)
    st.markdown('<div class="sd-foot">Private academic project. Answers come only from the Flykite Airlines HR Policy Handbook and do not replace advice from HR.</div>',
                unsafe_allow_html=True)

options = {'model': None if choice.startswith('Auto') else choice, 'followup': opt_followup, 'cache': opt_cache,
           'radar': opt_radar, 'checks': opt_checks, 'sufficiency': opt_suff}

# ------------------------------------------------------------------ pages
def ask_page():
    ui.hero()
    msgs = st.session_state.messages
    typed = st.chat_input('Ask your own question, for example: How many days of notice do I need for planned leave?')
    question = st.session_state.pop('pending', None) or typed
    fresh = st.session_state.pop('fresh', False)
    if not msgs and not question:
        with st.chat_message('assistant', avatar=str(ui.ICON)):
            st.markdown('**Hello! I am SkyDesk.** I can help with Flykite Airlines HR policies such as leave, probation, notice periods and raising concerns. '
                        'Choose a topic below, or type your own question in the box at the bottom of the page.')
        ui.topic_cards(pick)
        st.caption('💡 Tip: mention your situation, for example "I am on probation", to get a more precise answer.')
    for i, m in enumerate(msgs):
        with st.chat_message(m['role'], avatar=str(ui.ICON) if m['role'] == 'assistant' else ':material/person:'):
            if m['role'] == 'user':
                st.markdown(m['text'])
            else:
                ui.render_answer(engine, m['result'], i, on_fresh=lambda q: pick(q, True), on_feedback=save_feedback)
    last = msgs[-1]['result'] if msgs and msgs[-1]['role'] == 'assistant' else None
    if question:
        last = None                                # no cards or chips while a new question is being answered
    if last and last.get('kind') in ('chat', 'clarify'):
        ui.topic_cards(pick, key=f"tc{len(msgs)}")
    elif last:
        ui.suggestion_chips(last.get('suggestions', []), pick, len(msgs))

    if not question:
        return
    history = [('Employee', m['text']) if m['role'] == 'user' else ('Assistant', (m['result'] or {}).get('answer', '')) for m in msgs]
    msgs.append({'role': 'user', 'text': question, 'result': None})
    with st.chat_message('user', avatar=':material/person:'):
        st.markdown(question)
    with st.chat_message('assistant', avatar=str(ui.ICON)):
        status = st.status('SkyDesk is working on your question', expanded=True)

        steps = []

        def on_step(text, step='info'):
            steps.append(f"{ui.STEP_ICONS.get(step, '•')} {text}")
            status.write(steps[-1])

        result = engine.ask(question, history, {**options, 'cache': options['cache'] and not fresh}, progress=on_step)
        result['steps'] = steps
        status.update(label='Done. Here is your answer' if result.get('ok', True) else 'I need a different message', state='complete', expanded=False)
        ui.render_answer(engine, result, len(msgs), stream=True, on_fresh=lambda q: pick(q, True), on_feedback=save_feedback)
    msgs.append({'role': 'assistant', 'text': result.get('answer', result.get('message', '')), 'result': result})
    st.rerun()          # show the follow-up suggestions and the topic cards under the new answer


def admin_page():
    ui.hero()
    st.subheader('Release and data')
    info, cfg = core.app_info(), engine.cfg
    ok, problems = data_check()
    a, b, c, d = st.columns(4)
    a.metric('App version', info['version'])
    b.metric('Data check', 'Matches' if ok else 'Differs', help='; '.join(problems) if problems else 'The data files are the ones that were approved.')
    c.metric('Selected combination', cfg.get('combination', ''))
    d.metric('Search mode', engine.hb.search_mode)
    st.caption(f"{cfg.get('combination_description', '')}. Sections: {len(engine.hb.sections)}, chunks: {len(engine.hb.chunks)}, "
               f"fetched per question: {engine.hb.k} plus up to {engine.hb.extra} neighbours. Data created: {info['data_created'] or 'not recorded'}.")
    st.subheader('Quality monitoring (this running copy)')
    k = engine.db.kpis()
    pct = lambda v: 'n/a' if v is None else f'{round(v * 100)}%'
    cols = st.columns(5)
    for col, (label, val) in zip(cols * 2, [('Questions', k['questions']), ('Earlier answers reused', pct(k['answered_from_earlier'])),
                                           ('Handed over to another model', pct(k['handover'])), ('Flag for HR', pct(k['flag_for_hr'])),
                                           ('Conflict shown', pct(k['conflict_shown'])), ('Figure or citation warning', pct(k['figure_or_citation_warning'])),
                                           ('Only handbook text (no model)', pct(k['fallback_only'])), ('Median seconds', k['median_seconds']),
                                           ('Feedback received', k['feedback_count']), ('Found helpful', pct(k['helpful_share']))]):
        col.metric(label, val)
    st.subheader('AI Model Grid')
    st.dataframe(pd.DataFrame(cfg.get('grid_scores', []) or [{'model': m} for m in cfg['grid_order']]), hide_index=True)
    rows = engine.db.summary()
    if rows:
        calls = pd.DataFrame(rows, columns=['model', 'calls', 'ok', 'problems', 'average seconds', 'characters in', 'characters out'])
        st.dataframe(calls, hide_index=True)
        st.bar_chart(calls.set_index('model')[['ok', 'problems']], height=220)
    st.subheader('Recent questions and feedback')
    only_bad = st.toggle('Show only answers marked not helpful', False)
    recent = engine.db.recent_questions(20, only_bad)
    st.dataframe(pd.DataFrame(recent, columns=['time (UTC)', 'question', 'model', 'flag', 'conflicts', 'warnings', 'rating (1 = helpful)']), hide_index=True)
    st.caption('Questions are kept in the running app only, shortened to 200 characters, to review answers marked not helpful.')


(ask_page if page.endswith('Ask SkyDesk') else admin_page)()
