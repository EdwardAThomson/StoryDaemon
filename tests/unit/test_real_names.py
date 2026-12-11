"""Real-name banks: one culture's names, picked in by origin, or an explicit allow list."""

import json
import random
from pathlib import Path

import pytest
import yaml

from novel_agent.tools import real_names
from novel_agent.tools.name_generator import NameGenerator, bank_settings_from_config

DATA = Path(__file__).resolve().parents[2] / "novel_agent" / "data" / "names"


@pytest.fixture(scope="module")
def data():
    return real_names.load_real_names(DATA)


def gen(**real):
    return NameGenerator(DATA, person_bank=real.pop("bank", "real:english"), real=real)


def test_selection_matches_the_world_building_library(data):
    """The export carries selections with the names world-building picks; Python picks the same."""
    families = {f["id"] for f in data["families"]}
    cultures = {c["id"]: c for c in data["cultures"]}
    assert data["checks"]
    assert any("query" in ch["select"] for ch in data["checks"])
    for ch in data["checks"]:
        sel = ch["select"]
        if "query" in sel:
            q = sel["query"]
            pq = lambda scope, key: real_names.parse_query(q[key], scope) if q.get(key) else None
            given, surnames = real_names.query_names(cultures[ch["culture"]], ch.get("layer"), pq("given", "given"), pq("surnames", "surnames"))
            assert [n["name"] for n in given] == ch["given"], ch
            assert [n["name"] for n in surnames] == ch["surnames"], ch
            continue
        crit = lambda scope: {k: list(v) for k, v in (sel.get(scope) or {}).items()} or None
        given, surnames = real_names.select_names(cultures[ch["culture"]], ch.get("layer"), crit("given"), crit("surnames"), families)
        assert [n["name"] for n in given] == ch["given"], ch
        assert [n["name"] for n in surnames] == ch["surnames"], ch


def test_folds_a_typed_root_the_way_the_export_folded_the_parts():
    assert real_names.fold_form("æþel") == "aethel"
    assert real_names.fold_form("Æðel-") == "aethel"
    assert real_names.fold_form("bjǫrn") == "bjorn"


def test_real_cultures_are_person_banks(data):
    assert "real:english" in NameGenerator.available_banks()
    with pytest.raises(ValueError, match="people's names only"):
        NameGenerator(DATA, place_bank="real:english")
    with pytest.raises(ValueError, match="no real culture"):
        NameGenerator(DATA, person_bank="real:klingon")


def test_draws_only_selected_names_with_their_recorded_gender():
    random.seed(3)
    g = gen(layer="middle", select="origin=germanic", select_surnames="kind=occupational")
    bank = g.banks["real:english"]
    for _ in range(30):
        for gender in ("female", "male"):
            n = g.generate_name(gender=gender)
            assert n["first_name"] in bank["first_name"][gender]
            assert n["last_name"] in bank["last_name"]
            assert n["gender"] == gender
    assert "Matilda" in bank["first_name"]["female"] and "Joan" not in bank["first_name"]["female"]


def test_an_allow_list_is_the_exact_list(data):
    women = ["Matilda", "Alice", "Emma", "Agnes", "Margaret", "Cecily"]
    men = ["William", "Robert", "Richard", "Walter", "Hugh", "Henry"]
    g = gen(layer="middle", allow={"given": women + men, "surnames": ["Smith", "Wright"]}, min_pool=2)
    bank = g.banks["real:english"]
    assert bank["first_name"] == {"female": women, "male": men}
    assert bank["last_name"] == ["Smith", "Wright"]
    with pytest.raises(ValueError, match="not given names of english.middle: Gandalf"):
        gen(layer="middle", allow={"given": women + ["Gandalf"]})
    with pytest.raises(ValueError, match="leaves 5 women's names"):
        gen(layer="middle", allow={"given": women[1:] + men})
    with pytest.raises(ValueError, match="not both"):
        gen(layer="middle", allow={"given": women + men}, select="origin=germanic")


