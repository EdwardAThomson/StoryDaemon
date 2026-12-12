"""Memory-related tools for the story agent."""

import random
import re
from typing import Dict, List, Optional, Any
from pathlib import Path
from ..memory.manager import MemoryManager
from ..memory.vector_store import VectorStore
from ..memory.entities import (
    Character, Location, RelationshipGraph, Faction,
    PhysicalTraits, Personality, CurrentState
)
from .base import Tool
from .place_kinds import kind_name, named_by_kind, place_label, within_of


class MemorySearchTool(Tool):
    """Semantic search across stored entities."""
    
    def __init__(self, memory_manager: MemoryManager, vector_store: VectorStore):
        super().__init__(
            name="memory.search",
            description="Search for relevant characters, locations, or scenes using natural language",
            parameters={
                "query": {
                    "type": "string",
                    "description": "Natural language search query"
                },
                "entity_types": {
                    "type": "array",
                    "items": {"type": "string", "enum": ["character", "location", "scene", "faction"]},
                    "description": "Optional filter by entity types",
                    "optional": True
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of results (default: 5)",
                    "optional": True
                }
            }
        )
        self.memory_manager = memory_manager
        self.vector_store = vector_store
    
    def execute(self, query: str, entity_types: Optional[List[str]] = None, 
                limit: int = 5) -> Dict[str, Any]:
        """Execute semantic search.
        
        Args:
            query: Search query
            entity_types: Optional filter by entity types
            limit: Max results
        
        Returns:
            Search results with entity info
        """
        results = self.vector_store.search(query, entity_types, limit)
        
        # Format results for LLM
        formatted_results = []
        for result in results:
            entity_id = result["entity_id"]
            entity_type = result["metadata"].get("entity_type", "unknown")
            
            formatted_results.append({
                "entity_id": entity_id,
                "entity_type": entity_type,
                "name": result["metadata"].get("name", ""),
                "relevance_score": round(result["relevance_score"], 2),
                "snippet": result["snippet"][:200] + "..." if len(result["snippet"]) > 200 else result["snippet"]
            })
        
        return {
            "success": True,
            "results": formatted_results,
            "count": len(formatted_results)
        }


