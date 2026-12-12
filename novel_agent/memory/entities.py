"""Entity dataclasses for memory system."""

from dataclasses import dataclass, field, asdict
from typing import List, Dict, Any, Optional
from datetime import datetime


# ============================================================================
# Helper Classes
# ============================================================================

@dataclass
class PhysicalTraits:
    """Physical characteristics of a character."""
    age: Optional[int] = None
    appearance: str = ""
    distinctive_features: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PhysicalTraits":
        return cls(**data)


# ============================================================================
# Faction Entity (Organizations/Groups)
# ============================================================================

@dataclass
class Faction:
    """Organizational entity to ground groups (corporate, guild, agency, etc.)."""
    id: str
    type: str = "faction"
    created_at: str = ""
    updated_at: str = ""

    # Core identity
    name: str = ""
    org_type: str = "other"  # corporate | government | guild | criminal | cult | ai_collective | syndicate | consortium | other
    summary: str = ""

    # Capabilities and position
    mandate_objectives: List[str] = field(default_factory=list)
    influence_domains: List[str] = field(default_factory=list)
    assets_resources: List[str] = field(default_factory=list)
    methods_tactics: List[str] = field(default_factory=list)

    # Relations
    stance_by_character: Dict[str, str] = field(default_factory=dict)  # char_id -> friendly|neutral|hostile|exploitative|unknown
    relationships: Dict[str, str] = field(default_factory=dict)  # faction_id -> ally|rival|parent|subsidiary|unknown

    # Meta
    importance: str = "medium"  # low|medium|high|critical
    tags: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.utcnow().isoformat() + "Z"
        if not self.updated_at:
            self.updated_at = self.created_at

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Faction":
        return cls(**data)


@dataclass
class Personality:
    """Personality traits and motivations."""
    core_traits: List[str] = field(default_factory=list)
    fears: List[str] = field(default_factory=list)
    desires: List[str] = field(default_factory=list)
    flaws: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Personality":
        return cls(**data)


@dataclass
class Relationship:
    """Relationship between a character and another character."""
    character_id: str
    relationship_type: str  # mentor, friend, rival, enemy, family, etc.
    status: str  # close, strained, hostile, unknown, etc.
    description: str
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Relationship":
        return cls(**data)


@dataclass
class CurrentState:
    """Current state of a character."""
    location_id: Optional[str] = None
    emotional_state: str = ""
    physical_state: str = ""
    inventory: List[str] = field(default_factory=list)
    goals: List[str] = field(default_factory=list)
    beliefs: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CurrentState":
        return cls(**data)


@dataclass
class HistoryEntry:
    """History entry for tracking entity changes over time."""
    tick: int
    scene_id: str
    changes: Dict[str, Any]
    summary: str
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "HistoryEntry":
        return cls(**data)


@dataclass
class SensoryDetails:
    """Sensory details for a location."""
    visual: str = ""
    auditory: str = ""
    olfactory: str = ""
    tactile: str = ""
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SensoryDetails":
        return cls(**data)


@dataclass
class LocationConnection:
    """Connection between locations."""
    location_id: str
    connection_type: str  # adjacent, distant, portal, hidden, etc.
    description: str
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "LocationConnection":
        return cls(**data)


@dataclass
class LocationState:
    """Current state of a location."""
    tension_level: int = 0  # 0-10 scale
    time_of_day: str = ""
    weather: str = ""
    occupants: List[str] = field(default_factory=list)  # Character IDs
    notable_objects: List[str] = field(default_factory=list)
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "LocationState":
        return cls(**data)


@dataclass
class RelationshipHistoryEntry:
    """History entry for relationship changes."""
    tick: int
    scene_id: str
    event: str
    status_change: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RelationshipHistoryEntry":
        return cls(**data)


# ============================================================================
# Main Entity Classes
# ============================================================================