def test_refuses_a_choice_that_leaves_too_few_names():
    with pytest.raises(ValueError, match=r"leaves 2 women's names in english.middle \(Joan, Isabel\)"):
        gen(layer="middle", select="origin=hebrew")
    with pytest.raises(ValueError, match="klingon"):
        gen(select="origin=klingon")
    with pytest.raises(ValueError, match="layers old, middle"):
        gen(layer="early")


def test_builds_names_the_culture_s_way():
    random.seed(5)
    old = gen(layer="old")
    n = old.generate_name(gender="male")
    assert n["last_name"] == "" and n["full_name"] == n["first_name"]
    assert old.generate_surname() in old.banks["real:english"]["first_name"]["male"]
    norse = gen(bank="real:norse", spelling="plain")
    w = norse.generate_name(gender="female")
    assert w["last_name"].endswith("dottir") and w["full_name"].isascii()
    irish = gen(bank="real:irish")
    assert any(irish.generate_name(gender="female")["last_name"].startswith(("Ní ", "Nic ")) for _ in range(5))


def test_config_block_reaches_the_generator():
    class Cfg(dict):
        def get(self, key, default=None):
            node = self
            for part in key.split("."):
                if not isinstance(node, dict) or part not in node:
                    return default
                node = node[part]
            return node
    cfg = Cfg({"names": {"person_bank": "real:english", "real": {"layer": "old"}}})
    settings = bank_settings_from_config(cfg)
    assert settings["real"] == {"layer": "old"}
    g = NameGenerator(DATA, **settings)
    assert g.banks["real:english"]["real"]["custom"] == "none"


def test_the_list_file_reads_back_into_the_same_bank(data):
    culture = next(c for c in data["cultures"] if c["id"] == "english")
    families = {f["id"] for f in data["families"]}
    given, surnames = real_names.select_names(culture, "middle", {"origin": ["germanic", "romance", "greek"]}, {"kind": ["occupational"]}, families)
    text = real_names.allow_list_yaml(data, "english", "middle", given, surnames)
    block = yaml.safe_load(text)["names"]
    assert block["real"]["allow"]["given"] == [n["name"] for n in given]
    cut = text.replace(next(l for l in text.splitlines() if l.strip().startswith('- "Alice"')) + "\n", "")
    block = yaml.safe_load(cut)["names"]
    g = NameGenerator(DATA, person_bank=block["person_bank"], real=block["real"])
    assert "Alice" not in g.banks["real:english"]["first_name"]["female"]


def test_a_region_respells_the_same_people(data):
    """Arabic in Turkey: the same allowed names, in the letters Turks use, with bin and binti."""
    random.seed(4)
    g = gen(bank="real:arabic", region="turkey")
    bank = g._bank_for_genre("x")
    assert "Meryem" in bank["first_name"]["female"] and "Maryam" not in bank["first_name"]["female"]
    assert "Mehmet" in bank["first_name"]["male"]
    for _ in range(20):
        first, family = g._draw_real(bank, "female")
        assert family.startswith("binti ")


def test_a_region_writes_whole_patronymics_where_the_culture_builds_on_a_stem(data):
    bank = gen(bank="real:slavic", region="ukraine")._bank_for_genre("x")
    assert {"male": "Ivanovych", "female": "Ivanivna"} in bank["real"]["patronyms"]
    assert "Olha" in bank["first_name"]["female"]
    plain = gen(bank="real:slavic", region="poland", spelling="plain")._bank_for_genre("x")
    assert "Wlodzimierz" in plain["first_name"]["male"]
    assert {"male": "Janowicz", "female": "Janowna"} in plain["real"]["patronyms"]


def test_without_a_region_patronymics_are_unchanged(data):
    bank = gen(bank="real:slavic")._bank_for_genre("x")
    assert {"male": "Ivanovich", "female": "Ivanovna"} in bank["real"]["patronyms"]
    arabic = gen(bank="real:arabic")._bank_for_genre("x")
    assert {"male": "ibn Yusuf", "female": "bint Yusuf"} in arabic["real"]["patronyms"]