class CharacterGenerateTool(Tool):
    """Create a new character."""
    
    def __init__(self, memory_manager: MemoryManager, vector_store: VectorStore, name_generator=None, beat_mode: str = "soft_hint", genre: str = "scifi"):
        super().__init__(
            name="character.generate",
            description="Create a new character. The canonical name is system-generated; you supply only hints (gender, optional title) plus role and description.",
            parameters={
                "role": {
                    "type": "string",
                    "description": "Character role (protagonist, antagonist, supporting, minor)"
                },
                "description": {
                    "type": "string",
                    "description": "Brief character description"
                },
                "gender": {
                    "type": "string",
                    "enum": ["male", "female"],
                    "description": "REQUIRED. The character's gender, recorded with the generated name. Never omitted; a call without it fails."
                },
                "age_group": {
                    "type": "string",
                    "enum": ["young", "adult", "old"],
                    "description": "REQUIRED. young (a child or young adult, up to about 30), adult (about 30 to 60) or old (over about 60). Recorded on the character; a call without it fails."
                },
                "title": {
                    "type": "string",
                    "description": "Optional honorific/rank hint (e.g. Captain, Dr.)",
                    "optional": True
                },
                "traits": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Core personality traits",
                    "optional": True
                },
                "goals": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Initial goals",
                    "optional": True
                },
                "affiliation": {
                    "type": "string",
                    "description": (
                        "Optional realm or faction the character belongs to, by name. "
                        "When the world's languages were imported, the name is drawn "
                        "from that people's own tongue."
                    ),
                    "optional": True
                },
                "kin_of": {
                    "type": "string",
                    "description": (
                        "For a blood relative of an existing character (a brother, "
                        "mother, son), that character's id, e.g. C000. The new "
                        "character takes the same family name and the family "
                        "relationship is recorded. Give kinship with it."
                    ),
                    "optional": True
                },
                "kinship": {
                    "type": "string",
                    "enum": list(KINSHIPS),
                    "description": (
                        "With kin_of: what the NEW character is to that one "
                        "(sibling, parent or child)."
                    ),
                    "optional": True
                }
            }
        )
        self.memory_manager = memory_manager
        self.vector_store = vector_store
        self.name_generator = name_generator
        self.beat_mode = beat_mode
        self.genre = genre
        self._seed_used_names()

    def _seed_used_names(self) -> None:
        """Mark existing character names as taken so the generator won't reuse them."""
        if not self.name_generator:
            return
        for cid in self.memory_manager.list_characters():
            existing = self.memory_manager.load_character(cid)
            if existing:
                self.name_generator.register_used_name(existing.full_name)
    
    def _taken_name_parts(self) -> set:
        """Every first and family name already on a record, lowercased."""
        taken = set()
        for cid in self.memory_manager.list_characters():
            c = self.memory_manager.load_character(cid)
            if c:
                taken.update(p.lower() for p in (c.first_name, c.family_name) if p)
        return taken

    def execute(self, role: str, description: str,
                name: Optional[str] = None,
                gender: Optional[str] = None,
                title: Optional[str] = None,
                traits: Optional[List[str]] = None,
                goals: Optional[List[str]] = None,
                affiliation: Optional[str] = None,
                age_group: Optional[str] = None,
                kin_of: Optional[str] = None,
                kinship: Optional[str] = None) -> Dict[str, Any]:
        """Create a new character.

        The canonical name is always system-generated. ``gender`` and ``title``
        are hints; any ``name`` passed by the LLM is ignored.

        Args:
            role: Character role
            description: Character description
            name: Ignored (kept for backward compatibility)
            gender: Hint for name generation
            title: Optional honorific/rank hint
            traits: Optional personality traits
            goals: Optional initial goals
            affiliation: Optional realm/faction name; with an imported world's
                languages the name comes from that people's bank, and the
                people is recorded on the character for the writer

        Returns:
            Success status and character ID
        """
        first_name = ""
        family_name = ""
        gen_title = title or ""
        metadata: Dict[str, Any] = {}
        affiliation = (affiliation or "").strip()
        if affiliation:
            metadata["affiliation"] = affiliation

        # The gender is a fact recorded with the name (2026-11-04). It must be
        # given; it is never guessed from the description or drawn at random,
        # and a description that states the other gender is refused. Both
        # raise, which halts the tick: ambiguity here is not acceptable.
        from novel_agent.agent.name_hygiene import (require_age_group, require_consistent,
                                                    require_gender)
        char_gender = require_gender(gender, "character.generate")
        char_age = require_age_group(age_group, "character.generate")
        require_consistent(description, char_gender, "The new character", "description")
        # A blood relative shares the family name, and the link is recorded
        # with real ids. Before this the planner wrote the brother as a
        # stranger and then relationship.create(character_b="<brother_id>"),
        # a placeholder no record answers to, so the siblings got unrelated
        # surnames and a relationship to nobody (live Opus run, 2026-11-05).
        kin = self._require_kin(kin_of, kinship)
        if kin is not None:
            metadata["kin"] = {"of": kin.id, "kinship": kinship.strip().lower()}
        if self.name_generator:
            # Passed only when given, so a generator without the keyword
            # (an older fake, a custom one) keeps working.
            extra = {"affiliation": affiliation} if affiliation else {}
            name_result = self.name_generator.generate_name(
                gender=char_gender, genre=self.genre, title=title or None, **extra
            )
            first_name = name_result["first_name"]
            family_name = name_result["last_name"]
            if kin is None:
                # A stranger shares no part of anyone's name: no second
                # Haverford beside the captain, no second Tuko (2026-12-12
                # rehearsal: three walk-ons took the captain's, the
                # protagonist's and a clerk's surnames, and a language bank
                # gave "Tuko" to two people of different genders). Redraw;
                # after 20 draws keep the last one rather than fail a tick.
                taken = self._taken_name_parts()
                for _ in range(20):
                    parts = {p.lower() for p in (first_name, family_name) if p}
                    if not parts & taken:
                        break
                    name_result = self.name_generator.generate_name(
                        gender=char_gender, genre=self.genre, title=title or None, **extra)
                    first_name = name_result["first_name"]
                    family_name = name_result["last_name"]
            if kin is not None and kin.family_name:
                family_name = kin.family_name
                taken_names = {c.full_name.lower() for c in self._characters()}
                for _ in range(20):  # a sibling never shares the whole name
                    if f"{first_name} {family_name}".lower() not in taken_names:
                        break
                    first_name = self.name_generator.generate_name(
                        gender=char_gender, genre=self.genre, **extra)["first_name"]
                else:
                    raise ValueError(
                        f"No first name could be drawn for a relative of {kin.id} "
                        "that is not already taken in the family.")
            char_gender = name_result.get("gender", char_gender) or char_gender
            gen_title = name_result.get("title", "") or (title or "")
            if name_result.get("people"):
                metadata["worldgen"] = {
                    "people": name_result["people"],
                    "language": name_result.get("language", ""),
                    "name_meaning": name_result.get("meaning", ""),
                }
        else:
            # Fallback if no generator available - generate ID here for fallback name
            character_id = self.memory_manager.generate_id("character")
            first_name = f"Character_{character_id}"
        title = gen_title
        
        # Check for duplicate names and roles before creating
        existing_chars = self.memory_manager.list_characters()
        for char_id in existing_chars:
            existing = self.memory_manager.load_character(char_id)
            if existing:
                # Check if names match (case-insensitive)
                existing_first = (existing.first_name or "").lower()
                existing_family = (existing.family_name or "").lower()
                new_first = first_name.lower()
                new_family = family_name.lower()
                
                # Match if both first and family name match, or if single name matches
                if existing_first and new_first:
                    if existing_first == new_first:
                        if (not existing_family and not new_family) or (existing_family == new_family):
                            # Duplicate name found - return existing character
                            return {
                                "success": True,
                                "character_id": char_id,
                                "message": f"Character '{(first_name + ' ' + family_name).strip()}' already exists as {char_id}",
                                "duplicate": True
                            }
                
                # Check for duplicate unique roles (Protagonist, Antagonist)
                unique_roles = ["protagonist", "antagonist"]
                existing_role = (existing.role or "").lower()
                new_role = role.lower()
                
                if new_role in unique_roles and existing_role == new_role:
                    # Duplicate unique role found - return existing character
                    return {
                        "success": True,
                        "character_id": char_id,
                        "message": f"A {role} already exists ({char_id}: {existing.first_name} {existing.family_name}). Cannot create another.",
                        "duplicate": True,
                        "existing_role": existing_role
                    }
        
        # Hold the LLM-authored description to the roster. The planner reads
        # the premise and writes "Yusuf is an experienced quartermaster" for a
        # character the generator is about to call Richard Huntington; the
        # record then carries the premise name and so does the prose
        # (2026-11-02 diagnosis). The subject of the description becomes the
        # minted name; any other unminted name is reported, never guessed at.
        foreign_names_left: List[str] = []
        try:
            from novel_agent.agent.name_hygiene import clean_description
            roster = []
            for cid in existing_chars:
                existing = self.memory_manager.load_character(cid)
                if existing:
                    roster.append(existing.full_name)
            from novel_agent.agent.name_hygiene import foreign_names
            before = foreign_names(description, roster + [f"{first_name} {family_name}"])
            description, foreign_names_left = clean_description(
                description, first_name, family_name, roster)
            replaced = [n for n in before if n not in foreign_names_left]
            if replaced:
                # The planner's name for this person; the plan text that still
                # says it is pointed at this record, not minted again.
                metadata["replaced_names"] = replaced
            if foreign_names_left:
                metadata["unminted_names_in_description"] = foreign_names_left
        except Exception:
            pass  # hygiene must never cost a character

        # Generate ID for new character
        character_id = self.memory_manager.generate_id("character")
        from novel_agent.agent.personas import persona_for
        taken = []
        for cid in self.memory_manager.list_characters():
            other = self.memory_manager.load_character(cid)
            if other is not None and other.id != character_id and other.persona:
                taken.append(other.persona)
        persona = persona_for(self.memory_manager.project_path.name, character_id, char_age,
                              taken)
        
        # Create character entity
        character = Character(
            id=character_id,
            first_name=first_name,
            family_name=family_name,
            title=title,
            gender=char_gender,
            age_group=char_age,
            persona=persona,
            role=role,
            description=description,
            personality=Personality(core_traits=traits or []),
            current_state=CurrentState(goals=goals or []),
            metadata=metadata,
        )
        
        # Save to disk
        self.memory_manager.save_character(character)
        if kin is not None:
            self._record_kinship(kin, character, kinship)
        
        # Index in vector store
        self.vector_store.index_character(character)
        
        # Set as active character if no active character exists
        if self.memory_manager.get_active_character() is None:
            self.memory_manager.set_active_character(character_id)
        
        result = {
            "success": True,
            "character_id": character_id,
            "name": character.full_name,
            "gender": character.gender,
            "age_group": character.age_group,
        }
        if kin is not None:
            result["kin_of"] = kin.id
            result["kinship"] = metadata["kin"]["kinship"]
        if foreign_names_left:
            result["note"] = (
                "The description names people who do not exist in this story: "
                + ", ".join(foreign_names_left)
                + ". Only generated names exist; refer to characters by their ids.")
        return result


    def _characters(self):
        out = []
        for cid in self.memory_manager.list_characters():
            c = self.memory_manager.load_character(cid)
            if c is not None:
                out.append(c)
        return out

    def _require_kin(self, kin_of, kinship):
        """The existing character a new relative belongs to, or None. A half
        given link (one without the other, an id with no record, an unknown
        kinship) is refused: kinship is a recorded fact, never guessed."""
        kin_of = (kin_of or "").strip()
        kinship = (kinship or "").strip().lower()
        if not kin_of and not kinship:
            return None
        if not kin_of or not kinship:
            raise ValueError("character.generate: kin_of and kinship go together; "
                             "give both or neither.")
        if kinship not in KINSHIPS:
            raise ValueError(f"character.generate: kinship must be one of "
                             f"{' | '.join(KINSHIPS)}, not {kinship!r}.")
        kin = self.memory_manager.load_character(kin_of)
        if kin is None:
            raise ValueError(f"character.generate: kin_of {kin_of!r} is not an existing "
                             "character id; a relative can only be made of someone "
                             "who already has a record.")
        return kin

    def _record_kinship(self, kin, new, kinship):
        """The family relationship, with both real ids, unless one exists."""
        if self.memory_manager.get_relationship_between(kin.id, new.id):
            return
        kinship = kinship.strip().lower()
        self.memory_manager.add_relationship(RelationshipGraph(
            id=self.memory_manager.generate_id("relationship"),
            character_a=kin.id,
            character_b=new.id,
            relationship_type=KINSHIP_LABELS[kinship],
            perspective_a="",
            perspective_b="",
            status="family",
            intensity=5,
            metadata={"kinship": {"of": kin.id, "new": new.id, "new_is": kinship}},
        ))