@dataclass
class Character:
    """Character entity with full attributes."""
    id: str
    type: str = "character"
    created_at: str = ""
    updated_at: str = ""
    
    # Name fields
    first_name: str = ""
    family_name: str = ""
    title: str = ""  # Dr., Captain, Lord, etc.
    nicknames: List[str] = field(default_factory=list)  # Informal names
    # Recorded with the name when the generator mints it (male | female), so
    # the writer and planner read it as fact. "" on legacy records and on a
    # name the author typed with nothing saying which.
    gender: str = ""
    # How the character speaks: one of agent/personas.py's personas (grumbler,
    # worrier, ...), picked by Python from the id when the character is
    # created, never by the model. "" on records made before 2026-11-04.
    persona: str = ""
    # young | adult | old, recorded when the character is created (required,
    # like gender). It decides which personas fit. "" on older records.
    age_group: str = ""
    
    role: str = ""  # protagonist, antagonist, supporting, minor
    description: str = ""
    physical_traits: PhysicalTraits = field(default_factory=PhysicalTraits)
    personality: Personality = field(default_factory=Personality)
    relationships: List[Relationship] = field(default_factory=list)
    current_state: CurrentState = field(default_factory=CurrentState)
    backstory: str = ""
    history: List[HistoryEntry] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    # NEW: Goal hierarchy (Phase 7A.2)
    immediate_goals: List[str] = field(default_factory=list)  # "Fix the antenna"
    arc_goal: Optional[str] = None  # "Overcome isolation and trust others"
    story_goal: Optional[str] = None  # "Make contact with alien intelligence"
    
    # NEW: Goal tracking
    goal_progress: Dict[str, float] = field(default_factory=dict)  # goal -> progress (0.0-1.0)
    goals_completed: List[str] = field(default_factory=list)
    goals_abandoned: List[str] = field(default_factory=list)
    
    @property
    def full_name(self) -> str:
        """Get full name with title if present."""
        parts = []
        if self.title:
            parts.append(self.title)
        if self.first_name:
            parts.append(self.first_name)
        if self.family_name:
            parts.append(self.family_name)
        return " ".join(parts) if parts else "Unnamed"
    
    @property
    def pronouns(self) -> str:
        """"he/him", "she/her", or "" when the gender is not recorded."""
        return {"male": "he/him", "female": "she/her"}.get((self.gender or "").lower(), "")

    @property
    def display_name(self) -> str:
        """Get name for prose (first name, or full name if no first name)."""
        return self.first_name if self.first_name else self.full_name
    
    @property
    def name(self) -> str:
        """Backward compatibility property."""
        return self.full_name
    
    def __post_init__(self):
        """Set timestamps and handle migration."""
        if not self.created_at:
            self.created_at = datetime.utcnow().isoformat() + "Z"
        if not self.updated_at:
            self.updated_at = self.created_at
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        data = asdict(self)
        # Convert nested objects
        if isinstance(self.physical_traits, PhysicalTraits):
            data['physical_traits'] = self.physical_traits.to_dict()
        if isinstance(self.personality, Personality):
            data['personality'] = self.personality.to_dict()
        if isinstance(self.current_state, CurrentState):
            data['current_state'] = self.current_state.to_dict()
        data['relationships'] = [r.to_dict() if isinstance(r, Relationship) else r for r in self.relationships]
        data['history'] = [h.to_dict() if isinstance(h, HistoryEntry) else h for h in self.history]
        return data
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Character":
        """Create from dictionary with migration support."""
        # Migrate old 'name' field to first_name/family_name
        if 'name' in data and not data.get('first_name'):
            old_name = data.pop('name')
            # Try to split intelligently
            parts = old_name.strip().split()
            if len(parts) >= 2:
                data['first_name'] = parts[0]
                data['family_name'] = ' '.join(parts[1:])
            elif len(parts) == 1:
                data['first_name'] = parts[0]
        
        # Migrate old 'aliases' to 'nicknames'
        if 'aliases' in data and not data.get('nicknames'):
            data['nicknames'] = data.pop('aliases')
        
        # Convert nested objects
        if 'physical_traits' in data and isinstance(data['physical_traits'], dict):
            data['physical_traits'] = PhysicalTraits.from_dict(data['physical_traits'])
        if 'personality' in data and isinstance(data['personality'], dict):
            data['personality'] = Personality.from_dict(data['personality'])
        if 'current_state' in data and isinstance(data['current_state'], dict):
            data['current_state'] = CurrentState.from_dict(data['current_state'])
        if 'relationships' in data:
            data['relationships'] = [
                Relationship.from_dict(r) if isinstance(r, dict) else r 
                for r in data['relationships']
            ]
        if 'history' in data:
            data['history'] = [
                HistoryEntry.from_dict(h) if isinstance(h, dict) else h 
                for h in data['history']
            ]
        return cls(**data)


