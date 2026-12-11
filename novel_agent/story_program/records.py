"""A real novel's records, in the shapes the story program needs.

``roster_from_memory`` gives the checker its ``Entity`` roster (with each
character's status and the last scene they were in), ``MemoryRecords`` gives
the runner its ``StoryRecords`` (names, cast lines, settled facts, story so
far, a scene's facts), and ``brief_for_scene`` builds the minimum every call
sees (the writing rules and the beat's loops) and the scene's turn.

Everything reads through ``MemoryManager`` and the existing readers
(``agent/story_context.py``, ``memory/entity_status.py``, personas, style
profiles), so a program sees the same facts the writer sees today. Scene
numbers are ticks: scene n is the scene written at tick n.

Readers degrade to "" rather than raising, like ``story_context``.
"""

import logging
from typing import Dict, List, Optional

from .program import Entity
from .run import SceneBrief

logger = logging.getLogger(__name__)


def _scenes_by_tick(memory) -> Dict[int, object]:
    out = {}
    try:
        for sid in memory.list_scenes():
            scene = memory.load_scene(sid)
            if scene is not None:
                out[int(getattr(scene, "tick", 0) or 0)] = scene
    except Exception as e:
        logger.warning(f"Could not read scenes: {e}")
    return out


def _status(entity) -> str:
    try:
        from ..memory.entity_status import is_unavailable, status_of
        return status_of(entity) if is_unavailable(entity) else ""
    except Exception:
        return ""


def known_scenes(memory) -> List[int]:
    """Scene numbers (ticks) already written."""
    return sorted(_scenes_by_tick(memory))


def roster_from_memory(memory) -> Dict[str, Entity]:
    """Every character and location as an ``Entity`` for the checker."""
    last: Dict[str, int] = {}
    for tick, scene in sorted(_scenes_by_tick(memory).items()):
        present = list(getattr(scene, "characters_present", None) or [])
        pov = getattr(scene, "pov_character_id", "")
        for cid in present + ([pov] if pov else []):
            last[cid] = tick
    roster: Dict[str, Entity] = {}
    for cid in memory.list_characters():
        c = memory.load_character(cid)
        if c:
            roster[cid] = Entity(cid, "character", c.display_name, _status(c),
                                 last.get(cid))
    for lid in memory.list_locations():
        loc = memory.load_location(lid)
        if loc:
            roster[lid] = Entity(lid, "location", loc.name, _status(loc))
    return roster


def descriptions_from_memory(memory) -> Dict[str, str]:
    """One short line per id for the agent's prompt: role, gender, age."""
    out = {}
    for cid in memory.list_characters():
        c = memory.load_character(cid)
        if c:
            out[cid] = ", ".join(t for t in (c.role, c.gender, c.age_group) if t)
    return out