class WalkOnTool(Tool):
    """A walk-on: a minor person the scene needs (a leadsman, a clerk), with a
    name minted in Python and a record on disk, so the prose never has to
    invent one. A live Opus run (2026-11-06) named three walk-ons the
    generator never minted ("Mr Harker's at his figures"). One person per
    role: asking again for a role the story already has returns that person,
    so the same leadsman comes back in every scene."""

    def __init__(self, character_tool: "CharacterGenerateTool"):
        super().__init__(
            name="character.walk_on",
            description=(
                "Get a walk-on for this scene: a minor person who speaks, is "
                "addressed or is named (a leadsman, a clerk, a guard). The name "
                "is generated and the person is saved. A role the story already "
                "has returns that same person, so call it again whenever that "
                "role appears."
            ),
            parameters={
                "role": {
                    "type": "string",
                    "description": "The walk-on's job in one to three words, e.g. 'leadsman', 'master's mate', 'harbour clerk'. Not a sentence about the scene.",
                },
                "gender": {
                    "type": "string",
                    "enum": ["male", "female"],
                    "description": "REQUIRED. Recorded with the generated name.",
                },
                "age_group": {
                    "type": "string",
                    "enum": ["young", "adult", "old"],
                    "description": "REQUIRED. young (up to about 30), adult (about 30 to 60) or old (over about 60).",
                },
                "affiliation": {
                    "type": "string",
                    "description": (
                        "The realm or people of the place the scene happens, by "
                        "name. When the world's languages were imported, the "
                        "walk-on's name comes from that people's own tongue."
                    ),
                    "optional": True,
                },
            },
        )
        self.character_tool = character_tool
        self.memory_manager = character_tool.memory_manager

    # Where a planner's role sentence stops being the job: "passing
    # maintenance clerk who notices the lockout", "file clerk or copy
    # assistant needed for the brig" (2026-12-12 rehearsal: seven "passing
    # maintenance clerks", each a new person, because every role was a
    # different sentence).
    _ROLE_CUT = re.compile(
        r"\s*[,;(]|\s+(?:who|which|that|or|and|if|needed|for|to|at|in|on|with|from)(?![\w-])",
        re.I)
    # Words that say when or how the person shows up, not what they are.
    _ROLE_DROP = {"passing", "brief", "briefly", "early", "morning", "late",
                  "night", "nearby", "another", "other", "second", "new",
                  "random", "unnamed", "minor", "background"}

    @classmethod
    def _short_role(cls, role: str) -> str:
        """The job alone, as written: 'passing maintenance clerk who ...' ->
        'maintenance clerk'. Falls back to the whole role if nothing is left."""
        text = re.sub(r"^\s*(?:the|a|an)\s+", "", (role or "").strip(), flags=re.I)
        head = cls._ROLE_CUT.split(text, maxsplit=1)[0].strip()
        words = [w for w in head.split()
                 if re.sub(r"[^a-z]", "", w.lower()) not in cls._ROLE_DROP
                 and not all(re.sub(r"[^a-z]", "", p) in cls._ROLE_DROP
                             for p in w.lower().split("-"))]
        return " ".join(words) or (role or "").strip()

    @classmethod
    def _role_key(cls, role: str) -> str:
        key = re.sub(r"[^a-z' ]+", " ", cls._short_role(role).lower())
        key = re.sub(r"^(?:the|a|an)\s+", "", key.strip())
        return re.sub(r"\s+", " ", key).strip()

    @staticmethod
    def _same_role(a: str, b: str) -> bool:
        """One key ends the other on a word boundary: 'watchman' is the
        'doorway watchman', 'clerk' is the 'file clerk'."""
        if not a or not b:
            return False
        short, long_ = sorted((a, b), key=len)
        return long_ == short or long_.endswith(" " + short)

    def _people_of(self, affiliation: Optional[str]) -> str:
        gen = getattr(self.character_tool, "name_generator", None)
        if not gen or not (affiliation or "").strip():
            return ""
        return gen.resolve_people(affiliation) or ""

    def execute(self, role: str, gender: Optional[str] = None,
                age_group: Optional[str] = None,
                affiliation: Optional[str] = None) -> Dict[str, Any]:
        from novel_agent.agent.name_hygiene import require_age_group, require_gender
        key = self._role_key(role)
        if not key:
            raise ValueError("character.walk_on: a walk-on needs a role, e.g. 'leadsman'.")
        # One person per role and people: the harbour clerk of one realm is
        # not the harbour clerk of another (2026-11-07, Ed: walk-ons should
        # come from the local language).
        people = self._people_of(affiliation)
        for cid in sorted(self.memory_manager.list_characters()):
            c = self.memory_manager.load_character(cid)
            c_people = ((c.metadata or {}).get("worldgen") or {}).get("people", "") if c else ""
            if (c and (c.metadata or {}).get("walk_on")
                    and self._same_role(self._role_key(c.role), key)
                    and c_people == people):
                return {"success": True, "character_id": c.id, "name": c.full_name,
                        "gender": c.gender, "age_group": c.age_group, "role": c.role,
                        "existing": True}
        # A walk-on's facts are required exactly like any character's.
        require_gender(gender, "character.walk_on")
        require_age_group(age_group, "character.walk_on")
        extra = {"affiliation": affiliation.strip()} if (affiliation or "").strip() else {}
        short = self._short_role(role)
        out = self.character_tool.execute(
            role=short, description=f"A walk-on: the {key}.",
            gender=gender, age_group=age_group, **extra)
        c = self.memory_manager.load_character(out["character_id"])
        if c is not None and not out.get("duplicate"):
            c.metadata = dict(c.metadata or {}, walk_on=True)
            self.memory_manager.save_character(c)
        out["role"] = short
        out["existing"] = False
        return out