@dataclass
class Location:
    """Location entity with full attributes."""
    id: str
    type: str = "location"
    created_at: str = ""
    updated_at: str = ""
    name: str = ""
    aliases: List[str] = field(default_factory=list)
    description: str = ""
    atmosphere: str = ""
    sensory_details: SensoryDetails = field(default_factory=SensoryDetails)
    features: List[str] = field(default_factory=list)
    connections: List[LocationConnection] = field(default_factory=list)
    current_state: LocationState = field(default_factory=LocationState)
    significance: str = ""
    history: List[HistoryEntry] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def __post_init__(self):
        """Set timestamps if not provided."""
        if not self.created_at:
            self.created_at = datetime.utcnow().isoformat() + "Z"
        if not self.updated_at:
            self.updated_at = self.created_at
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        data = asdict(self)
        if isinstance(self.sensory_details, SensoryDetails):
            data['sensory_details'] = self.sensory_details.to_dict()
        if isinstance(self.current_state, LocationState):
            data['current_state'] = self.current_state.to_dict()
        data['connections'] = [c.to_dict() if isinstance(c, LocationConnection) else c for c in self.connections]
        data['history'] = [h.to_dict() if isinstance(h, HistoryEntry) else h for h in self.history]
        return data
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Location":
        """Create from dictionary."""
        if 'sensory_details' in data and isinstance(data['sensory_details'], dict):
            data['sensory_details'] = SensoryDetails.from_dict(data['sensory_details'])
        if 'current_state' in data and isinstance(data['current_state'], dict):
            data['current_state'] = LocationState.from_dict(data['current_state'])
        if 'connections' in data:
            data['connections'] = [
                LocationConnection.from_dict(c) if isinstance(c, dict) else c 
                for c in data['connections']
            ]
        if 'history' in data:
            data['history'] = [
                HistoryEntry.from_dict(h) if isinstance(h, dict) else h 
                for h in data['history']
            ]
        return cls(**data)


@dataclass
class Scene:
    """Scene entity with metadata."""
    id: str
    type: str = "scene"
    created_at: str = ""
    tick: int = 0
    title: str = ""
    pov_character_id: str = ""
    location_id: str = ""
    markdown_file: str = ""
    word_count: int = 0
    summary: List[str] = field(default_factory=list)
    characters_present: List[str] = field(default_factory=list)
    key_events: List[str] = field(default_factory=list)
    emotional_beats: List[str] = field(default_factory=list)
    entities_created: List[str] = field(default_factory=list)
    entities_updated: List[str] = field(default_factory=list)
    open_loops_created: List[str] = field(default_factory=list)
    open_loops_resolved: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    # NEW: Tension tracking (Phase 7A.3)
    tension_level: Optional[int] = None  # 0-10 scale
    tension_category: Optional[str] = None  # calm, rising, high, climactic
    
    def __post_init__(self):
        """Set timestamp if not provided."""
        if not self.created_at:
            self.created_at = datetime.utcnow().isoformat() + "Z"
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Scene":
        """Create from dictionary."""
        return cls(**data)


