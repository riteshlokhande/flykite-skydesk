"""FlyKite SkyDesk page components: logo, styles, topic cards, messages for the employee, sources and feedback."""
import base64
import html
import time
from pathlib import Path

import streamlit as st

ASSETS = Path(__file__).parent / 'assets'
ICON, LOGO = ASSETS / 'icon.svg', ASSETS / 'logo.svg'
esc = html.escape

TOPICS = [
    {'emoji': '🕊️', 'icon': ':material/family_restroom:', 'title': 'Bereavement leave', 'hint': 'Time off and who to tell after a death in the family',
     'question': 'There has been a demise in my family last night, and I need to attend the last rites. How should I inform the office, and will I be granted leave?'},
    {'emoji': '🕒', 'icon': ':material/hourglass_top:', 'title': 'Probation and benefits', 'hint': 'What changes for your benefits if probation is extended',
     'question': 'What are the effects on the benefits I receive if my probation is extended?'},
    {'emoji': '🛡️', 'icon': ':material/health_and_safety:', 'title': 'Raising a concern', 'hint': 'What to do if you notice harassment at work',
     'question': 'What should I do if I notice suspected harassment with my female colleague?'},
    {'emoji': '📅', 'icon': ':material/event_upcoming:', 'title': 'Notice for planned leave', 'hint': 'How far ahead you need to ask',
     'question': 'How much advance notice must I give before taking planned leave?'},
]

STEP_ICONS = {'read': '👀', 'rewrite': '💡', 'search': '🔎', 'found': '📚', 'write': '✍️', 'handover': '🔁', 'cache': '⚡',
              'checks': '✅', 'radar': '⚖️', 'sufficiency': '🧮', 'info': '•'}

CSS = """
<style>
.sd-hero {border-radius: 18px; padding: 22px 28px; margin: 0 0 18px 0; display:flex; gap:20px; align-items:center;
          background-size: cover; background-position: center; color: #fff;}
.sd-hero img {width: 74px; height: 74px; border-radius: 18px; box-shadow: 0 4px 14px rgba(0,0,0,.25);}
.sd-hero-t {font-size: 1.9rem; font-weight: 700; line-height: 1.15;}
.sd-hero-s {font-size: 1.02rem; opacity: .95; margin-top: 4px; max-width: 520px;}
.sd-callout {border-left: 6px solid #888; border-radius: 10px; padding: 12px 16px; margin: 10px 0; background: #f4f6f8;}
.sd-ct {font-weight: 700; font-size: 1.03rem; margin-bottom: 4px;}
.sd-cb {font-size: .96rem; line-height: 1.45;}
.sd-hr {border-color: #E8A400; background: #FFF8E1;}
.sd-gap {border-color: #2A8AD0; background: #EAF4FC;}
.sd-conflict {border-color: #C62828; background: #FDECEA;}
.sd-warn {border-color: #E8590C; background: #FFF1E6;}
.sd-ok {border-color: #2E7D32; background: #EAF6EC;}
.sd-quotes {display: flex; gap: 12px; margin: 8px 0; flex-wrap: wrap;}
.sd-q {flex: 1 1 260px; background: #fff; border: 1px solid #e3b4b0; border-radius: 8px; padding: 10px 12px; font-size: .93rem;}
.sd-qh {font-size: .8rem; font-weight: 700; color: #8e2a22; margin-bottom: 4px;}
.sd-chips {display: flex; gap: 8px; flex-wrap: wrap; margin: 8px 0 2px 0;}
.sd-chip {border-radius: 999px; padding: 3px 11px; font-size: .8rem; background: #eef2f6; color: #0B2A4A; border: 1px solid #d5dde5;}
.sd-chip.ok {background: #EAF6EC; border-color: #bfe0c3;}
.sd-chip.warn {background: #FFF1E6; border-color: #f4c7a5;}
.sd-chip.hr {background: #FFF8E1; border-color: #f0d68a;}
.sd-chip.bad {background: #FDECEA; border-color: #e8b4b0;}
.sd-chip.info {background: #EAF4FC; border-color: #b8d9f0;}
.sd-ref {font-size: .82rem; color: #5b6b7b;}
.sd-foot {font-size: .78rem; color: #5b6b7b; margin-top: 18px;}
</style>
"""


