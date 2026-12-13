"""The author's place list (names.places_file): the only place names a novel uses.

Ed, 2026-12-11: StoryDaemon names places only from the allow-list file that
world-building writes and the author cuts down. Nothing is coined beside it,
and a used-up list fails rather than invent a name.
"""

import re
import shutil
import tempfile
from pathlib import Path

import pytest

from novel_agent.tools.name_generator import (
    NameGenerator, NameGeneratorTool, places_file_from_config)
from novel_agent.tools.place_list import PlaceListError, read_place_list

DATA_DIR = Path(__file__).resolve().parents[2] / "novel_agent" / "data" / "names"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
PLACE_LIST = FIXTURES / "place-list-english.txt"
LISTED = ["Acborough", "Acbridge", "Acbury", "Acdean", "Acden", "Acdon", "Acey"]


@pytest.fixture
def tmp():
    d = Path(tempfile.mkdtemp())
    yield d
    shutil.rmtree(d, ignore_errors=True)


def test_reads_the_places_section_as_world_building_writes_it():
    places = read_place_list(PLACE_LIST)
    assert [p.name for p in places] == LISTED
    assert places[0].about == 'founded as Ācbyrig, "oak-tree stronghold"'


def test_reads_only_places_from_a_file_with_people_sections_too(tmp):
    f = tmp / "names.txt"
    f.write_text("[given]\nAlfred  # m\n[surnames]\nSmith\n[places]\n"
                 "Cill Mhor   # founded as Cill Mhór\nAcford\nacford\n", encoding="utf-8")
    assert [p.name for p in read_place_list(f)] == ["Cill Mhor", "Acford"]


@pytest.mark.parametrize("text, message", [
    ("[given]\nAlfred\n", "no [places] section"),
    ("# header only\n[places]\n# every line deleted\n", "no places left"),
])
def test_a_list_that_cannot_be_honoured_is_refused(tmp, text, message):
    f = tmp / "places.txt"
    f.write_text(text, encoding="utf-8")
    with pytest.raises(PlaceListError, match=re.escape(message)):
        read_place_list(f)
    with pytest.raises(PlaceListError, match=re.escape(message)):
        NameGenerator(DATA_DIR, places_file=f)


def test_a_missing_list_is_refused_at_startup(tmp):
    with pytest.raises(PlaceListError, match="Cannot read"):
        NameGenerator(DATA_DIR, places_file=tmp / "nope.txt")


def test_every_place_comes_from_the_list_then_it_fails():
    gen = NameGenerator(DATA_DIR, places_file=PLACE_LIST)
    drawn = [gen.generate_place_name(genre="fantasy")["full_name"] for _ in LISTED]
    assert sorted(drawn) == sorted(LISTED)
    with pytest.raises(PlaceListError, match="Every place on the place list"):
        gen.generate_place_name(genre="fantasy")


def test_the_list_wins_over_affiliation_and_genre_banks():
    gen = NameGenerator(DATA_DIR, place_bank="scifi", places_file=PLACE_LIST)
    place = gen.generate_place_name(descriptor="harbour office", genre="scifi",
                                    affiliation="anyone")
    assert place["root"] in LISTED
    assert place["full_name"] == f"{place['root']} harbour office"
    assert place["source"] == "place_list"


def test_a_name_used_by_a_room_is_one_town_not_free_again():
    gen = NameGenerator(DATA_DIR, places_file=PLACE_LIST)
    for name in LISTED[:-1]:
        gen.register_used_place(f"{name} harbour office")
    assert gen.generate_place_name()["full_name"] == LISTED[-1]


def test_without_a_list_nothing_changes():
    gen = NameGenerator(DATA_DIR)
    assert gen.place_list is None
    assert "source" not in gen.generate_place_name(genre="fantasy")


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def test_config_path_is_relative_to_the_novel(tmp):
    shutil.copyfile(PLACE_LIST, tmp / "places.txt")
    config = _Config({"names.places_file": "places.txt"})
    assert places_file_from_config(config, tmp) == tmp / "places.txt"
    assert places_file_from_config(_Config(), tmp) is None
    tool = NameGeneratorTool.from_config(DATA_DIR, config, "fantasy", project_dir=tmp)
    assert tool.generator.generate_place_name()["root"] in LISTED


def test_the_location_record_keeps_what_the_name_means(tmp):
    pytest.importorskip("chromadb")
    from novel_agent.memory.manager import MemoryManager
    from novel_agent.tools.memory_tools import LocationGenerateTool

    class Vec:
        def index_location(self, location):
            pass

    memory = MemoryManager(tmp)
    gen = NameGenerator(DATA_DIR, places_file=PLACE_LIST)
    tool = LocationGenerateTool(memory, Vec(), gen, genre="fantasy")
    result = tool.execute(description="a village by the oaks", name="Riverbend")
    location = memory.load_location(result["location_id"])
    assert location.name in LISTED
    listed = location.metadata["place_list"]
    assert listed["name"] == location.name
    assert listed["about"].startswith("founded as Āc")


