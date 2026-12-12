"""Places gauge: places the prose names that the story never recorded."""

from types import SimpleNamespace

from novel_agent.agent.place_names import candidate_places, place_gauge


FOUNDATION = {"premise": "A survey brig charts a volcanic island.",
              "setting": "The Northern Sea, 1815", "genre": "historical"}


def test_a_place_after_a_preposition_is_found():
    text = "They had sailed from Valmouth in the spring and meant to reach Carrow by June."
    assert candidate_places(text) == ["Carrow", "Valmouth"]


def test_a_compound_with_a_place_word_is_found_whole():
    text = "The boats lay off Graywater Bay. Beyond the Isle of Wyn the sea was black."
    assert candidate_places(text) == ["Graywater Bay", "Isle of Wyn"]


def test_recorded_places_factions_and_foundation_words_are_known():
    text = ("She went down to Normoor and then across the Northern Sea, past the "
            "Ashgrove holdings, and on to Valmouth.")
    g = place_gauge(text, ["Normoor chart room", "Ashgrove"], [], FOUNDATION)
    assert g["unrecorded_places"] == ["Valmouth"]
    assert g["unrecorded_place_mentions"] == 1


def test_people_are_left_to_the_names_gauge():
    text = ('He turned to Hester. "Go," said Eustace, and she went to Eustace\'s '
            "cabin, then to Berkeley’s old station, and finally to Ullenby.")
    g = place_gauge(text, [], ["Hester Vane"], FOUNDATION)
    assert g["unrecorded_places"] == ["Ullenby"]


def test_bodies_and_common_words_are_not_places():
    text = ("A copy went to the Authority of Transit and a query came from Control. "
            "They went to Port; the port was closed. A letter to the Hydrographic Office.")
    assert place_gauge(text, [], [], {})["unrecorded_places"] == []


def test_an_empty_scene_gives_an_empty_gauge():
    assert place_gauge("", [], [], None) == {"unrecorded_places": [], "unrecorded_place_mentions": 0}


def test_agent_hook_reads_memory_and_never_raises():
    from novel_agent.agent.agent import StoryAgent

    class Memory:
        def list_locations(self):
            return ["L000"]

        def load_location(self, _):
            return SimpleNamespace(name="Normoor chart room")

        def list_factions(self):
            return []

        def load_faction(self, _):
            return None

        def load_all_lore(self):
            return [SimpleNamespace(tags=["worldgen", "river"], content="The Carrow river runs south."),
                    SimpleNamespace(tags=[], content="Valmouth is a fishing town.")]

        def list_characters(self):
            return []

    agent = StoryAgent.__new__(StoryAgent)
    agent.memory = Memory()
    agent.state = {"story_foundation": FOUNDATION}
    g = agent._places_gauge("They rowed to Normoor, then up to Carrow, then home to Valmouth.")
    # Lore extracted from the prose does not make a place known; imported lore does.
    assert g["unrecorded_places"] == ["Valmouth"]
    agent.memory = None
    assert agent._places_gauge("to Valmouth") is None


def test_accented_place_is_read_whole():
    from novel_agent.agent.place_names import candidate_places
    assert candidate_places("She sailed to Valparaíso and on to Łódź.") == ["Valparaíso", "Łódź"]


def test_possessive_after_a_preposition_is_not_a_place():
    from novel_agent.agent.place_names import candidate_places
    # "to Admiralty's office" must not back off to "Admiralt".
    assert candidate_places("She went to Admiralty's office, then to Arthur's cabin.") == []