def inject_style():
    st.markdown(CSS, unsafe_allow_html=True)


def _b64(path):
    return base64.b64encode(Path(path).read_bytes()).decode()


def hero():
    bg, icon = _b64(ASSETS / 'hero.svg'), _b64(ICON)
    st.markdown(
        f'<div class="sd-hero" style="background-image:url(data:image/svg+xml;base64,{bg})">'
        f'<img src="data:image/svg+xml;base64,{icon}" alt="FlyKite SkyDesk logo">'
        '<div><div class="sd-hero-t">FlyKite SkyDesk</div>'
        '<div class="sd-hero-s">Your Flykite Airlines HR policy assistant. Ask in your own words and see exactly where every answer comes from.</div></div></div>',
        unsafe_allow_html=True)


def callout(kind, emoji, title, body_html):
    st.markdown(f'<div class="sd-callout sd-{kind}"><div class="sd-ct">{emoji} {esc(title)}</div><div class="sd-cb">{body_html}</div></div>', unsafe_allow_html=True)


def chips(items):
    """items: list of (kind, text)."""
    st.markdown('<div class="sd-chips">' + ''.join(f'<span class="sd-chip {k}">{esc(t)}</span>' for k, t in items) + '</div>', unsafe_allow_html=True)


# ---------------------------------------------------------------- messages for the employee
def show_flag(flag):
    callout('hr', '🚩', 'Please confirm this with HR',
            f'<b>Why:</b> {esc(flag)}<br><b>What to do:</b> check with your HR representative before you act on this answer.')


def show_gap(gap):
    callout('gap', 'ℹ️', 'The handbook may not fully cover this', f'{esc(gap)}<br><b>What to do:</b> ask HR what applies in your case.')


def show_conflict(engine, c):
    qa = f'<div class="sd-q"><div class="sd-qh">{esc(engine.hb.label(c["section_a"]))} says</div>“{esc(c["quote_a"])}”</div>'
    qb = f'<div class="sd-q"><div class="sd-qh">{esc(engine.hb.label(c["section_b"]))} says</div>“{esc(c["quote_b"])}”</div>'
    callout('conflict', '⚖️', 'Two parts of the handbook disagree',
            f'<b>Topic:</b> {esc(c["topic"])}<div class="sd-quotes">{qa}{qb}</div>'
            '<b>What this means for you:</b> the handbook does not say which rule wins. Please ask HR which one applies to you before you act.')


def show_warnings(warnings):
    if warnings:
        callout('warn', '🔍', 'Please double-check', '<br>'.join('• ' + esc(w) for w in warnings))


def show_fallback():
    callout('warn', '📡', 'I could not reach a writing model just now',
            'Below is the most relevant handbook text instead. You can try again in a minute, or contact HR if it is urgent.')


def trust_strip(r):
    items = []
    n = len(r.get('sections_used', []))
    if n:
        items.append(('info', f'📚 Based on {n} handbook section' + ('s' if n != 1 else '')))
    ran = r.get('ran', {})
    if ran.get('checks'):
        items.append(('warn', '🔍 Check the figures') if r.get('warnings') else ('ok', '✅ Figures and citations checked'))
    if ran.get('radar'):
        items.append(('bad', '⚖️ Conflicting rules found') if r.get('conflicts') else ('ok', '⚖️ No conflicting rules found'))
    if r.get('flag'):
        items.append(('hr', '🚩 HR review suggested'))
    if r.get('from_cache'):
        items.append(('info', f"⚡ Earlier answer reused ({round(r.get('similarity', 0) * 100)}% match)"))
    elif r.get('model'):
        items.append(('', f"🤖 {r['model']} · {r.get('seconds', 0)} s"))
        if r.get('handover'):
            items.append(('', '🔁 Handed over after ' + ', '.join(m for m, _ in r['tried']) + ' was busy'))
    chips(items)