def test_novel_new_copies_the_list_and_sets_it():
    pytest.importorskip("llm_backends")
    pytest.importorskip("chromadb")
    from typer.testing import CliRunner
    from novel_agent.cli import main as cli_main
    import yaml

    runner = CliRunner()
    with tempfile.TemporaryDirectory() as tmpdir:
        result = runner.invoke(cli_main.app, [
            "new", "place-novel", "--dir", tmpdir, "--no-interactive",
            "--protagonist-gender", "female", "--protagonist-age", "adult",
            "--places-file", str(PLACE_LIST),
        ])
        assert result.exit_code == 0, result.output
        assert "Place names come only from places.txt (7 places" in result.output
        project = next(Path(tmpdir).glob("place-novel_*"))
        assert (project / "places.txt").read_text(encoding="utf-8") == PLACE_LIST.read_text(encoding="utf-8")
        config = yaml.safe_load((project / "config.yaml").read_text(encoding="utf-8"))
        assert config["names"]["places_file"] == "places.txt"

        bad = Path(tmpdir) / "bad.txt"
        bad.write_text("[given]\nAlfred\n", encoding="utf-8")
        result = runner.invoke(cli_main.app, [
            "new", "bad-novel", "--dir", tmpdir, "--no-interactive",
            "--protagonist-gender", "female", "--protagonist-age", "adult",
            "--places-file", str(bad),
        ])
        assert result.exit_code == 1
        assert "no [places] section" in result.output
        assert not list(Path(tmpdir).glob("bad-novel_*"))


# ============================================================================
# Rooms and buildings are called by what they are (2026-12-11)
# ============================================================================

def _location_tool(tmp, gen):
    pytest.importorskip("chromadb")
    from novel_agent.memory.manager import MemoryManager
    from novel_agent.tools.memory_tools import LocationGenerateTool

    class Vec:
        def index_location(self, location):
            pass

    memory = MemoryManager(tmp)
    return memory, LocationGenerateTool(memory, Vec(), gen, genre="historical")


def test_a_room_within_a_town_is_named_by_what_it_is(tmp):
    from novel_agent.agent.story_context import entity_name, location_roster
    memory, tool = _location_tool(tmp, NameGenerator(DATA_DIR, places_file=PLACE_LIST))
    town = tool.execute(description="a port town", descriptor="town")
    office = tool.execute(description="upstairs over the quay", descriptor="Harbour Office",
                          within=town["location_id"])
    assert office["success"] and office["name"] == "harbour office"
    town_name = memory.load_location(town["location_id"]).name
    assert office["shown_as"] == f"the harbour office in {town_name}"
    record = memory.load_location(office["location_id"])
    assert record.metadata["within"] == town["location_id"]
    assert record.metadata["named_by_kind"] is True
    assert f"{office['location_id']}: the harbour office in {town_name}" in location_roster(memory)
    assert entity_name(memory, office["location_id"], "location").startswith("the harbour office in ")
    # the room used up no name from the place list: six of seven are still free
    free = [p for p in LISTED if not tool.name_generator._place_taken(p)]
    assert len(free) == len(LISTED) - 1


def test_every_town_has_its_own_harbour_office(tmp):
    memory, tool = _location_tool(tmp, NameGenerator(DATA_DIR))
    a = tool.execute(description="a town", descriptor="town")["location_id"]
    b = tool.execute(description="another town", descriptor="town")["location_id"]
    first = tool.execute(description="an office", descriptor="harbour office", within=a)
    again = tool.execute(description="the same office", descriptor="harbour office", within=a)
    other = tool.execute(description="an office", descriptor="harbour office", within=b)
    assert again["duplicate"] and again["location_id"] == first["location_id"]
    assert other["location_id"] != first["location_id"]


def test_a_room_word_never_takes_a_town_name_even_without_within(tmp):
    memory, tool = _location_tool(tmp, NameGenerator(DATA_DIR))
    result = tool.execute(description="a back room", descriptor="counting room")
    assert result["name"] == "counting room"
    assert result["shown_as"] == "the counting room"
    # a whole place still gets a proper name
    town = tool.execute(description="a town", descriptor="town")
    assert town["name"] != "town" and "shown_as" not in town


def test_within_must_be_a_real_location_and_needs_a_descriptor(tmp):
    memory, tool = _location_tool(tmp, NameGenerator(DATA_DIR))
    missing = tool.execute(description="an office", descriptor="office", within="L099")
    assert not missing["success"] and "no location 'L099'" in missing["error"]
    town = tool.execute(description="a town", descriptor="town")["location_id"]
    bare = tool.execute(description="somewhere", within=town)
    assert not bare["success"] and "needs a descriptor" in bare["error"]
    assert memory.list_locations() == [town]


def test_the_writer_is_told_where_the_room_is(tmp):
    from novel_agent.agent.writer_context import WriterContextBuilder
    memory, tool = _location_tool(tmp, NameGenerator(DATA_DIR))
    town = tool.execute(description="a port", descriptor="town")
    office = tool.execute(description="an office", descriptor="harbour office",
                          within=town["location_id"])
    builder = WriterContextBuilder.__new__(WriterContextBuilder)
    builder.memory = memory
    label, details = builder._get_location_details(office["location_id"])
    assert label == f"the harbour office in {town['name']}"
    assert "**Naming:** this place has no proper name of its own" in details