def test_an_unknown_region_raises(data):
    with pytest.raises(ValueError, match="regions turkey"):
        real_names.build_real_bank("real:arabic", data, {"region": "wales"})
    with pytest.raises(ValueError, match="no regional spellings"):
        real_names.build_real_bank("real:norse", data, {"region": "turkey"})


def test_regions_spell_every_name(data):
    for c in data["cultures"]:
        for r in c.get("regions") or []:
            assert set(r["spellings"]) == {n["name"] for n in c["given"] + c["surnameList"]}, (c["id"], r["id"])


def test_a_query_in_the_novel_settings(data):
    bank = real_names.build_real_bank("real:slavic", data, {"query": "origin = slavic AND NOT source IN (bible, saint)"})
    assert "Yaroslav" in bank["first_name"]["male"] and "Anna" not in bank["first_name"]["female"]
    assert all(not p["male"].startswith(("Ivan", "Oleg", "Igor")) for p in bank["real"]["patronyms"])
    with pytest.raises(ValueError, match='origin "slavc"'):
        real_names.build_real_bank("real:slavic", data, {"query": "origin = slavc"})
    with pytest.raises(ValueError, match="at the end"):
        real_names.build_real_bank("real:slavic", data, {"query": "origin = slavic AND"})
    with pytest.raises(ValueError, match="0 men's names"):
        real_names.build_real_bank("real:slavic", data, {"query": "gender = female"})
    with pytest.raises(ValueError, match="not both"):
        real_names.build_real_bank("real:slavic", data, {"query": "origin = slavic", "select": "origin=slavic"})


def test_certainty_is_a_query_field():
    data = real_names.load_real_names(DATA)
    slavic = next(c for c in data["cultures"] if c["id"] == "slavic")

    def pick(text):
        q = real_names.parse_query(text, "given")
        real_names.check_query(q, "given", slavic, data)
        return {n["name"] for n in real_names.query_names(slavic, None, q, None)[0]}

    doubted = pick("certainty IN (uncertain, unknown)")
    assert doubted == {"Boris", "Gorislava", "Igor", "Mariya", "Yelena"}
    settled = pick("certainty = settled")
    assert "Vladimir" in settled and not settled & doubted
    with pytest.raises(ValueError, match="certainty"):
        pick("certainty = sure")


def test_derived_query_fields():
    data = real_names.load_real_names(DATA)
    slavic = next(c for c in data["cultures"] if c["id"] == "slavic")

    def pick(text):
        q = real_names.parse_query(text, "given")
        real_names.check_query(q, "given", slavic, data)
        return [n["name"] for n in real_names.query_names(slavic, None, q, None)[0]]

    assert sorted(pick("length <= 4")) == ["Anna", "Gleb", "Igor", "Ivan", "Oleg", "Olga"]
    assert pick("same = mary") == ["Mariya"]
    assert "Yaroslav" in pick("ends = slav AND parts = 2") and "Yaroslava" not in pick("ends = slav")
    assert "Yaroslav" in pick("shared = no") and "Ivan" in pick("shared = yes")
    with pytest.raises(ValueError, match="works only on parts, length, century"):
        pick("origin < slavic")
    for bad in ("parts = two", "shared = maybe", "same = arthur"):
        with pytest.raises(ValueError):
            pick(bad)


def test_hand_label_query_fields():
    data = real_names.load_real_names(DATA)
    english = next(c for c in data["cultures"] if c["id"] == "english")

    def pick(text, layer=None):
        q = real_names.parse_query(text, "given")
        real_names.check_query(q, "given", english, data)
        return [n["name"] for n in real_names.query_names(english, layer, q, None)[0]]

    assert {"Wulfhere", "Sigeberht"} <= set(pick("theme = war AND rank = ruler AND century <= 7", "old"))
    assert "Æthelthryth" in pick("today = changed")
    assert "Wulfrun" in pick("common = rare", "old")
    yoruba = next(c for c in data["cultures"] if c["id"] == "yoruba")
    q = real_names.parse_query("century < 19 OR century >= 19", "given")
    assert len(real_names.query_names(yoruba, None, q, None)[0]) < len(yoruba["given"])
    for bad in ("theme = battle", "century = 0", "rank = king"):
        with pytest.raises(ValueError):
            pick(bad)