def show_sources(engine, r, expanded=False):
    cited, searched = r.get('sections_used', []), r.get('fetched', [])
    show = cited or (searched[:3] if r.get('fallback') else [])
    if not show:
        return
    title = f'📚 Sources: {len(cited)} handbook section' + ('s' if len(cited) != 1 else '') if cited else '📚 Most relevant handbook text'
    with st.expander(title, expanded=expanded or bool(r.get('fallback'))):
        st.caption('Reference: Flykite Airlines HR Policy Handbook')
        for sid in show:
            s = engine.hb.by_id.get(str(sid))
            with st.container(border=True):
                st.markdown(f'**📄 {engine.hb.label(sid)}**')
                if s:
                    text = s['text'].strip()
                    st.text(text[:1500] + (' …' if len(text) > 1500 else ''))
                else:
                    st.caption('This section number is not in the handbook.')
        others = [x for x in searched if x not in cited]
        if others and cited:
            st.caption('Also searched, not used in the answer: ' + '; '.join(engine.hb.label(x) for x in others))


def words(text, pause=0.012):
    """Yields the answer word by word so that it appears as if typed."""
    for w in text.split(' '):
        yield w + ' '
        time.sleep(pause)


def render_answer(engine, r, idx, stream=False, on_fresh=None, on_feedback=None):
    if not r.get('ok', True):
        callout('warn', '✋', 'I could not use that message', esc(r['message']))
        return
    for n in r.get('notes', []):
        st.caption('ℹ️ ' + n)
    if r.get('fallback'):
        show_fallback()
    elif stream:
        st.write_stream(words(r['answer']))
    else:
        st.markdown(r['answer'])
    if r.get('kind') != 'answer':
        return
    for c in r.get('conflicts', []):
        show_conflict(engine, c)
    if r.get('flag'):
        show_flag(r['flag'])
    if r.get('gap'):
        show_gap(r['gap'])
    show_warnings(r.get('warnings', []))
    if not r.get('fallback'):
        trust_strip(r)
    if r.get('standalone') and r['standalone'] != r.get('question'):
        st.caption('💡 I understood your question as: ' + r['standalone'])
    show_sources(engine, r)
    if r.get('steps') and not stream:
        with st.expander('🧭 How SkyDesk got this answer'):
            for line in r['steps']:
                st.markdown(line)
    if r.get('from_cache') and on_fresh:
        st.button('Search the handbook again', icon=':material/refresh:', key=f'fresh{idx}', on_click=on_fresh, args=(r['question'],),
                  help='Ignore the earlier answer and search the handbook again.')
    if r.get('qid') and on_feedback:
        st.caption('Was this answer helpful?')
        st.feedback('thumbs', key=f'fb{idx}', on_change=on_feedback, args=(idx, r['qid']))
        rating = st.session_state.get(f'fb{idx}')
        if rating == 1:
            st.caption('Glad it helped. Ask me anything else about HR policies.')
        elif rating == 0:
            st.caption('Thank you for telling me. Please check this topic with HR. Your feedback is saved so that the assistant can be improved.')


def topic_cards(on_pick, key='t'):
    cols = st.columns(2)
    for i, t in enumerate(TOPICS):
        with cols[i % 2]:
            with st.container(border=True):
                st.markdown(f"**{t['emoji']} {t['title']}**")
                st.caption(t['hint'])
                st.button('Ask this', icon=t['icon'], key=f'{key}{i}', on_click=on_pick, args=(t['question'],), use_container_width=True)


def suggestion_chips(items, on_pick, idx):
    if not items:
        return
    st.caption('💬 Keep exploring')
    cols = st.columns(len(items))
    for i, (col, c) in enumerate(zip(cols, items)):
        with col:
            st.button(c['label'], key=f'sg{idx}_{i}', on_click=on_pick, args=(c['question'],), use_container_width=True, help=c['question'])


def transcript(messages, engine):
    lines = ['# FlyKite SkyDesk conversation', '']
    for m in messages:
        if m['role'] == 'user':
            lines += [f"**You:** {m['text']}", '']
        else:
            r = m['result'] or {}
            lines += [f"**SkyDesk:** {r.get('answer', '')}", '']
            if r.get('sections_used'):
                lines += ['Sources: ' + '; '.join(engine.hb.label(x) for x in r['sections_used']), '']
            if r.get('flag'):
                lines += [f"Please confirm with HR: {r['flag']}", '']
    lines.append('Answers come from the Flykite Airlines HR Policy Handbook. For decisions that matter, confirm with HR.')
    return '\n'.join(lines)