class MemoryRecords:
    """``StoryRecords`` over a novel's ``MemoryManager``."""

    def __init__(self, memory, config):
        self.memory = memory
        self.config = config
        self._scenes = _scenes_by_tick(memory)

    def _entity(self, entity_id: str):
        try:
            if entity_id.startswith("C"):
                return self.memory.load_character(entity_id)
            if entity_id.startswith("L"):
                return self.memory.load_location(entity_id)
            return self.memory.load_entity(entity_id)
        except Exception:
            return None

    def name(self, entity_id: str) -> str:
        e = self._entity(entity_id)
        if e is None:
            return entity_id
        return getattr(e, "display_name", None) or getattr(e, "name", "") or entity_id

    def describe(self, entity_id: str) -> str:
        e = self._entity(entity_id)
        if e is None:
            return entity_id
        if getattr(e, "type", "") == "character":
            tags = ", ".join(t for t in (e.role, e.gender, e.age_group) if t)
            line = f"{e.display_name} ({tags})" if tags else e.display_name
            if e.description:
                line += f": {e.description.strip()}"
            if self.config.get("generation.character_personas", False) and e.persona:
                try:
                    from ..agent.personas import describe as persona_line
                    p = persona_line(e.persona)
                    if p:
                        line += f" Speaks as a {p}"
                except Exception:
                    pass
            return line
        line = getattr(e, "name", "") or entity_id
        desc = (getattr(e, "description", "") or "").strip()
        atmos = (getattr(e, "atmosphere", "") or "").strip()
        return line + (f": {desc}" if desc else "") + (f" {atmos}" if atmos else "")

    def settled_facts(self, entity_ids: List[str]) -> str:
        lines = []
        for i in entity_ids:
            e = self._entity(i)
            if e is None:
                continue
            name = self.name(i)
            status = _status(e)
            if status:
                lines.append(f"- {name} is {status}.")
            if getattr(e, "type", "") == "character":
                state = e.current_state
                if state.physical_state:
                    lines.append(f"- {name}, physically: {state.physical_state}")
                if state.location_id:
                    lines.append(f"- {name} was last at {self.name(state.location_id)}.")
                if state.inventory:
                    lines.append(f"- {name} carries: {', '.join(state.inventory)}")
            else:
                occ = [self.name(o) for o in (e.current_state.occupants or [])]
                if occ:
                    lines.append(f"- At {name}: {', '.join(occ)}.")
        return "\n".join(lines)

    def context(self, scene_number: int) -> str:
        try:
            from ..agent.story_context import story_so_far
            earlier = [t for t in sorted(self._scenes) if t < scene_number]
            parts = []
            so_far = story_so_far(self.memory, self.config, recent_window=2)
            if so_far:
                parts.append(so_far)
            for t in earlier[-2:]:
                parts.append(self.facts(t))
            text = "\n\n".join(p for p in parts if p)
            return text or "This is the first scene of the novel."
        except Exception as e:
            logger.warning(f"Story context unavailable: {e}")
            return ""

    def facts(self, scene_number: int) -> str:
        scene = self._scenes.get(scene_number)
        if scene is None:
            return ""
        lines = [f"Scene {scene_number}: {getattr(scene, 'title', '') or ''}".rstrip(": ")]
        summary = scene.summary if isinstance(scene.summary, list) else [scene.summary]
        lines += [f"- {s}" for s in summary if s]
        lines += [f"- {e}" for e in (scene.key_events or []) if e]
        present = [self.name(c) for c in (scene.characters_present or [])]
        if present:
            lines.append(f"- Present: {', '.join(present)}")
        return "\n".join(lines)


def brief_for_scene(memory, config, state: dict, pov_id: str, planned_words: int,
                    intention: str = "", key_change: str = "",
                    beat: Optional[dict] = None) -> SceneBrief:
    """The minimum every call sees, and the scene's turn.

    ``rules``: the foundation's genre, setting and tone, the craft rules (with
    the language rules when languages were imported) and, with a style profile,
    its targets as counts for the whole scene. ``loops``: the open loops the
    beat names. ``ending``: the intention, key change and beat, shown only to
    steps marked ENDING.
    """
    from ..agent.prompts import craft_rules
    records = MemoryRecords(memory, config)
    pov_name = records.name(pov_id) if pov_id else ""
    rules = []
    f = (state or {}).get("story_foundation") or {}
    novel = [f"**{label}:** {str(f.get(key)).strip()}"
             for key, label in (("genre", "Genre"), ("setting", "Setting"), ("tone", "Tone"))
             if str(f.get(key) or "").strip()]
    if novel and config.get("generation.writer_foundation", True):
        rules.append("## The Novel\n\n" + "\n".join(novel))
    rules.append(craft_rules({
        "pov_character_name": pov_name,
        "languages_imported": bool(((state or {}).get("world") or {}).get("languages")),
    }))
    profile_name = config.get("generation.style_profile")
    if profile_name:
        from ..agent.style_profile import load_profile, style_targets_section
        rules.append(style_targets_section(load_profile(profile_name), planned_words)
                     + "\n(These counts are for the whole scene; this paragraph "
                       "carries its share.)")

    loops = ""
    named = list((beat or {}).get("resolves_loops") or []) + list(
        (beat or {}).get("advances_loops") or [])
    if named:
        try:
            wanted = set(named)
            lines = [f"- {getattr(l, 'id', '')}: {getattr(l, 'description', '')}"
                     for l in memory.get_open_loops("open") if getattr(l, "id", "") in wanted]
            loops = "\n".join(lines)
        except Exception as e:
            logger.warning(f"Open loops unavailable: {e}")

    ending = []
    if intention:
        ending.append(f"**Intention:** {intention}")
    if key_change:
        ending.append(f"**Key change:** {key_change}")
    if beat and beat.get("description"):
        ending.append(f"**Plot beat:** {beat['description']}")
    return SceneBrief(rules="\n\n".join(r.strip() for r in rules if r.strip()),
                      loops=loops, ending="\n".join(ending))