# What a new character can be to an existing one. Each shares the family name.
KINSHIPS = ("sibling", "parent", "child")
KINSHIP_LABELS = {"sibling": "siblings", "parent": "parent and child",
                  "child": "parent and child"}


class LocationGenerateTool(Tool):
    """Create a new location."""
    
    def __init__(self, memory_manager: MemoryManager, vector_store: VectorStore, name_generator=None, genre: str = "scifi"):
        super().__init__(
            name="location.generate",
            description=(
                "Create a new location. A town, village, ship or other whole place "
                "gets a system-generated proper name; supply an optional 'descriptor' "
                "common noun (e.g. 'town', 'spaceport') plus a description. A room or "
                "building inside a place gives 'within' (that place's id) and a "
                "'descriptor', and is called by what it is ('the harbour office in "
                "Corgate'), never given a proper name."
            ),
            parameters={
                "descriptor": {
                    "type": "string",
                    "description": (
                        "Optional common-noun type for the place (e.g. 'town', "
                        "'tavern', 'harbour office'). Needed with 'within'. A room "
                        "or office is always named by this, not given a proper name."
                    ),
                    "optional": True
                },
                "within": {
                    "type": "string",
                    "description": (
                        "Optional exact id (e.g. L003) of an existing location this "
                        "one is inside: the town a building stands in, the building "
                        "a room is in. The new location is then named by its "
                        "descriptor."
                    ),
                    "optional": True
                },
                "description": {
                    "type": "string",
                    "description": "Brief location description"
                },
                "atmosphere": {
                    "type": "string",
                    "description": "Mood/feeling of the location",
                    "optional": True
                },
                "features": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Notable features",
                    "optional": True
                },
                "affiliation": {
                    "type": "string",
                    "description": (
                        "Optional realm or faction whose land this is, by name. "
                        "When the world's languages were imported, the name is one "
                        "of that people's own place names."
                    ),
                    "optional": True
                }
            }
        )
        self.memory_manager = memory_manager
        self.vector_store = vector_store
        self.name_generator = name_generator
        self.genre = genre
        self._seed_used_places()

    def _seed_used_places(self) -> None:
        """Mark existing location names as taken so the generator won't reuse them."""
        if not self.name_generator:
            return
        for lid in self.memory_manager.list_locations():
            existing = self.memory_manager.load_location(lid)
            if existing:
                self.name_generator.register_used_place(existing.name)

    def execute(self, description: str,
                descriptor: Optional[str] = None,
                name: Optional[str] = None,
                atmosphere: Optional[str] = None,
                features: Optional[List[str]] = None,
                affiliation: Optional[str] = None,
                within: Optional[str] = None) -> Dict[str, Any]:
        """Create a new location.

        A location ``within`` another one, or whose descriptor is a part of a
        building (an office, a room, a cellar), is named by its descriptor and
        takes no proper name (``tools/place_kinds.py``). A ``within`` id with no
        record is refused and nothing is saved.

        The canonical proper name is system-generated from an optional
        ``descriptor`` common noun. Any ``name`` passed by the LLM is ignored
        when a generator is available. ``affiliation`` names the people whose
        land it is; with imported languages the name is one of theirs.

        Returns:
            Success status and location ID
        """
        metadata: Dict[str, Any] = {}
        affiliation = (affiliation or "").strip()
        if affiliation:
            metadata["affiliation"] = affiliation
        within = (within or "").strip()
        if within:
            if not self.memory_manager.load_location(within):
                return {"success": False,
                        "error": f"within: no location {within!r}; give the exact id of an existing location"}
            if not kind_name(descriptor):
                return {"success": False,
                        "error": "within needs a descriptor, the kind of place it is (e.g. 'harbour office')"}
            metadata["within"] = within
        if named_by_kind(descriptor, within):
            loc_name = kind_name(descriptor)
            metadata["named_by_kind"] = True
        elif self.name_generator:
            extra = {"affiliation": affiliation} if affiliation else {}
            place = self.name_generator.generate_place_name(
                descriptor=descriptor, genre=self.genre, **extra)
            loc_name = place["full_name"]
            if place.get("source") == "place_list":
                metadata["place_list"] = {"name": place["root"], "about": place.get("about", "")}
            if place.get("people"):
                metadata["worldgen"] = {
                    "realm_id": place["people"],
                    "language": place.get("language", ""),
                    "name_meaning": place.get("meaning", ""),
                }
        else:
            loc_name = (name or descriptor or "Unnamed Location").strip()

        # Dedup against existing locations (case-insensitive). A place named by
        # its kind is the same place only inside the same place: every town
        # may have its own harbour office.
        for lid in self.memory_manager.list_locations():
            existing = self.memory_manager.load_location(lid)
            if (existing and (existing.name or "").strip().lower() == loc_name.lower()
                    and (not metadata.get("named_by_kind") or within_of(existing) == (within or None))):
                return {
                    "success": True,
                    "location_id": lid,
                    "name": existing.name,
                    "duplicate": True,
                    "message": f"Location '{existing.name}' already exists as {lid}"
                }

        location_id = self.memory_manager.generate_id("location")
        location = Location(
            id=location_id,
            name=loc_name,
            description=description,
            atmosphere=atmosphere or "",
            features=features or [],
            metadata=metadata,
        )
        self.memory_manager.save_location(location)
        self.vector_store.index_location(location)

        result = {
            "success": True,
            "location_id": location_id,
            "name": loc_name
        }
        if metadata.get("named_by_kind"):
            result["shown_as"] = place_label(self.memory_manager, location)
        return result


