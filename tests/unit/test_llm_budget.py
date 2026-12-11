"""Budgets for reasoning models: cut-off detection, retry at double, headroom."""

from unittest.mock import Mock

from novel_agent.agent import llm_budget as lb
from novel_agent.agent.fact_extractor import FactExtractor
from novel_agent.agent.lore_extractor import LoreExtractor


class Cfg:
    def __init__(self, **values):
        self.values = values

    def get(self, key, default=None):
        return self.values.get(key, default)


class ThinkingModel:
    """Spends `thinking` tokens before answering; the answer needs `answer`
    tokens. A budget below their sum cuts the answer off, as a real
    reasoning model does."""

    def __init__(self, reply, thinking=0, with_meta=True):
        self.reply = reply
        self.thinking = thinking
        self.calls = []
        if not with_meta:
            self.generate_with_meta = None

    def _answer(self, max_tokens):
        self.calls.append(max_tokens)
        room = max(0, max_tokens - self.thinking)
        need = len(self.reply) // 4 + 1
        if room >= need:
            return self.reply, "stop"
        return self.reply[: room * 4], "length"

    def generate_with_meta(self, prompt, max_tokens):
        return self._answer(max_tokens)

    def generate(self, prompt, max_tokens):
        return self._answer(max_tokens)[0]


FACTS = '{"character_updates": [{"id": "C000", "changes": {}}], "location_updates": [], ' \
        '"open_loops_created": [], "open_loops_resolved": [], "relationship_changes": []}'


def test_cut_off_is_told_from_malformed():
    assert lb.json_cut_off('{"a": "unfinished', None)
    assert lb.json_cut_off('{"a": {"b": 1}', None)
    assert not lb.json_cut_off('{"a": 1}', None)
    assert not lb.json_cut_off('not json at all', None)
    # A model that thought through the whole budget returns nothing at all.
    assert lb.json_cut_off('', "length")
    assert lb.json_cut_off(None, "length")
    assert not lb.json_cut_off('{"a": 1}', "length")


def test_headroom_reads_config_and_survives_junk():
    assert lb.reasoning_headroom(Cfg()) == 1000
    assert lb.reasoning_headroom(Cfg(**{"llm.reasoning_headroom": 0})) == 0
    assert lb.reasoning_headroom(Cfg(**{"llm.reasoning_headroom": "x"})) == 1000
    assert lb.reasoning_headroom(Cfg(**{"llm.reasoning_headroom": -5})) == 0


def test_a_cut_off_reply_is_retried_at_double_and_kept():
    model = ThinkingModel(FACTS, thinking=300)
    text = lb.generate_json(model, "p", 200, "fact extraction")
    assert model.calls == [200, 400]
    assert text == FACTS


def test_a_reply_cut_off_twice_is_reported(capsys):
    model = ThinkingModel(FACTS, thinking=5000)
    lb.generate_json(model, "p", 200, "lore extraction")
    assert model.calls == [200, 400]
    assert "cut off twice" in capsys.readouterr().out


def test_a_whole_reply_costs_one_call():
    model = ThinkingModel(FACTS)
    assert lb.generate_json(model, "p", 2000, "x") == FACTS
    assert model.calls == [2000]


def test_without_finish_reason_the_text_alone_decides():
    # The CLI backends report no finish reason: a reply stopped mid-JSON is
    # still caught by its shape. (An empty one cannot be told from a refusal.)
    model = ThinkingModel(FACTS, thinking=180, with_meta=False)
    assert lb.generate_json(model, "p", 200, "x") == FACTS
    assert model.calls == [200, 400]


def test_a_test_double_without_meta_falls_back_to_generate():
    llm = Mock()
    llm.generate = Mock(return_value=FACTS)
    assert lb.generate_with_finish(llm, "p", 10) == (FACTS, None)


def _memory():
    memory = Mock()
    memory.list_open_loops = Mock(return_value=[])
    memory.load_open_loops = Mock(return_value=[])
    memory.list_characters = Mock(return_value=[])
    memory.list_locations = Mock(return_value=[])
    return memory


def test_fact_extractor_survives_a_thinking_model_that_used_to_cut_it_off():
    # 775 tokens of thinking, as Opus 5.5 spent on 2026-11-08: the old 2,000
    # budget held, but an answer near it no longer fits once thinking is paid.
    reply = FACTS[:-1] + ', "padding": "' + "x" * 6000 + '"}'
    model = ThinkingModel(reply, thinking=775)
    facts = FactExtractor(model, _memory(), Cfg()).extract_facts("Scene.", {})
    assert model.calls[0] == 3000  # 2,000 + 1,000 headroom
    assert facts["character_updates"] == [{"id": "C000", "changes": {}}]


def test_lore_extractor_gets_headroom_and_the_retry():
    reply = '{"lore_items": [{"type": "rule", "content": "Iron burns the fae.", ' \
            '"category": "magic", "importance": "critical", "tags": []}]}'
    model = ThinkingModel(reply, thinking=2600)
    memory = _memory()
    memory.load_character = Mock(return_value=None)
    memory.load_location = Mock(return_value=None)
    items = LoreExtractor(model, memory, Cfg()).extract_lore("Scene.", {}, 3)
    assert model.calls == [2500, 5000]
    assert [i["content"] for i in items] == ["Iron burns the fae."]
