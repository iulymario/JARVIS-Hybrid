"""Offline structural regressions; these do not certify generated language quality."""
from dataclasses import replace

import pytest

from jarvis_hybrid.core.context import ContextProvider, conversation_messages, estimated_tokens
from jarvis_hybrid.core.engine import EngineConfig
from jarvis_hybrid.core.personality import Personality
from jarvis_hybrid.core.reasoning import ReasoningSeparator, final_text
from jarvis_hybrid.bridges.ollama import IncompleteResponse, StreamResult
from test_engine import core, app, until
from jarvis_hybrid.ui.main_window import MainWindow


@pytest.mark.parametrize('prompt,expected', [
    ('Ce sunt amfibienii?', 'Română'), ('Explain what RAM is.', 'English'),
    ('Răspunde în engleză: ce este RAM?', 'English'),
    ('Answer in Romanian: what is RAM?', 'Română'),
    ('Scrie în limba engleză: ce este RAM?', 'English'),
    ('Salut!', 'Română'), ('123', 'Auto'),
])
def test_language_detection(prompt, expected):
    assert Personality().language_for(prompt) == expected


def test_explicit_language_overrides_preference():
    assert Personality(language='Română').language_for('Answer in English: salut') == 'English'


@pytest.mark.parametrize('key,value', [('language', 'French'), ('style', 'Cruel'),
                                      ('sarcasm', 'High'), ('length', 'Unlimited')])
def test_invalid_preferences(key, value):
    with pytest.raises(ValueError):
        Personality(**{key: value})


def test_personality_load_and_sensitive_policy(tmp_path):
    path = tmp_path / 'jarvis_personality.toml'
    path.write_text('[personality]\nstyle="JARVIS"\nsarcasm="Medium"\nlength="Detailed"', encoding='utf-8')
    policy = Personality.load(path)
    text = policy.instruction('Am o urgență medicală.')
    assert 'niciodată în contexte medicale, urgente sau sensibile' in text
    assert 'Exactitatea are prioritate' in text
    assert 'Detailed' in text
    assert policy == Personality(style='JARVIS', sarcasm='Medium', length='Detailed')


def test_project_facts_not_injected_into_new_short_topic(tmp_path):
    provider = ContextProvider(tmp_path / 'jarvis_context.json')
    history = [{'role': 'user', 'content': 'Ce este Academic Hub?'}]
    text = provider.system_message('Ce sunt amfibienii?', history)
    assert 'SaaS' not in text
    assert 'întrebării curente' in text
    assert 'nu inventa fapte sau surse' in text


def test_cancelled_question_not_replayed(core):
    core.db.add_history('user', 'Explică procesorul și RAM')
    core.chat('Ce sunt amfibienii?')
    messages = core.model.requests[-1][0]
    assert [r['content'] for r in messages if r['role'] == 'user'] == ['Ce sunt amfibienii?']
    assert len(core.db.recent_history()) == 3  # The cancelled question was not deleted.


def test_sequence_current_question_once_and_completed_pairs(core):
    sequence = ['Cum funcționează un procesor?', 'Ce sunt amfibienii?',
                'Explică ADN-ul.', 'Ce părere ai despre relațiile la distanță?']
    for prompt in sequence:
        core.chat(prompt)
        messages = core.model.requests[-1][0]
        assert messages[-1] == {'role': 'user', 'content': prompt}
        assert sum(m['content'] == prompt for m in messages) == 1
        assert [m['role'] for m in messages[1:-1]] == ['user', 'assistant'] * ((len(messages) - 2) // 2)


def test_budget_whole_turns_and_current_prompt():
    history = [{'role': 'user', 'content': 'older ' * 100},
               {'role': 'assistant', 'content': 'answer ' * 100}]
    engine = replace(EngineConfig(), num_ctx=512)
    result = conversation_messages(history, 'current', 'system', engine)
    assert result == [{'role': 'system', 'content': 'system'}, {'role': 'user', 'content': 'current'}]
    assert estimated_tokens(result) < 384
    with pytest.raises(ValueError, match='bugetul'):
        conversation_messages([], 'x' * 2000, 'system', engine)


def test_budget_rejection_does_not_write_user(core):
    core.context.system_message = lambda *args: 'x' * 10000
    with pytest.raises(ValueError, match='bugetul'):
        core.chat('Salut')
    assert core.db.recent_history() == []


@pytest.mark.parametrize('parts', [list('<think>secret</think>final'), ['<think>', 'secret', '</think>', 'final']])
def test_split_reasoning_tags(parts):
    separator = ReasoningSeparator()
    events = [event for part in parts for event in separator.feed(part)]
    separator.finish()
    assert ''.join(v for k, v in events if k == 'content') == 'final'
    assert ''.join(v for k, v in events if k == 'thinking') == 'secret'


def test_no_arbitrary_reasoning_prose_removed():
    text = 'Exemplu de cod: <think>literal</think>. Explicație normală.'
    separator = ReasoningSeparator()
    assert separator.feed(text) == [('content', text)]
    separator.finish()
    assert final_text(text) == text


def test_literal_partial_tag_is_not_reasoning():
    separator = ReasoningSeparator()
    assert separator.feed('<') == []
    assert separator.finish() == [('content', '<')]


def test_unclosed_reasoning_not_persisted(core):
    def stream(messages, model, mode, token, emit):
        emit({'status': 'Responding', 'channel': 'content', 'text': '<think>unfinished'})
        return StreamResult('<think>unfinished', '', 0)
    core.model.stream = stream
    with pytest.raises(IncompleteResponse):
        core.chat('Salut')
    assert [r['role'] for r in core.db.recent_history()] == ['user']


def test_reasoning_not_in_future_context(core):
    core.db.add_history('user', 'old')
    core.db.add_history('assistant', '<think>private internal text</think>Final answer')
    core.chat('Continuă explicația')
    sent = core.model.requests[-1][0]
    assert all('private internal text' not in m['content'] for m in sent)
    assert any(m['content'] == 'Final answer' for m in sent)


def test_saved_thinking_hidden_and_still_stored(app, core):
    request = core.request('old')
    core.db.add_history('user', 'old', request=request)
    core.db.add_history('assistant', 'Răspuns final', request=request, thinking='Stored reasoning')
    window = MainWindow(core)
    window.show()
    until(app, lambda: window.history_loaded and window.worker is None)
    assert 'Stored reasoning' not in window.chat.toPlainText()
    assert 'Stored reasoning' in window.thinking_view.toPlainText()
    assert not window.diagnostics.isVisible()
    window.diagnostic_button.click()
    assert window.diagnostics.isVisible()
    assert core.db.recent_history(metadata=True)[-1]['thinking'] == 'Stored reasoning'
    window.close()