class RelationshipCreateTool(Tool):
    """Create a new relationship between two characters."""
    
    def __init__(self, memory_manager: MemoryManager):
        super().__init__(
            name="relationship.create",
            description="Create a new relationship between two characters",
            parameters={
                "character_a": {
                    "type": "string",
                    "description": "First character's exact id (e.g. C000), an existing character"
                },
                "character_b": {
                    "type": "string",
                    "description": "Second character's exact id, an existing character; a character created in this same plan has no id yet, so it cannot be named here"
                },
                "relationship_type": {
                    "type": "string",
                    "description": "Type of relationship (mentor-student, friends, rivals, enemies, family, romantic, etc.)"
                },
                "perspective_a": {
                    "type": "string",
                    "description": "How character_a views character_b"
                },
                "perspective_b": {
                    "type": "string",
                    "description": "How character_b views character_a"
                },
                "status": {
                    "type": "string",
                    "description": "Relationship status (neutral, close, strained, hostile, etc.)",
                    "optional": True
                },
                "intensity": {
                    "type": "integer",
                    "description": "Importance 0-10 (default: 5)",
                    "optional": True
                }
            }
        )
        self.memory_manager = memory_manager
    
    def execute(self, character_a: str, character_b: str, relationship_type: str,
                perspective_a: str, perspective_b: str,
                status: str = "neutral", intensity: int = 5) -> Dict[str, Any]:
        """Create a new relationship.
        
        Args:
            character_a: First character ID
            character_b: Second character ID
            relationship_type: Type of relationship
            perspective_a: How A views B
            perspective_b: How B views A
            status: Relationship status
            intensity: Importance 0-10
        
        Returns:
            Success status and relationship ID
        """
        # Both ends must be real characters. Planners write placeholders for
        # characters created in the same plan ("<brother_id>", "{captain_id}",
        # "Yusuf"): seven runs out of thirty stored relationships to nobody
        # (2026-11-05). Nothing is saved for an id with no record.
        missing = [c for c in (character_a, character_b)
                   if not re.fullmatch(r"C\d{3,}", str(c or ""))
                   or self.memory_manager.load_character(str(c)) is None]
        if missing:
            return {
                "success": False,
                "error": (f"No character has the id {', '.join(map(repr, missing))}; "
                          "nothing was recorded. Use the exact id of an existing "
                          "character. For a relative, pass kin_of and kinship to "
                          "character.generate instead."),
            }

        # Check if relationship already exists
        existing = self.memory_manager.get_relationship_between(character_a, character_b)
        if existing:
            return {
                "success": False,
                "error": f"Relationship already exists: {existing.id}"
            }
        
        # Generate ID
        relationship_id = self.memory_manager.generate_id("relationship")
        
        # Create relationship
        relationship = RelationshipGraph(
            id=relationship_id,
            character_a=character_a,
            character_b=character_b,
            relationship_type=relationship_type,
            perspective_a=perspective_a,
            perspective_b=perspective_b,
            status=status,
            intensity=intensity
        )
        
        # Save to disk
        self.memory_manager.add_relationship(relationship)
        
        return {
            "success": True,
            "relationship_id": relationship_id
        }


