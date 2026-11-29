"""Real-name banks: one culture's names, picked in by origin, or an explicit allow list."""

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
    for ch in data["checks"]:
        sel = ch["select"]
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