@dataclass
class OpenLoop:
    """Open story loop (unresolved plot thread)."""
    id: str
    type: str = "open_loop"
    created_at: str = ""
    created_in_scene: str = ""
    # "expired" (Phase 3, Slice 0 follow-ups) is terminal-but-distinct from
    # "resolved": the loop was left open at story end, never answered on the page.
    status: str = "open"  # open, resolved, abandoned, expired
    category: str = ""  # mystery, relationship, goal, threat, etc.
    description: str = ""
    importance: str = "medium"  # low, medium, high, critical
    related_characters: List[str] = field(default_factory=list)
    related_locations: List[str] = field(default_factory=list)
    notes: str = ""
    resolved_in_scene: Optional[str] = None
    resolution_summary: Optional[str] = None
    
    # NEW: Tracking fields (Phase 7A.2)
    # KNOWN DEFECT: nothing writes scenes_mentioned or last_mentioned_tick, so
    # both are 0/None on every loop ever created, which is also why the tick
    # 10-15 goal promotion (needs 5+ mentions) can never fire. Left as-is by
    # the loop-aging Slice L1 decision; see ROADMAP.md.
    scenes_mentioned: int = 0  # How many scenes has this appeared in?
    last_mentioned_tick: Optional[int] = None
    is_story_goal: bool = False  # Promoted to main story goal?
    # Loop-aging gauge (Phase 3, loop-aging Slice L1). created_tick is the exact
    # birth tick, recorded at creation rather than inferred from created_in_scene;
    # horizon is the kind of question the loop asks ("scene" suspense, "arc" debt,
    # or the story's "throughline" restated), which is what keeps a payoff
    # pressure from aiming at questions the prose already walked past. Both
    # default None so legacy open_loops.json loads unchanged, and MemoryManager
    # backfills them on load (agent/loop_aging.py).
    created_tick: Optional[int] = None
    horizon: Optional[str] = None
    
    def __post_init__(self):
        """Set timestamp if not provided."""
        if not self.created_at:
            self.created_at = datetime.utcnow().isoformat() + "Z"
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "OpenLoop":
        """Create from dictionary."""
        return cls(**data)


@dataclass
class Thread:
    """Story thread (Phase 3, interleaving Slice T1): a first-class strand of story.

    Seeded from the free-text ``plot_threads`` labels beats already carry
    (docs/THREAD_INTERLEAVING_DESIGN.md section 6). Pure instrumentation in
    Slice T1: nothing reads the registry for decisions yet. ``name`` is the
    NORMALIZED form of the first label seen for the thread; ``labels`` keeps
    the raw variants that mapped to it, for the audit trail.
    """
    id: str
    type: str = "thread"
    created_at: str = ""
    name: str = ""  # normalized first-seen label (or "main" for the implicit thread)
    labels: List[str] = field(default_factory=list)  # raw label variants seen
    # The fallback thread scenes with no beat or no labels attribute to, so
    # the per-tick trace stays total.
    implicit: bool = False
    member_characters: List[str] = field(default_factory=list)
    home_locations: List[str] = field(default_factory=list)
    # Local tension trajectory: [tick, tension] pairs (tension may be null on
    # ticks with no tension signal, e.g. the first tick).
    tension_trace: List[List[Any]] = field(default_factory=list)
    # Consecutive scenes on this thread as of its last activity (the
    # whiplash-guard signal the design's run-length minimum will read).
    run_count: int = 0
    last_active_tick: Optional[int] = None
    beats_served: List[str] = field(default_factory=list)
    scene_ids: List[str] = field(default_factory=list)
    # Attribution-source counts (Phase 3, interleaving Slice T1.5: thread
    # identity grounding): how many scenes landed here by explicit beat
    # thread_id selection vs the T1 first-label fallback vs the implicit-main
    # fallback, so a validation run can measure selection adoption. Keys:
    # "selected", "label_fallback", "main". Empty on legacy registries and
    # when coherence.thread_identity is off.
    attribution_sources: Dict[str, int] = field(default_factory=dict)

    def __post_init__(self):
        """Set timestamp if not provided."""
        if not self.created_at:
            self.created_at = datetime.utcnow().isoformat() + "Z"

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Thread":
        """Create from dictionary."""
        return cls(**data)