class RelationshipUpdateTool(Tool):
    """Update an existing relationship."""
    
    def __init__(self, memory_manager: MemoryManager):
        super().__init__(
            name="relationship.update",
            description="Update an existing relationship between two characters",
            parameters={
                "character_a": {
                    "type": "string",
                    "description": "First character ID"
                },
                "character_b": {
                    "type": "string",
                    "description": "Second character ID"
                },
                "status": {
                    "type": "string",
                    "description": "New status",
                    "optional": True
                },
                "event": {
                    "type": "string",
                    "description": "Description of what happened",
                    "optional": True
                },
                "scene_id": {
                    "type": "string",
                    "description": "Scene where this occurred",
                    "optional": True
                },
                "intensity": {
                    "type": "integer",
                    "description": "New intensity level 0-10",
                    "optional": True
                }
            }
        )
        self.memory_manager = memory_manager
    
    def execute(self, character_a: str, character_b: str,
                status: Optional[str] = None, event: Optional[str] = None,
                scene_id: Optional[str] = None, intensity: Optional[int] = None,
                tick: Optional[int] = None) -> Dict[str, Any]:
        """Update a relationship.
        
        Args:
            character_a: First character ID
            character_b: Second character ID
            status: New status
            event: Event description
            scene_id: Scene ID
            intensity: New intensity
            tick: Current tick number
        
        Returns:
            Success status
        """
        # Find relationship
        relationship = self.memory_manager.get_relationship_between(character_a, character_b)
        if not relationship:
            return {
                "success": False,
                "error": f"No relationship found between {character_a} and {character_b}"
            }
        
        # Build changes dict
        changes = {}
        if status is not None:
            changes["status"] = status
        if intensity is not None:
            changes["intensity"] = intensity
        
        # Update relationship
        if changes:
            self.memory_manager.update_relationship(relationship.id, changes)
        
        # Add history entry if event provided
        if event and scene_id and tick is not None:
            status_change = f"{relationship.status} -> {status}" if status else None
            self.memory_manager.add_relationship_history(
                relationship.id, tick, scene_id, event, status_change
            )
        
        return {
            "success": True,
            "relationship_id": relationship.id,
            "updated": True
        }