# --- Ready-made lists (world-building `names --export-list`): no rule of ours chooses or builds ---

FIXTURES = Path(__file__).resolve().parent / "fixtures"
# Each fixture with the names.real settings that ask this module's own rules for the same list.
READY_LISTS = [
    ("namelist_slavic.json", "real:slavic", {"query": "origin = slavic"}),
    ("namelist_english.json", "real:english", {"layer": "middle", "spelling": "plain", "select": "origin=germanic",
                                               "select_surnames": "kind=occupational"}),
    ("namelist_arabic_turkey.json", "real:arabic", {"region": "turkey"}),
    ("namelist_norse.json", "real:norse", {}),
]


@pytest.mark.parametrize("file,bank,settings", READY_LISTS)
def test_a_ready_made_list_gives_the_bank_world_building_wrote(data, file, bank, settings):
    listed = real_names.read_name_list(FIXTURES / file)
    ready = real_names.build_real_bank(bank, data, {"list": listed})
    assert ready["first_name"]["female"] == [n["name"] for n in listed["given"] if n["gender"] != "male"]
    assert ready["first_name"]["male"] == [n["name"] for n in listed["given"] if n["gender"] != "female"]
    assert ready["real"]["list_style"] == listed["style"]
    # The Python port, asked the same thing, builds the same bank: the two tools agree here.
    ported = real_names.build_real_bank(bank, data, settings)
    assert ready["first_name"] == ported["first_name"]
    assert ready["last_name"] == ported["last_name"]
    for key in ("custom", "order", "patronyms", "surnames", "layer", "region", "spelling"):
        assert ready["real"][key] == ported["real"][key], key


def test_a_ready_made_list_needs_no_shipped_culture():
    """The list is the whole source: a culture the shipped data has never heard of still works."""
    listed = json.loads((FIXTURES / "namelist_slavic.json").read_text(encoding="utf-8"))
    listed["culture"] = {"id": "elsewhere", "name": "Elsewhere", "period": "any"}
    g = NameGenerator(DATA, person_bank="real:elsewhere", real={"list": listed})
    random.seed(3)
    firsts = {n["name"] for n in listed["given"]}
    seconds = {p[k] for p in listed["patronyms"] for k in ("male", "female")}
    for gender in ("female", "male") * 10:
        n = g.generate_name(gender=gender)
        assert n["first_name"] in firsts and n["last_name"] in seconds


def test_a_ready_made_list_refuses_settings_it_already_answers(data):
    listed = real_names.read_name_list(FIXTURES / "namelist_slavic.json")
    with pytest.raises(ValueError, match="drop names.real.query"):
        real_names.build_real_bank("real:slavic", data, {"list": listed, "query": "origin = slavic"})
    with pytest.raises(ValueError, match="holds slavic names"):
        real_names.build_real_bank("real:norse", data, {"list": listed})
    with pytest.raises(ValueError, match="at least 20 are needed"):
        real_names.build_real_bank("real:slavic", data, {"list": listed, "min_pool": 20})
    with pytest.raises(ValueError, match="not a name list"):
        real_names.build_real_bank("real:slavic", data, {"list": {"given": []}})


def test_a_missing_or_broken_list_file_is_named(tmp_path):
    with pytest.raises(ValueError, match="cannot read the name list"):
        real_names.read_name_list(tmp_path / "none.json")
    (tmp_path / "bad.json").write_text('{"schema": "worldgen/realnames@0.1"}', encoding="utf-8")
    with pytest.raises(ValueError, match="not a name list"):
        real_names.read_name_list(tmp_path / "bad.json")
