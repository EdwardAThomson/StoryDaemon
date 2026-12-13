"""The author's place list: the only place names a novel may use.

world-building writes the file (``worldgen names --real <culture> --kind place
--write-list places.txt``). The author deletes the lines they do not want, and
StoryDaemon then names every new location from what is left and from nothing
else: no coining, no genre bank, no language bank. When the list is used up the
tick fails and says so, rather than invent a name.

The file looks like this; only the ``[places]`` section is read, so a file that
also carries a people's ``[given]`` and ``[surnames]`` sections works too::

    # Place allow list for real:english
    [places]
    Acford          # founded as Ācford, "oak-tree ford"
    Acham           # founded as Āchām, "oak-tree homestead"

The text after ``#`` on a place's line is kept as it stands, on the location
record, so the story keeps what the name means. Pure and stdlib-only.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import List


class PlaceListError(ValueError):
    """The place list cannot be read, or has nothing left to give."""


@dataclass(frozen=True)
class ListedPlace:
    name: str
    about: str = ""


def read_place_list(path) -> List[ListedPlace]:
    """Read the ``[places]`` section of an allow-list file.

    Raises PlaceListError for a missing file, a file with no ``[places]``
    section, or one whose section is empty, because each of those means the
    author's choice cannot be honoured and a novel must not quietly fall back
    to made-up names.
    """
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as e:
        raise PlaceListError(f"Cannot read the place list {path}: {e}") from e

    places: List[ListedPlace] = []
    seen = set()
    section = None
    found_section = False
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            found_section = found_section or section == "places"
            continue
        if section != "places":
            continue
        name, _, about = line.partition("#")
        name = " ".join(name.split())
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        places.append(ListedPlace(name=name, about=about.strip()))

    if not found_section:
        raise PlaceListError(
            f"The place list {path} has no [places] section. Write one with "
            f"world-building: worldgen names --real <culture> --kind place "
            f"--write-list <file>.")
    if not places:
        raise PlaceListError(f"The place list {path} has no places left in it.")
    return places