class RelationshipQueryTool(Tool):
    """Query relationships for a character."""
    
    def __init__(self, memory_manager: MemoryManager):
        super().__init__(
            name="relationship.query",
            description="Query relationships for a character to understand social dynamics",
            parameters={
                "character_id": {
                    "type": "string",
                    "description": "Character to query relationships for"
                },
                "status_filter": {
                    "type": "string",
                    "description": "Optional filter by status (e.g., strained, hostile)",
                    "optional": True
                }
            }
        )
        self.memory_manager = memory_manager
    
    def execute(self, character_id: str, 
                status_filter: Optional[str] = None) -> Dict[str, Any]:
        """Query relationships for a character.
        
        Args:
            character_id: Character ID
            status_filter: Optional status filter
        
        Returns:
            List of relationships from character's perspective
        """
        relationships = self.memory_manager.get_character_relationships(character_id)
        
        # Filter by status if requested
        if status_filter:
            relationships = [r for r in relationships if r.status == status_filter]
        
        # Format results from character's perspective
        formatted = []
        for rel in relationships:
            other_char_id = rel.get_other_character(character_id)
            your_view = rel.get_perspective(character_id)
            
            # Load other character to get name
            other_char = self.memory_manager.load_character(other_char_id)
            other_char_name = other_char.name if other_char else other_char_id
            
            formatted.append({
                "character_id": other_char_id,
                "character_name": other_char_name,
                "relationship_type": rel.relationship_type,
                "status": rel.status,
                "your_view": your_view,
                "intensity": rel.intensity
            })
        
        return {
            "success": True,
            "relationships": formatted,
            "count": len(formatted)
        }


