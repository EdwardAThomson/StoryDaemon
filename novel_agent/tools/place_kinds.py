"""Rooms and buildings are called by what they are, inside a named place.

A town gets a proper name; the harbour office in it does not. Before this,
``location.generate`` gave every location a town-style name, so a single room
became "Cashold" (2026-12-11, story-program step 3) or "Duncastle Keep harbour
office", and with an author's place list every room used up a town's name.

Two rules decide it, both in Python:

- a location created ``within`` another one is named by its descriptor
  ("harbour office") and shown as "the harbour office in Corgate";
- a descriptor whose last word is a part of a building (``ROOM_WORDS``: office,
  room, cellar, kitchen...) is named by its descriptor even when the planner
  gave no ``within``, so a room never takes a town's name.

Everything else keeps a generated proper name, as before. Pure and stdlib-only.
"""

from typing import Optional

# The last word of a descriptor that makes it part of a building. Words that
# are as often a whole named place (hall, house, inn, church, castle) are left
# out on purpose: "Thornfield Hall" is a proper name, "the harbour office" is not.
ROOM_WORDS = frozenset({
    "office", "room", "rooms", "chamber", "chambers", "cellar", "cellars", "attic",
    "loft", "garret", "kitchen", "kitchens", "parlour", "parlor", "study",
    "library", "pantry", "scullery", "larder", "vestry", "sacristy", "cabin",
    "cell", "corridor", "passage", "hallway", "stair", "stairs", "staircase",
    "stairwell", "landing", "gallery", "galley", "wardroom", "bedroom",
    "bedchamber", "dormitory", "storeroom", "vault", "crypt", "closet",
    "counter", "lobby", "anteroom", "antechamber", "workroom", "nursery",
    "schoolroom", "taproom", "washroom", "privy", "gunroom", "boardroom",
})

# How many enclosing places a label names ("the desk room in the custom house
# in Corgate"); deeper nesting stops there rather than run on.
LABEL_DEPTH = 3


def kind_name(descriptor: Optional[str]) -> str:
    """The descriptor as a common noun: lower case, single spaces."""
    return " ".join((descriptor or "").lower().split())


def is_room_word(descriptor: Optional[str]) -> bool:
    """True when the descriptor's last word is a part of a building."""
    words = kind_name(descriptor).split()
    return bool(words) and words[-1] in ROOM_WORDS


def named_by_kind(descriptor: Optional[str], within: Optional[str]) -> bool:
    """Whether a new location takes its descriptor as its name, not a proper name."""
    if not kind_name(descriptor):
        return False
    return bool(within) or is_room_word(descriptor)


def within_of(location) -> Optional[str]:
    """The id of the place a location sits in, if recorded."""
    meta = getattr(location, "metadata", None) or {}
    value = meta.get("within")
    return str(value) if value else None


def place_label(memory, location, depth: int = LABEL_DEPTH) -> str:
    """How a location is shown to the planner and the writer.

    A proper-named place is its name. A place named by its kind reads "the
    harbour office", followed by "in <the place it sits in>" when one is
    recorded, so the writer is told where it is rather than given a room as if
    it were a town.
    """
    meta = getattr(location, "metadata", None) or {}
    name = getattr(location, "name", "") or ""
    label = f"the {name}" if meta.get("named_by_kind") else name
    parent_id = within_of(location)
    if parent_id and depth > 1:
        try:
            parent = memory.load_location(parent_id)
        except Exception:
            parent = None
        if parent is not None:
            label += " in " + place_label(memory, parent, depth - 1)
    return label
