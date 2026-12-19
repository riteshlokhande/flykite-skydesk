"""Page tests with Streamlit's AppTest: what an employee sees, using stand-in models."""
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest
import fakes
import skydesk_core as core
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def page(tmp_path, monkeypatch):
    original_init, original_providers = core.Handbook.__init__, core.Providers
    monkeypatch.delenv('APP_PASSWORD', raising=False)
    fakes.patch_for_app(tmp_path)
    st.cache_resource.clear(); st.cache_data.clear()
    yield lambda: AppTest.from_file(str(ROOT / 'app.py'), default_timeout=60).run()
    core.Handbook.__init__, core.Providers = original_init, original_providers


def html_of(at):
    return ' '.join(m.value for m in at.markdown)


def test_welcome_screen_has_logo_topic_cards_and_free_text(page):
    at = page()
    assert not at.exception
    assert 'FlyKite SkyDesk' in html_of(at) and 'Hello! I am SkyDesk' in html_of(at)
    assert [b.label for b in at.button if b.label == 'Ask this'] == ['Ask this'] * 4
    assert len(at.chat_input) == 1 and 'your own question' in at.chat_input[0].placeholder


def test_topic_card_gives_answer_with_flag_sources_progress_and_suggestions(page):
    at = page()
    [b for b in at.button if b.label == 'Ask this'][0].click().run()
    assert not at.exception
    text = html_of(at)
    assert 'Please confirm this with HR' in text and 'Based on 2 handbook sections' in text
    assert 'Figures and citations checked' in text or 'Check the figures' in text
    assert any('Sources: 2 handbook sections' in e.label for e in at.expander)
    assert any(b.label == 'If I am on probation' for b in at.button)          # follow-up chip
    assert len(at.chat_message) == 2


def test_follow_up_chip_continues_the_conversation(page):
    at = page()
    [b for b in at.button if b.label == 'Ask this'][0].click().run()
    [b for b in at.button if b.label == 'If I am on probation'][0].click().run()
    assert not at.exception and len(at.chat_message) == 4
    text = html_of(at)
    assert 'I understood your question as' in text or any('understood' in c.value for c in at.caption)
    assert 'Please double-check' in text                                   # the stand-in answer cites 99 hours and section 4


def test_conflict_is_explained_side_by_side(page):
    at = page()
    at.chat_input[0].set_value('What is the notice for planned leave?').run()
    text = html_of(at)
    assert 'Two parts of the handbook disagree' in text and 'ask HR which one applies' in text
    assert '48 hours' in text and '1 day' in text


def test_greeting_and_short_message_start_a_two_way_conversation(page):
    at = page()
    at.chat_input[0].set_value('hello').run()
    assert 'I am SkyDesk' in html_of(at) and len([b for b in at.button if b.label == 'Ask this']) >= 4
    fresh = page()                                           # a new conversation: a one-word message is asked about, not guessed
    fresh.chat_input[0].set_value('leave').run()
    assert 'tell me a little more' in html_of(fresh) and len([b for b in fresh.button if b.label == 'Ask this']) >= 4


def test_admin_page_shows_release_data_check_and_monitoring(page):
    at = page()
    at.chat_input[0].set_value('What is the notice for planned leave?').run()
    at.sidebar.radio[0].set_value('🛠️ Admin').run()
    assert not at.exception
    labels = [m.label for m in at.metric]
    assert {'App version', 'Data check', 'Questions', 'Flag for HR'} <= set(labels)
    assert [m.value for m in at.metric if m.label == 'Questions'] == ['1']


def test_password_gate_blocks_until_correct(page, monkeypatch):
    monkeypatch.setenv('APP_PASSWORD', 'open-sesame')
    at = page()
    assert 'Please sign in' in html_of(at) or any('sign in' in s.value for s in at.subheader)
    at.text_input[0].set_value('wrong').run()
    assert any('not correct' in e.value for e in at.error)
    at.text_input[0].set_value('open-sesame').run()
    assert len(at.chat_input) == 1