class FactionGenerateTool(Tool):
    """Create a new faction/organization entity."""
    
    def __init__(self, memory_manager: MemoryManager, vector_store: VectorStore, name_generator=None, genre: str = "scifi"):
        super().__init__(
            name="faction.generate",
            description="Create a new faction (organization) with core attributes",
            parameters={
                "name": {"type": "string", "description": "Faction name", "optional": True},
                "org_type": {"type": "string", "description": "Type (corporate, government, guild, etc.)"},
                "summary": {"type": "string", "description": "1-2 sentence summary"},
                "mandate_objectives": {"type": "array", "items": {"type": "string"}, "optional": True},
                "influence_domains": {"type": "array", "items": {"type": "string"}, "optional": True},
                "assets_resources": {"type": "array", "items": {"type": "string"}, "optional": True},
                "methods_tactics": {"type": "array", "items": {"type": "string"}, "optional": True},
                "stance_by_character": {"type": "object", "description": "Initial stances by character id", "optional": True},
                "importance": {"type": "string", "description": "low|medium|high|critical", "optional": True},
                "tags": {"type": "array", "items": {"type": "string"}, "optional": True}
            }
        )
        self.memory_manager = memory_manager
        self.vector_store = vector_store
        self.name_generator = name_generator
        self.genre = genre
    
    def execute(
        self,
        org_type: str,
        summary: str,
        name: Optional[str] = None,
        mandate_objectives: Optional[List[str]] = None,
        influence_domains: Optional[List[str]] = None,
        assets_resources: Optional[List[str]] = None,
        methods_tactics: Optional[List[str]] = None,
        stance_by_character: Optional[Dict[str, str]] = None,
        importance: Optional[str] = None,
        tags: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        faction_id = self.memory_manager.generate_id("faction")

        # If no explicit name provided, optionally use the local name generator
        # to create a more varied faction name. Fall back to the generic
        # Faction_<id> pattern if no generator is available.
        final_name = name
        if not final_name and self.name_generator:
            # A faction is not a person: its name is a family name from the
            # story's bank ("Ashford"), with no gender asked for or recorded.
            # It used to mint a whole person's name for a random gender.
            final_name = self.name_generator.generate_surname(genre=self.genre)

        if not final_name:
            final_name = f"Faction_{faction_id}"

        faction = Faction(
            id=faction_id,
            name=final_name,
            org_type=org_type,
            summary=summary,
            mandate_objectives=mandate_objectives or [],
            influence_domains=influence_domains or [],
            assets_resources=assets_resources or [],
            methods_tactics=methods_tactics or [],
            stance_by_character=stance_by_character or {},
            importance=importance or "medium",
            tags=tags or []
        )
        self.memory_manager.save_faction(faction)
        self.vector_store.index_faction(faction)
        return {"success": True, "faction_id": faction_id, "name": faction.name}


class FactionUpdateTool(Tool):
    """Update an existing faction."""
    def __init__(self, memory_manager: MemoryManager, vector_store: VectorStore):
        super().__init__(
            name="faction.update",
            description="Update fields on a faction (e.g., stances, assets, methods)",
            parameters={
                "id": {"type": "string", "description": "Faction ID (e.g., F0)"},
                "changes": {"type": "object", "description": "Partial fields to update"}
            }
        )
        self.memory_manager = memory_manager
        self.vector_store = vector_store
    
    def execute(self, id: str, changes: Dict[str, Any]) -> Dict[str, Any]:
        self.memory_manager.update_faction(id, changes)
        faction = self.memory_manager.load_faction(id)
        if faction:
            self.vector_store.index_faction(faction)
        return {"success": True, "faction_id": id}


class FactionQueryTool(Tool):
    """Query factions using semantic search and simple filters."""
    def __init__(self, memory_manager: MemoryManager, vector_store: VectorStore):
        super().__init__(
            name="faction.query",
            description="Search for factions by natural language and optional filters",
            parameters={
                "query": {"type": "string", "description": "Search query", "optional": True},
                "org_type": {"type": "string", "description": "Filter by org type (corporate, government, etc.)", "optional": True},
                "tags": {"type": "array", "items": {"type": "string"}, "description": "Require these tags (all must match)", "optional": True},
                "importance": {"type": "string", "description": "Filter by importance (low|medium|high|critical)", "optional": True},
                "name_contains": {"type": "string", "description": "Substring to match in name (case-insensitive)", "optional": True},
                "limit": {"type": "integer", "description": "Max results (default: 5)", "optional": True}
            }
        )
        self.memory_manager = memory_manager
        self.vector_store = vector_store
    
    def execute(
        self,
        query: Optional[str] = None,
        org_type: Optional[str] = None,
        tags: Optional[List[str]] = None,
        importance: Optional[str] = None,
        name_contains: Optional[str] = None,
        limit: int = 5
    ) -> Dict[str, Any]:
        q = query or "faction"
        # Fetch a few more to allow filtering, then trim
        raw_results = self.vector_store.search(q, entity_types=["faction"], limit=max(limit * 3, 10))
        filtered = []
        for r in raw_results:
            meta = r.get("metadata", {})
            # org_type filter
            if org_type and meta.get("org_type") != org_type:
                continue
            # importance filter
            if importance and meta.get("importance") != importance:
                continue
            # tags filter (all required tags must be present)
            if tags:
                raw = meta.get("tags") or ""
                entity_tags = set([t for t in raw.split("|") if t])
                if not set(tags).issubset(entity_tags):
                    continue
            # name_contains filter
            if name_contains:
                name_val = (meta.get("name") or "").lower()
                if name_contains.lower() not in name_val:
                    continue
            filtered.append(r)
        # Sort by relevance score desc (vector_store provides distance asc)
        filtered.sort(key=lambda x: x.get("relevance_score", 0.0), reverse=True)
        trimmed = filtered[:limit]
        formatted = []
        for r in trimmed:
            meta = r.get("metadata", {})
            raw_tags = meta.get("tags") or ""
            tag_list = [t for t in raw_tags.split("|") if t]
            formatted.append({
                "faction_id": r.get("entity_id"),
                "name": meta.get("name", ""),
                "org_type": meta.get("org_type", ""),
                "importance": meta.get("importance", ""),
                "tags": tag_list,
                "relevance_score": round(r.get("relevance_score", 0.0), 2)
            })
        return {"success": True, "results": formatted, "count": len(formatted)}
