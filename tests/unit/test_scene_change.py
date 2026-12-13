"""The scene-change check (agent/scene_change.py): gauge only, no model calls.

Records are written through the real pipeline pieces (EntityUpdater, the
status recorder, MemoryManager), so the check is tested against the shapes
StoryDaemon actually saves, not hand-made JSON.
"""
import json
import tempfile
from pathlib import Path

import pytest

from novel_agent.agent.coherence_metrics import CoherenceMetrics
from novel_agent.agent.consequences import _record_history
from novel_agent.agent.entity_updater import EntityUpdater
from novel_agent.agent.scene_change import (MAYBE, MOVED, STILL, novel_changes,
                                            scene_change)
from novel_agent.cli.commands.changes import display_changes, get_changes_info
from novel_agent.configs.config import Config
from novel_agent.memory.entities import Character, Location, OpenLoop, Scene
from novel_agent.memory.entity_status import set_status
from novel_agent.memory.manager import MemoryManager
from novel_agent.plot.entities import PlotBeat, PlotOutline


class FakeVector:
    def compute_semantic_similarity(self, a, b):
        return 0.5


@pytest.fixture
def novel():
    with tempfile.TemporaryDirectory() as tmpdir:
        project = Path(tmpdir)
        memory = MemoryManager(project)
        for cid, first in (("C000", "Ada"), ("C001", "Bram")):
            memory.save_character(Character(id=cid, first_name=first, family_name="Hale",
                                            gender="female", age_group="adult"))
        memory.save_location(Location(id="L000", name="The Mill"))
        yield project, memory


def _update(memory, facts, tick, scene_id):
    return EntityUpdater(memory, Config()).apply_updates(facts, tick, scene_id)


def test_mood_only_scene_is_still(novel):
    project, memory = novel
    _update(memory, {
        "character_updates": [{"id": "C000", "changes": {
            "emotional_state": "uneasy", "physical_state": "tired"}}],
        "location_updates": [{"id": "L000", "changes": {
            "description": "dusty", "atmosphere": "quiet", "features": ["a loft"]}}],
    }, 1, "S001")
    result = scene_change(project, "S001")
    assert result == {"verdict": STILL, "checked": [], "claimed": [], "outcome": None,
                      "want": None, "stake": None, "stake_run": None,
                      "beat_event": None}


def test_goal_belief_item_and_relationship_are_claimed(novel):
    project, memory = novel
    _update(memory, {
        "character_updates": [{"id": "C000", "changes": {
            "goals": ["find the ledger"], "beliefs": ["Bram lied about the fire"],
            "inventory": ["a brass key"]}}],
        "relationship_changes": [{"character_a": "C000", "character_b": "C001",
                                  "changes": {"status": "distrustful", "intensity": 7}}],
    }, 1, "S001")
    result = scene_change(project, "S001")
    assert result["verdict"] == MAYBE
    assert result["checked"] == []
    kinds = sorted(c["kind"] for c in result["claimed"])
    assert kinds == ["beliefs", "goals", "inventory", "relationship"]
    details = {c["kind"]: c["detail"] for c in result["claimed"]}
    assert details["beliefs"] == "Ada Hale: Bram lied about the fire"
    assert details["relationship"] == "C000-C001: distrustful"


def test_death_is_checked_and_only_in_its_own_scene(novel):
    project, memory = novel
    bram = memory.load_character("C001")
    assert set_status(bram, "dead", 2, "S002", "Bram did not rise again.")
    _record_history(bram, "dead", 2, "S002")
    memory.save_character(bram)
    mill = memory.load_location("L000")
    assert set_status(mill, "destroyed", 2, "S002", "The mill burned to the stones.")
    _record_history(mill, "destroyed", 2, "S002")
    memory.save_location(mill)

    result = scene_change(project, "S002")
    assert result["verdict"] == MOVED
    assert [c["detail"] for c in result["checked"]] == ["Bram Hale died", "The Mill was destroyed"]
    assert scene_change(project, "S001")["verdict"] == STILL