def name_check_for(memory, state: dict):
    """The paragraph plan's unrecorded-name check over this novel's records:
    a function returning the person names a text uses that no record answers
    to (``StoryAgent._known_names`` + ``unminted_people_in_plan``)."""
    from ..agent.name_hygiene import unminted_people_in_plan, world_words
    known, ignore = [], set()
    for cid in memory.list_characters():
        c = memory.load_character(cid)
        if not c:
            continue
        known.append(c.full_name)
        known.extend(c.nicknames or [])
        meta = c.metadata or {}
        known.extend(list(meta.get("replaced_names") or [])
                     + list(meta.get("unminted_names_in_description") or []))
    foundation = (state or {}).get("story_foundation") or {}
    ignore |= world_words(" ".join(str(foundation.get(k) or "") for k in ("premise", "setting")))
    for loader, lister in ((memory.load_location, memory.list_locations),
                           (memory.load_faction, memory.list_factions)):
        for i in lister():
            e = loader(i)
            if e and getattr(e, "name", ""):
                ignore.add(e.name)
                ignore.update(e.name.split())

    def check(text: str) -> List[str]:
        return [n for n, _s in unminted_people_in_plan({"scene_intention": text}, known, ignore)]
    return check


def prose_strays_for(memory, state: dict):
    """The prose name hold's detectors over this novel's records, as the
    runner's per-paragraph names check: a function returning
    ``{"people": [...], "places": [...]}`` that a text names with no record
    (``prose_names.stray_names`` with the inputs ``StoryAgent._prose_strays``
    gives it: every name, nickname and claimed name a record answers to, the
    location and faction names, and the imported world's lore)."""
    from ..agent.name_hygiene import world_words
    from ..agent.place_names import place_gauge
    from ..agent.prose_names import stray_names
    from ..world_import import WORLDGEN_TAG
    known, people, ignore, places = [], [], set(), []
    for cid in memory.list_characters():
        c = memory.load_character(cid)
        if not c:
            continue
        people.append(c.full_name)
        known.append(c.full_name)
        known.extend(c.nicknames or [])
        meta = c.metadata or {}
        known.extend(list(meta.get("replaced_names") or [])
                     + list(meta.get("unminted_names_in_description") or []))
    foundation = (state or {}).get("story_foundation") or {}
    ignore |= world_words(" ".join(str(foundation.get(k) or "") for k in ("premise", "setting")))
    for loader, lister in ((memory.load_location, memory.list_locations),
                           (memory.load_faction, memory.list_factions)):
        for i in lister():
            e = loader(i)
            if e and getattr(e, "name", ""):
                places.append(e.name)
                ignore.add(e.name)
                ignore.update(e.name.split())
    for item in memory.load_all_lore():
        if WORLDGEN_TAG in (item.tags or []):
            places.append(item.content)

    def strays(text: str) -> Dict[str, List[str]]:
        return stray_names(text, known, ignore, foundation,
                           place_gauge(text, places, people, foundation))
    return strays
