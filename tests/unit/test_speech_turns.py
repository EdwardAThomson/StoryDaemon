"""Speech-turn gauge: one speaker per DIALOGUE paragraph, read from tags and beats."""

from novel_agent.agent.speech_turns import back_to_back, check_turns, tagged_speakers

CAST = ["Rohese", "Walter", "George"]


def test_one_speaker_split_by_a_tag_is_one_turn():
    par = '"Come in," Walter said, "and sit by the stove."'
    assert tagged_speakers(par, CAST) == ["Walter"]
    rep = check_turns([par], ["DIALOGUE"], cast=CAST).as_dict()
    assert rep["one_speaker_share"] == 1.0


def test_two_tagged_speakers_are_mixed():
    par = '"Yes," Walter said. "No," George said.'
    rep = check_turns([par], ["DIALOGUE"], cast=CAST)
    assert len(rep.mixed) == 1 and rep.mixed[0]["speakers"] == ["Walter", "George"]


def test_an_action_beat_hands_the_floor_to_a_second_speaker():
    par = ('"I need the log," Rohese said. George glanced at the chart. '
           '"The log is not among the papers I lend."')
    assert tagged_speakers(par, CAST) == ["Rohese", "George"]


def test_back_to_back_quotations_are_a_reply():
    par = '"That is a convenient distinction." "It is a possible one."'
    assert back_to_back(par)
    assert check_turns([par], ["DIALOGUE"]).mixed


def test_sentence_openers_and_participles_are_not_people():
    a = 'From the beach Walter waved. "Take it, lad!"'
    b = 'Sanding the ink, Walter said pleasantly, "Any bearings?"'
    assert "From" not in tagged_speakers(a, CAST)
    assert tagged_speakers(b, CAST) == ["Walter"]


def test_pronoun_tags_are_unattributed_not_faults():
    rep = check_turns(['"Perhaps," she said.'], ["DIALOGUE"], cast=CAST)
    assert rep.unattributed == 1 and not rep.mixed


def test_planned_speaker_checked_only_when_paragraphs_match_the_plan():
    pars = ['"Aye," George said.', "The boat grounded."]
    plan = ["DIALOGUE", "ACTION"]
    rep = check_turns(pars, plan, planned=["Walter", ""], cast=CAST).as_dict()
    assert rep["planned_speaker_share"] == 0.0
    rep = check_turns(pars + ["Extra."], plan, planned=["Walter", ""], cast=CAST).as_dict()
    assert rep["planned_speaker_share"] is None


def test_non_dialogue_items_are_ignored():
    rep = check_turns(['"Yes," Walter said. "No," George said.'], ["ACTION"], cast=CAST)
    assert rep.dialogue_items == 0 and not rep.mixed