def test_questions_opened_and_closed(novel):
    project, memory = novel
    memory.add_open_loop(OpenLoop(id="OL0", description="Who set the fire?",
                                  created_in_scene="S001"))
    memory.add_open_loop(OpenLoop(id="OL1", description="What did the letter say?",
                                  created_in_scene="S001"))
    memory.resolve_open_loop("OL0", scene_id="S003", summary="answered")
    # Expired at story end: carries resolved_in_scene but was never answered.
    loops = memory.load_open_loops()
    for loop in loops:
        if loop.id == "OL1":
            loop.status, loop.resolved_in_scene = "expired", "S003"
    memory.save_open_loops(loops)

    opened = scene_change(project, "S001")
    assert opened["verdict"] == MAYBE
    assert sorted(c["id"] for c in opened["claimed"]) == ["OL0", "OL1"]

    closed = scene_change(project, "S003")
    assert closed["verdict"] == MOVED
    assert [c["id"] for c in closed["checked"]] == ["OL0"]

    # With judged closure off, a closed question is the extractor's word alone.
    unjudged = scene_change(project, "S003", closures_judged=False)
    assert unjudged["verdict"] == MAYBE
    assert [c["kind"] for c in unjudged["claimed"]] == ["question_closed"]


def test_beat_checks_count_only_when_all_pass(novel):
    project, _ = novel
    PlotOutline(beats=[
        PlotBeat(id="PB001", description="a", executed_in_scene="S004",
                 contract_results={"checked": 2, "failed": 0}),
        PlotBeat(id="PB002", description="b", executed_in_scene="S005",
                 contract_results={"checked": 2, "failed": 1}),
        PlotBeat(id="PB003", description="c", executed_in_scene="S006"),
    ]).to_json(project / "plot_outline.json")
    assert scene_change(project, "S004")["verdict"] == MOVED
    assert scene_change(project, "S005")["verdict"] == STILL
    assert scene_change(project, "S006")["verdict"] == STILL


def test_never_raises_on_a_broken_project(tmp_path):
    (tmp_path / "memory").mkdir()
    (tmp_path / "memory" / "open_loops.json").write_text("{not json")
    assert scene_change(tmp_path, "S001")["verdict"] == STILL
    assert scene_change(None, "S001") is None


def test_metrics_record_carries_the_verdict(novel):
    project, memory = novel
    _update(memory, {"character_updates": [{"id": "C000", "changes": {
        "goals": ["leave town"]}}]}, 1, "S001")
    cm = CoherenceMetrics(project, memory, FakeVector(), Config())
    rec = cm.record_tick(tick=1, scene_id="S001", scene_text="prose", word_count=10)
    assert rec["scene_change"] == MAYBE
    assert rec["scene_changes_checked"] == []
    assert [c["kind"] for c in rec["scene_changes_claimed"]] == ["goals"]
    line = (project / "memory" / "metrics.jsonl").read_text().strip().splitlines()[-1]
    assert json.loads(line)["scene_change"] == MAYBE


def test_metrics_fields_are_none_when_off(novel):
    project, memory = novel
    config = Config()
    config.set("coherence.scene_change_check", False)
    cm = CoherenceMetrics(project, memory, FakeVector(), config)
    rec = cm.record_tick(tick=1, scene_id="S001", scene_text="prose", word_count=10)
    assert rec["scene_change"] is None
    assert rec["scene_changes_checked"] is None
    assert rec["scene_changes_claimed"] is None


def test_novel_changes_lists_scenes_in_order(novel, capsys):
    project, memory = novel
    for tick, sid in ((2, "S002"), (1, "S001")):
        memory.save_scene(Scene(id=sid, tick=tick, title=f"Scene {tick}"))
    _update(memory, {"character_updates": [{"id": "C000", "changes": {
        "inventory": ["a lamp"]}}]}, 2, "S002")
    rows = novel_changes(project)
    assert [(r["scene_id"], r["verdict"]) for r in rows] == [("S001", STILL), ("S002", MAYBE)]

    info = get_changes_info(project)
    assert info["counts"] == {"moved": 0, "maybe": 1, "still": 1}
    display_changes(info, verbose=True)
    out = capsys.readouterr().out
    assert "S001  STILL" in out and "~ inventory: Ada Hale: a lamp" in out
    assert "2 scenes: 0 moved, 1 maybe, 1 still" in out