@dataclass
class RelationshipGraph:
    """Relationship between two characters (bidirectional)."""
    id: str
    type: str = "relationship"
    created_at: str = ""
    updated_at: str = ""
    character_a: str = ""
    character_b: str = ""
    relationship_type: str = ""  # mentor-student, friends, rivals, enemies, family, romantic, etc.
    status: str = "neutral"  # close, strained, hostile, unknown, complicated, etc.
    perspective_a: str = ""  # How character_a views character_b
    perspective_b: str = ""  # How character_b views character_a
    intensity: int = 5  # 0-10 scale, how important this relationship is
    history: List[RelationshipHistoryEntry] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)
    
    def __post_init__(self):
        """Set timestamps if not provided."""
        if not self.created_at:
            self.created_at = datetime.utcnow().isoformat() + "Z"
        if not self.updated_at:
            self.updated_at = self.created_at
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        data = asdict(self)
        data['history'] = [h.to_dict() if isinstance(h, RelationshipHistoryEntry) else h for h in self.history]
        return data
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RelationshipGraph":
        """Create from dictionary."""
        if 'history' in data:
            data['history'] = [
                RelationshipHistoryEntry.from_dict(h) if isinstance(h, dict) else h 
                for h in data['history']
            ]
        return cls(**data)
    
    def involves_character(self, character_id: str) -> bool:
        """Check if this relationship involves the given character."""
        return character_id in (self.character_a, self.character_b)
    
    def get_other_character(self, character_id: str) -> Optional[str]:
        """Get the other character in the relationship."""
        if character_id == self.character_a:
            return self.character_b
        elif character_id == self.character_b:
            return self.character_a
        return None
    
    def get_perspective(self, character_id: str) -> Optional[str]:
        """Get the perspective from a specific character's viewpoint."""
        if character_id == self.character_a:
            return self.perspective_a
        elif character_id == self.character_b:
            return self.perspective_b
        return None


@dataclass
class Lore:
    """World rule or lore fact (Phase 7A.4).
    
    Tracks established world rules, constraints, and facts to maintain
    internal consistency across the emergent narrative.
    """
    id: str
    type: str = "lore"
    lore_type: str = ""  # "rule", "fact", "constraint", "capability", "limitation"
    content: str = ""  # The actual lore statement
    category: str = ""  # "magic", "technology", "society", "physics", "biology", etc.
    source_scene_id: str = ""  # Scene where this was established
    tick: int = 0
    importance: str = "normal"  # "critical", "important", "normal", "minor"
    tags: List[str] = field(default_factory=list)  # For categorization
    related_lore: List[str] = field(default_factory=list)  # IDs of related lore
    potential_contradictions: List[str] = field(default_factory=list)  # IDs of lore confirmed to contradict this item
    # Per-contradiction verdict records (Phase 1 detection; Phase 3 enforces on these).
    # Each entry: {"with": other_id, "canon": older_id, "reason": str, "detected_tick": int, "method": str}
    contradiction_details: List[Dict[str, Any]] = field(default_factory=list)
    # Phase 3 enforcement: "active" lore is canon; "disputed" lost a confirmed contradiction
    # (it is the newer item) and is filtered out of the context the planner sees.
    status: str = "active"  # "active" | "disputed"
    created_at: str = ""
    
    def __post_init__(self):
        """Set created_at if not provided."""
        if not self.created_at:
            self.created_at = datetime.utcnow().isoformat() + "Z"
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return asdict(self)
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Lore":
        """Create from dictionary."""
        return cls(**data)


