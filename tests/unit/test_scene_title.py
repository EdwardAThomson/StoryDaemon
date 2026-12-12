"""Scene titles come from the scene's intention, never the planner's label
for it (a 2026-12-12 rehearsal novel's every heading read "Execute plot beat
PB004: ...")."""

from novel_agent.agent.writer import SceneWriter


def title(intention, first_line="She came down the stair."):
    w = SceneWriter.__new__(SceneWriter)
    return w._extract_title([first_line], {"scene_intention": intention, "current_tick": 3})


def test_the_beat_label_is_dropped():
    assert title("Execute plot beat PB004: Livia notices the mark matches her") == \
        "Livia notices the mark matches her"


def test_a_cut_title_does_not_end_on_a_hanging_word():
    # the 60-character cut lands on "the"
    long = "The landing party reaches the long shelf and climbs the steep narrow path"
    got = title("Execute plot beat PB009: " + long)
    assert got == "The landing party reaches the long shelf and climbs"


def test_a_title_line_from_the_writer_still_wins():
    assert title("Execute plot beat PB001: x", first_line="# The Cipher") == "The Cipher"