@dataclass
class PlotBeat:
    """A single plot beat (factual event) for the plot outline layer."""
    id: str
    description: str
    characters_involved: List[str] = field(default_factory=list)
    location: Optional[str] = None
    plot_threads: List[str] = field(default_factory=list)
    # The ONE registry thread this beat serves (Phase 3, interleaving Slice
    # T1.5: thread identity grounding). Authored by selection from the prompt's
    # thread roster (an exact TH id, or "new: <name>" which the sanitizer
    # mints), never free-typed; mirrors novel_agent/plot/entities.py for the
    # same cls(**data) reason. None on legacy outlines and when
    # coherence.thread_identity is off. plot_threads stays as free-text color.
    thread_id: Optional[str] = None
    tension_target: Optional[int] = None  # 0-10 target tension level
    prerequisites: List[str] = field(default_factory=list)
    status: str = "pending"  # pending, in_progress, completed, skipped, abandoned
    created_at: str = ""
    executed_in_scene: Optional[str] = None
    execution_notes: str = ""

    # Verification metadata
    verification_score: Optional[float] = None  # 0.0-1.0 confidence score
    verification_method: Optional[str] = None   # trusted_planner, semantic, llm, manual

    # Rolling-horizon (Phase 2) bookkeeping; mirrors novel_agent/plot/entities.py
    # since both managers read/write the same plot_outline.json via cls(**data).
    abandoned_reason: str = ""
    revised_at_tick: Optional[int] = None

    # Contract conditions + evaluation record (Phase 3, contracts Slice 1);
    # mirrors novel_agent/plot/entities.py for the same cls(**data) reason.
    preconditions: List[Dict[str, Any]] = field(default_factory=list)
    postconditions: List[Dict[str, Any]] = field(default_factory=list)
    contract_results: Dict[str, Any] = field(default_factory=dict)
    # Did the beat's event happen on the page? (agent/beat_event.py, gauge only,
    # coherence.beat_event_check): {happened: yes|partly|no, quote, missing,
    # confirmed}. Recorded beside status; read by nothing that decides.
    event_check: Dict[str, Any] = field(default_factory=dict)

    # Metadata for validation / analysis
    advances_character_arcs: List[str] = field(default_factory=list)
    resolves_loops: List[str] = field(default_factory=list)
    # Loops the beat moves forward WITHOUT answering on the page (Phase 3,
    # Slice 0 follow-ups: the resolves-vs-advances reframe); mirrors
    # novel_agent/plot/entities.py for the same cls(**data) reason. Defaults
    # empty so legacy outlines load unchanged.
    advances_loops: List[str] = field(default_factory=list)
    creates_loops: List[str] = field(default_factory=list)

    def __post_init__(self):
        if not self.created_at:
            self.created_at = datetime.utcnow().isoformat() + "Z"

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PlotBeat":
        """Create from dictionary."""
        return cls(**data)


@dataclass
class PlotOutline:
    """Collection of plot beats and high-level arc metadata."""
    beats: List[PlotBeat] = field(default_factory=list)
    created_at: str = ""
    last_updated: str = ""
    current_arc: str = ""
    arc_progress: float = 0.0

    def __post_init__(self):
        now = datetime.utcnow().isoformat() + "Z"
        if not self.created_at:
            self.created_at = now
        if not self.last_updated:
            self.last_updated = self.created_at

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for JSON serialization."""
        return {
            "beats": [b.to_dict() for b in self.beats],
            "created_at": self.created_at,
            "last_updated": self.last_updated,
            "current_arc": self.current_arc,
            "arc_progress": self.arc_progress,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PlotOutline":
        """Create from dictionary."""
        beats_data = data.get("beats", [])
        beats = [PlotBeat.from_dict(b) for b in beats_data]
        return cls(
            beats=beats,
            created_at=data.get("created_at", ""),
            last_updated=data.get("last_updated", ""),
            current_arc=data.get("current_arc", ""),
            arc_progress=data.get("arc_progress", 0.0),
        )
