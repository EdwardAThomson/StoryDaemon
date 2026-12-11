"""Real-name banks: hand-written lists of real names with their etymologies.

The lists live in the world-building repo (``src/realnames/``) and come here
as one exported file, ``data/names/realnames.json`` (``worldgen/realnames@0.1``,
from ``npm run realnames:export``), the way the word-origin table comes from
its builder. Nothing here invents a name; more names are added there.

A novel picks one culture (``names.person_bank: real:english``), optionally a
layer (English before or after 1066), a spelling (``plain`` writes Aethelflaed
for Æthelflæd), and which of the culture's names it may use. Every way of
choosing picks names IN:

- ``select`` / ``select_surnames``: criteria such as ``origin=germanic;source=saint``
  (the same text the world-building tool takes);
- ``query`` / ``query_surnames``: a query like an SQL WHERE clause, such as
  ``origin = slavic AND NOT source IN (bible, saint)`` (see ``parse_query``);
- ``allow``: the exact names, by name, as a list the author cuts down by hand.

Nothing is ever kept out by being named, cultures are never mixed, and a choice
that leaves fewer than ``min_pool`` names of a gender is refused at startup,
naming what is left, rather than turning into a cast of repeats.

Pure: stdlib only, no randomness here. The bank this builds is drawn from by
``NameGenerator``.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

REAL_PREFIX = "real:"
REAL_NAMES_FILE = "realnames.json"
REAL_NAMES_SCHEMA = "worldgen/realnames@0.1"
DEFAULT_MIN_POOL = 6

GIVEN_FIELDS = ("origin", "via", "root", "meaning", "source")
SURNAME_FIELDS = ("origin", "via", "root", "meaning", "kind")

# The plain-spelling table of world-building's src/realnames/spelling.ts, used
# here only to fold what an author types for a root ("æþel", "aethel") the way
# the export folded the parts. Names themselves come with their plain form.
_LETTERS = {
    "æ": "ae", "Æ": "Ae", "œ": "oe", "Œ": "Oe", "þ": "th", "Þ": "Th", "ð": "th", "Ð": "Th",
    "ǫ": "o", "Ǫ": "O", "ø": "o", "Ø": "O", "ß": "ss", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D",
    "ś": "sh", "Ś": "Sh", "ṣ": "sh", "Ṣ": "Sh", "ṛ": "ri", "Ṛ": "Ri", "ṝ": "ri", "ʿ": "", "ʾ": "",
}


def fold_form(text: str) -> str:
    """A root folded for matching: no marks, plain letters, lower case, nothing else."""
    bare = unicodedata.normalize("NFC", "".join(
        ch for ch in unicodedata.normalize("NFD", text) if not unicodedata.combining(ch)))
    out = "".join(_LETTERS.get(ch, ch) for ch in bare)
    out = "".join(ch for ch in unicodedata.normalize("NFD", out) if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9　-鿿]", "", out.lower())


def gloss_words(text: str) -> List[str]:
    return [w for w in re.split(r"[^a-z]+", (text or "").lower()) if w]


def is_real_bank(key: Optional[str]) -> bool:
    return bool(key) and str(key).strip().lower().startswith(REAL_PREFIX)


def load_real_names(data_dir: Path) -> Dict[str, Any]:
    path = Path(data_dir) / REAL_NAMES_FILE
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if data.get("schema") != REAL_NAMES_SCHEMA:
        raise ValueError(f"{path} is not a {REAL_NAMES_SCHEMA} file")
    return data


def parse_criteria(text: Optional[str], scope: str, data: Dict[str, Any]) -> Dict[str, List[str]]:
    """Read ``field=value,value;field=value`` and check every value.

    A misspelt language or tag is an error, never an empty list.
    """
    fields = GIVEN_FIELDS if scope == "given" else SURNAME_FIELDS
    out: Dict[str, List[str]] = {}
    for clause in (c.strip() for c in (text or "").split(";")):
        if not clause:
            continue
        field, _, raw = clause.partition("=")
        field = field.strip()
        if field not in fields:
            raise ValueError(f"names.real.select{'_surnames' if scope != 'given' else ''}: unknown field "
                             f"{field!r} (expected {', '.join(fields)})")
        values = [v.strip() for v in raw.split(",") if v.strip()]
        if not values:
            raise ValueError(f"names.real: {field!r} needs at least one value")
        out.setdefault(field, []).extend(values)
    languages = {l["id"] for l in data["languages"]} | {f["id"] for f in data["families"]}
    for f in ("origin", "via"):
        for v in out.get(f, []):
            if v not in languages:
                raise ValueError(f"names.real: {f} {v!r} is not one of: {', '.join(sorted(languages))}")
    for v in out.get("source", []):
        if v not in data["sourceTags"]:
            raise ValueError(f"names.real: source {v!r} is not one of: {', '.join(data['sourceTags'])}")
    kinds = {"patronymic", "occupational", "locative", "descriptive", "clan", "religious", "other"}
    for v in out.get("kind", []):
        if v not in kinds:
            raise ValueError(f"names.real: kind {v!r} is not one of: {', '.join(sorted(kinds))}")
    return out


def _matches_language(wanted: Iterable[str], langs: List[str], families: List[str], family_ids: set) -> bool:
    # A value that names a family means the whole family ("germanic" takes in Old English).
    return any((w in families) if w in family_ids else (w in langs) for w in wanted)


def meets(entry: Dict[str, Any], crit: Dict[str, List[str]], family_ids: set) -> bool:
    """Whether one exported entry meets the criteria (all fields; any value within one)."""
    if crit.get("origin") and not _matches_language(crit["origin"], entry["origins"], entry["originFamilies"], family_ids):
        return False
    if crit.get("via") and not _matches_language(crit["via"], entry["via"], entry["viaFamilies"], family_ids):
        return False
    if crit.get("root"):
        folds = {p["fold"] for p in entry["parts"]}
        if not any(fold_form(r) in folds for r in crit["root"]):
            return False
    if crit.get("meaning"):
        words = set(gloss_words(entry["meaning"]))
        for p in entry["parts"]:
            words |= set(gloss_words(p["gloss"]))
        if not any(all(w in words for w in gloss_words(m)) for m in crit["meaning"]):
            return False
    if crit.get("source") and not any(s in entry.get("sources", []) for s in crit["source"]):
        return False
    if crit.get("kind") and entry.get("kind") not in crit["kind"]:
        return False
    return True


# ---------------------------------------------------------------------------
# Queries, written like an SQL WHERE clause. This is a port of world-building's
# src/realnames/query.ts and must give the same names: the export's `checks`
# carry queries with the names world-building picks, and the tests replay them.
# ---------------------------------------------------------------------------

# How sure a name's origin is, recorded by hand in world-building; an entry without one is settled.
CERTAINTIES = ("settled", "uncertain", "unknown")

QUERY_FIELDS = {
    "given": ("name", "gender", "origin", "via", "root", "meaning", "source", "layer", "certainty",
              "parts", "shared", "same", "starts", "ends", "length",
              "theme", "rank", "century", "common", "today"),
    "surnames": ("name", "kind", "origin", "via", "root", "meaning", "layer", "certainty", "parts", "starts", "ends", "length",
                 "theme", "rank", "century", "common", "today"),
}
# The hand labels' vocabularies, as world-building's types.ts fixes them.
THEMES = ("war", "rule", "faith", "nature", "animal", "kin", "virtue", "love", "wealth", "fame", "craft",
          "place", "body", "birth")
RANKS = ("ruler", "noble", "common")
COMMONNESS = ("common", "occasional", "rare")
TODAY = ("yes", "changed", "no")
_NUMBER_FIELDS = ("parts", "length", "century")
_COMPARISONS = ("<", "<=", ">", ">=")
_KEYWORDS = {"and", "or", "not", "in"}
_KINDS = ("patronymic", "occupational", "locative", "descriptive", "clan", "religious", "other")


def _query_tokens(text: str):
    out, i = [], 0
    while i < len(text):
        ch = text[i]
        if ch.isspace():
            i += 1
            continue
        if ch == "!" and text[i + 1:i + 2] == "=":
            out.append(("sym", "!=", i)); i += 2; continue
        if ch in "<>":
            v = ch + "=" if text[i + 1:i + 2] == "=" else ch
            out.append(("sym", v, i)); i += len(v); continue
        if ch in "(),=":
            out.append(("sym", ch, i)); i += 1; continue
        if ch == '"':
            end = text.find('"', i + 1)
            if end < 0:
                raise ValueError(f"a quoted value starting at character {i + 1} is never closed")
            out.append(("str", text[i + 1:end], i)); i = end + 1; continue
        j = i
        while j < len(text) and not (text[j].isspace() or text[j] in '(),="!<>'):
            j += 1
        if j == i:
            raise ValueError(f'unexpected "{ch}" at character {i + 1}')
        out.append(("word", text[i:j], i)); i = j
    return out


def parse_query(text: str, scope: str) -> Dict[str, Any]:
    """Read a query for given names (scope "given") or surnames ("surnames")."""
    toks = _query_tokens(text or "")
    pos = [0]

    def at(k=0):
        return toks[pos[0] + k] if pos[0] + k < len(toks) else None

    def kw(word):
        t = at()
        return t is not None and t[0] == "word" and t[1].lower() == word

    def sym(s):
        t = at()
        return t is not None and t[0] == "sym" and t[1] == s

    def where():
        t = at()
        return f'at "{t[1]}" (character {t[2] + 1})' if t else "at the end"

    def expect(s):
        if not sym(s):
            raise ValueError(f'expected "{s}" {where()}')
        pos[0] += 1

    def value():
        t = at()
        if t is None or t[0] == "sym" or (t[0] == "word" and t[1].lower() in _KEYWORDS):
            raise ValueError(f"expected a value {where()}")
        pos[0] += 1
        return t[1]

    def p_or():
        left = p_and()
        while kw("or"):
            pos[0] += 1
            left = {"op": "or", "left": left, "right": p_and()}
        return left

    def p_and():
        left = p_unary()
        while kw("and"):
            pos[0] += 1
            left = {"op": "and", "left": left, "right": p_unary()}
        return left

    def p_unary():
        if kw("not"):
            pos[0] += 1
            return {"op": "not", "arg": p_unary()}
        if sym("("):
            pos[0] += 1
            e = p_or()
            expect(")")
            return e
        t = at()
        fields = QUERY_FIELDS[scope]
        if t is None or t[0] != "word" or t[1].lower() in _KEYWORDS:
            raise ValueError(f"expected a field ({', '.join(fields)}) {where()}")
        field = t[1].lower()
        if field not in fields:
            kind = "given-name" if scope == "given" else "surname"
            raise ValueError(f'unknown {kind} field "{t[1]}" (expected {", ".join(fields)})')
        pos[0] += 1
        if sym("=") or sym("!="):
            negated = at()[1] == "!="
            pos[0] += 1
            return {"op": "is", "field": field, "values": [value()], "negated": negated}
        if any(sym(c) for c in _COMPARISONS):
            cmp = at()[1]
            if field not in _NUMBER_FIELDS:
                raise ValueError(f'{cmp} works only on {", ".join(_NUMBER_FIELDS)}, not on "{t[1]}"')
            pos[0] += 1
            return {"op": "is", "field": field, "values": [value()], "negated": False, "cmp": cmp}
        negated = False
        if kw("not"):
            negated = True
            pos[0] += 1
        if not kw("in"):
            raise ValueError(f'expected =, !=, IN or NOT IN after "{t[1]}" {where()}')
        pos[0] += 1
        expect("(")
        values = [value()]
        while sym(","):
            pos[0] += 1
            values.append(value())
        expect(")")
        return {"op": "is", "field": field, "values": values, "negated": negated}

    if not toks:
        raise ValueError("the query is empty")
    q = p_or()
    if pos[0] < len(toks):
        raise ValueError(f"unexpected {where()}; join conditions with AND or OR")
    return q


def check_query(q: Dict[str, Any], scope: str, culture: Dict[str, Any], data: Dict[str, Any]) -> None:
    """Every value must be one the culture and the tables know, so a typo is an error."""
    if q["op"] == "not":
        return check_query(q["arg"], scope, culture, data)
    if q["op"] in ("and", "or"):
        check_query(q["left"], scope, culture, data)
        return check_query(q["right"], scope, culture, data)
    entries = culture["given"] if scope == "given" else culture["surnameList"]
    languages = {l["id"] for l in data["languages"]} | {f["id"] for f in data["families"]}
    layers = [l["id"] for l in culture.get("layers") or []]
    ok = {
        "name": lambda v: any(n["name"] == v or n["plain"].lower() == v.lower() for n in entries),
        "gender": lambda v: v in ("female", "male", "unisex"),
        "origin": lambda v: v in languages,
        "via": lambda v: v in languages,
        "root": lambda v: fold_form(v) != "",
        "meaning": lambda v: bool(gloss_words(v)),
        "source": lambda v: v in data["sourceTags"],
        "kind": lambda v: v in _KINDS,
        "layer": lambda v: v in layers,
        "certainty": lambda v: v in CERTAINTIES,
        "parts": lambda v: bool(re.fullmatch(r"\d{1,2}", v)),
        "length": lambda v: bool(re.fullmatch(r"\d{1,2}", v)),
        "century": lambda v: bool(re.fullmatch(r"-?\d{1,2}", v)) and int(v) != 0,
        "theme": lambda v: v in THEMES,
        "rank": lambda v: v in RANKS,
        "common": lambda v: v in COMMONNESS,
        "today": lambda v: v in TODAY,
        "shared": lambda v: v in ("yes", "no"),
        "same": lambda v: any(g["id"] == v and any(m["culture"] == culture["id"] for m in g["members"])
                              for g in data.get("sameNames") or []),
        "starts": lambda v: _letters(v) != "",
        "ends": lambda v: _letters(v) != "",
    }[q["field"]]
    for v in q["values"]:
        if not ok(v):
            raise ValueError(f'{q["field"]} "{v}" is not something {culture["id"]} has')


def _letters(s: str) -> str:
    """Letters only, lower case, as starts and ends compare them."""
    return "".join(ch for ch in s.lower() if ch.isalpha())


def _number_of(field: str, n: Dict[str, Any]) -> Optional[int]:
    if field == "century":
        return n.get("century")  # None when none is recorded: it answers no comparison
    return n["partCount"] if field == "parts" else len(_letters(n["plain"]))


def _field_has(field: str, v: str, n: Dict[str, Any]) -> bool:
    if field in _NUMBER_FIELDS:
        return _number_of(field, n) == int(v)
    if field == "theme":
        return v in (n.get("themes") or [])
    if field == "rank":
        return v in (n.get("ranks") or [])
    if field in ("common", "today"):
        return n.get(field) == v
    if field == "shared":
        return bool(n.get("same")) == (v == "yes")
    if field == "same":
        return n.get("same") == v
    if field == "starts":
        return any(_letters(x).startswith(_letters(v)) for x in (n["name"], n["plain"]))
    if field == "ends":
        return any(_letters(x).endswith(_letters(v)) for x in (n["name"], n["plain"]))
    if field == "name":
        return n["name"] == v or n["plain"].lower() == v.lower()
    if field == "gender":
        return n.get("gender") == v
    if field == "kind":
        return n.get("kind") == v
    if field == "source":
        return v in (n.get("sources") or [])
    if field == "layer":
        return not n.get("layers") or v in n["layers"]
    if field == "certainty":
        return (n.get("certainty") or "settled") == v
    if field == "origin":
        return v in n["origins"] or v in n["originFamilies"]
    if field == "via":
        return v in n["via"] or v in n["viaFamilies"]
    if field == "root":
        return fold_form(v) in {p["fold"] for p in n["parts"]}
    if field == "meaning":
        words = set(gloss_words(n["meaning"]))
        for p in n["parts"]:
            words |= set(gloss_words(p["gloss"]))
        return all(w in words for w in gloss_words(v))
    return False


def matches_query(q: Dict[str, Any], n: Dict[str, Any]) -> bool:
    op = q["op"]
    if op == "and":
        return matches_query(q["left"], n) and matches_query(q["right"], n)
    if op == "or":
        return matches_query(q["left"], n) or matches_query(q["right"], n)
    if op == "not":
        return not matches_query(q["arg"], n)
    if q.get("cmp"):
        have, want = _number_of(q["field"], n), int(q["values"][0])
        if have is None:
            return False
        return {"<": have < want, "<=": have <= want, ">": have > want, ">=": have >= want}[q["cmp"]]
    hit = any(_field_has(q["field"], v, n) for v in q["values"])
    return not hit if q["negated"] else hit


def query_names(culture: Dict[str, Any], layer: Optional[str], given_q: Optional[Dict[str, Any]],
                surname_q: Optional[Dict[str, Any]]):
    """The entries a query picks, in list order."""
    g = [n for n in culture["given"] if _in_layer(n, layer) and (not given_q or matches_query(given_q, n))]
    s = [n for n in culture["surnameList"] if _in_layer(n, layer) and (not surname_q or matches_query(surname_q, n))]
    return g, s


def _in_layer(entry: Dict[str, Any], layer: Optional[str]) -> bool:
    return layer is None or not entry.get("layers") or layer in entry["layers"]


def select_names(culture: Dict[str, Any], layer: Optional[str], given: Optional[Dict[str, List[str]]],
                 surnames: Optional[Dict[str, List[str]]], family_ids: set):
    """The entries a selection picks, in list order."""
    g = [n for n in culture["given"] if _in_layer(n, layer) and (not given or meets(n, given, family_ids))]
    s = [n for n in culture["surnameList"] if _in_layer(n, layer) and (not surnames or meets(n, surnames, family_ids))]
    return g, s


def real_settings_from_config(config) -> Dict[str, Any]:
    """The ``names.real`` block: layer, spelling, region, select, select_surnames, query, query_surnames, allow, min_pool."""
    block = config.get("names.real") or {}
    return dict(block) if isinstance(block, dict) else {}


NAME_LIST_SCHEMA = "worldgen/namelist@0.1"


def read_name_list(path: Path) -> Dict[str, Any]:
    """A ready-made list file written by world-building's ``names --export-list``, checked for shape."""
    try:
        with open(path, encoding="utf-8") as f:
            listed = json.load(f)
    except (OSError, ValueError) as e:
        raise ValueError(f"cannot read the name list {path}: {e}") from None
    _check_name_list(listed, str(path))
    return listed


def _check_name_list(listed: Any, where: str) -> None:
    if not isinstance(listed, dict) or listed.get("schema") != NAME_LIST_SCHEMA:
        raise ValueError(f"{where} is not a name list ({NAME_LIST_SCHEMA}); make one with world-building's "
                         f"'names --real <culture> --export-list <file>'.")
    if not isinstance(listed.get("culture"), dict) or not listed["culture"].get("id"):
        raise ValueError(f"{where}: the name list names no culture.")
    for key in ("given", "surnames", "patronyms"):
        if not isinstance(listed.get(key), list):
            raise ValueError(f"{where}: the name list has no {key!r} list.")
    for n in listed["given"]:
        if not isinstance(n, dict) or not n.get("name") or n.get("gender") not in ("female", "male", "unisex"):
            raise ValueError(f"{where}: a given name needs a name and a gender (female, male or unisex): {n!r}")
    for n in listed["surnames"]:
        if not isinstance(n, dict) or not n.get("name"):
            raise ValueError(f"{where}: a surname needs a name: {n!r}")
    for n in listed["patronyms"]:
        if not isinstance(n, dict) or not n.get("male") or not n.get("female"):
            raise ValueError(f"{where}: a patronymic needs a male and a female form: {n!r}")
    if listed.get("custom") not in ("list", "patronymic", "none"):
        raise ValueError(f"{where}: custom is {listed.get('custom')!r}; expected list, patronymic or none.")


def bank_from_name_list(bank_key: str, listed: Dict[str, Any], settings: Dict[str, Any]) -> Dict[str, Any]:
    """The bank for a ready-made list (``names.real.list``): the names exactly as the file gives them.

    world-building chose and spelt the names and built every surname form and patronymic, so
    nothing is chosen, respelt or built here. A setting that would choose or spell is refused,
    because the list already holds the answer.
    """
    _check_name_list(listed, "names.real.list")
    culture_id = bank_key.strip().lower()[len(REAL_PREFIX):]
    if listed["culture"]["id"] != culture_id:
        raise ValueError(f"names.person_bank is {bank_key!r}, but names.real.list holds "
                         f"{listed['culture']['id']} names ({listed.get('style')}).")
    extra = [k for k in ("layer", "spelling", "region", "select", "select_surnames", "query", "query_surnames", "allow")
             if settings.get(k)]
    if extra:
        raise ValueError(f"names.real.list is a ready-made list ({listed.get('style')}); it already holds the choice "
                         f"and the spelling, so drop names.real.{', names.real.'.join(extra)} (or make the list again "
                         f"in world-building with those settings).")
    min_pool = settings.get("min_pool", DEFAULT_MIN_POOL)
    if not isinstance(min_pool, int) or isinstance(min_pool, bool) or min_pool < 1:
        raise ValueError(f"names.real.min_pool is {min_pool!r}; expected a whole number from 1.")
    firsts: Dict[str, List[str]] = {"male": [], "female": []}
    for n in listed["given"]:
        for g in (("male", "female") if n["gender"] == "unisex" else (n["gender"],)):
            firsts[g].append(n["name"])
    for g in ("female", "male"):
        if len(firsts[g]) < min_pool:
            who = "women's" if g == "female" else "men's"
            raise ValueError(f"names.real.list ({listed.get('style')}) holds {len(firsts[g])} {who} names; "
                             f"at least {min_pool} are needed (names.real.min_pool).")
    custom = listed["custom"]
    surnames = [{"name": s["name"], "female": s.get("female"), "male": s.get("male")} for s in listed["surnames"]]
    return {
        "mode": "drawn",
        "_key": f"{REAL_PREFIX}{culture_id}",
        "first_name": firsts,
        "last_name": [s["name"] for s in surnames] if custom == "list" else [],
        "real": {
            "culture": culture_id,
            "name": listed["culture"].get("name"),
            "layer": listed.get("layer"),
            "spelling": listed.get("spelling") or "original",
            "region": listed.get("region"),
            "order": listed.get("order"),
            "custom": custom,
            "patronyms": [{"male": p["male"], "female": p["female"]} for p in listed["patronyms"]] if custom == "patronymic" else [],
            "surnames": surnames,
            "given_count": len(listed["given"]),
            "list_style": listed.get("style"),
        },
    }


def build_real_bank(bank_key: str, data: Dict[str, Any], settings: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """A drawn name bank for ``real:<culture>`` under the author's settings.

    Raises ValueError, naming the setting, on anything unusable: an unknown
    culture or layer, a misspelt criterion, a name not in the culture, both a
    selection and an allow list, or too few names left.
    """
    settings = settings or {}
    if settings.get("list"):
        # A ready-made list from world-building: no rule of this module chooses or builds a name.
        return bank_from_name_list(bank_key, settings["list"], settings)
    culture_id = bank_key.strip().lower()[len(REAL_PREFIX):]
    cultures = {c["id"]: c for c in data["cultures"]}
    if culture_id not in cultures:
        raise ValueError(f"names.person_bank is {bank_key!r}, but there is no real culture {culture_id!r}. "
                         f"Available: {', '.join('real:' + c for c in cultures)}.")
    c = cultures[culture_id]
    layer = settings.get("layer") or None
    layers = {l["id"]: l for l in c.get("layers") or []}
    if layer is not None and layer not in layers:
        raise ValueError(f"names.real.layer is {layer!r}; {culture_id} has "
                         f"{'layers ' + ', '.join(layers) if layers else 'no layers'}.")
    spelling = settings.get("spelling") or "original"
    if spelling not in ("original", "plain"):
        raise ValueError(f"names.real.spelling is {spelling!r}; expected original or plain.")
    region_id = settings.get("region") or None
    regions = {r["id"]: r for r in c.get("regions") or []}
    if region_id is not None and region_id not in regions:
        raise ValueError(f"names.real.region is {region_id!r}; {culture_id} has "
                         f"{'regions ' + ', '.join(regions) if regions else 'no regional spellings recorded'}.")
    region = regions.get(region_id) if region_id else None
    min_pool = settings.get("min_pool", DEFAULT_MIN_POOL)
    if not isinstance(min_pool, int) or isinstance(min_pool, bool) or min_pool < 1:
        raise ValueError(f"names.real.min_pool is {min_pool!r}; expected a whole number from 1.")
    family_ids = {f["id"] for f in data["families"]}
    allow = settings.get("allow")
    has_select = bool(settings.get("select") or settings.get("select_surnames"))
    has_query = bool(settings.get("query") or settings.get("query_surnames"))
    if has_select and has_query:
        raise ValueError("names.real: give select or query, not both (a query can say everything select can).")
    where = f"{culture_id}{'.' + layer if layer else ''}"
    if allow and (has_select or has_query):
        raise ValueError("names.real: give select or allow, not both (a selection is a way to make the list).")

    if allow:
        if not isinstance(allow, dict) or not isinstance(allow.get("given"), list):
            raise ValueError("names.real.allow needs a 'given' list (and optionally a 'surnames' list).")
        given_all = [n for n in c["given"] if _in_layer(n, layer)]
        surnames_all = [n for n in c["surnameList"] if _in_layer(n, layer)]
        known_g = {n["name"] for n in given_all}
        known_s = {n["name"] for n in surnames_all}
        unknown = [n for n in allow["given"] if n not in known_g]
        if unknown:
            raise ValueError(f"names.real.allow: not given names of {where}: {', '.join(unknown)}")
        unknown = [n for n in (allow.get("surnames") or []) if n not in known_s]
        if unknown:
            raise ValueError(f"names.real.allow: not surnames of {where}: {', '.join(unknown)}")
        keep_g = set(allow["given"])
        keep_s = set(allow["surnames"]) if allow.get("surnames") is not None else None
        given = [n for n in given_all if n["name"] in keep_g]
        surnames = [n for n in surnames_all if keep_s is None or n["name"] in keep_s]
        narrowed_surnames = keep_s is not None
        how = "names.real.allow"
    elif has_query:
        def one(key, scope):
            text = settings.get(key)
            if not text:
                return None
            try:
                q = parse_query(str(text), scope)
                check_query(q, scope, c, data)
            except ValueError as e:
                raise ValueError(f"names.real.{key}: {e}") from None
            return q
        gq, sq = one("query", "given"), one("query_surnames", "surnames")
        given, surnames = query_names(c, layer, gq, sq)
        narrowed_surnames = sq is not None
        how = "names.real.query"
    else:
        gc = parse_criteria(settings.get("select"), "given", data) if settings.get("select") else None
        sc = parse_criteria(settings.get("select_surnames"), "surnames", data) if settings.get("select_surnames") else None
        given, surnames = select_names(c, layer, gc, sc, family_ids)
        narrowed_surnames = sc is not None
        how = "names.real.select"

    custom = (layers.get(layer) or {}).get("surnames") or c["surnames"] if layer else c["surnames"]
    plain = spelling == "plain"
    # A region respells every name after the choice (world-building's test checks it spells all of
    # them); plain letters, when asked, apply after the region. It is the same people either way.
    if region:
        table = region["plainSpellings"] if plain else region["spellings"]
        spell = lambda e: table[e["name"]]  # noqa: E731
        respell = lambda x: table.get(x, x)  # noqa: E731
    else:
        spell = (lambda e: e["plain"]) if plain else (lambda e: e["name"])  # noqa: E731
        respell = None

    firsts: Dict[str, List[str]] = {"male": [], "female": []}
    for n in given:
        for g in (("male", "female") if n["gender"] == "unisex" else (n["gender"],)):
            firsts[g].append(spell(n))
    # A novel has people of both genders, so both lists must hold enough names.
    if has_select or has_query or allow:
        for g in ("female", "male"):
            if len(firsts[g]) < min_pool:
                who = "women's" if g == "female" else "men's"
                raise ValueError(
                    f"{how} leaves {len(firsts[g])} {who} name{'s' if len(firsts[g]) != 1 else ''} in {where}"
                    f"{' (' + ', '.join(firsts[g]) + ')' if firsts[g] else ''}; at least {min_pool} are needed "
                    f"(names.real.min_pool)."
                )
        if narrowed_surnames and custom == "list" and len(surnames) < min_pool:
            raise ValueError(f"{how} leaves {len(surnames)} surnames in {where}; at least {min_pool} are needed "
                             f"(names.real.min_pool).")

    fathers = [n for n in given if n["gender"] != "female"]
    surname_forms = []
    for s in surnames:
        forms = (s.get("plainForms") if plain else s.get("forms")) or {}
        if respell:
            forms = {g: respell(f) for g, f in forms.items()}
        surname_forms.append({"name": spell(s), "female": forms.get("female"), "male": forms.get("male")})
    # Every patronymic whole, a man's and a woman's, by father: a region's own forms where it
    # writes them whole (cultures built on a stem), else its affixes or the culture's on the father.
    patronyms = []
    if custom == "patronymic" and c.get("patronymic"):
        affixes = (c.get("plainPatronymic") if plain else None) or c["patronymic"]
        if region and region.get("patronymic"):
            affixes = (region.get("plainPatronymic") if plain else None) or region["patronymic"]
        whole = (region.get("plainPatronymics") if plain else region.get("patronymics")) if region else None
        for n in fathers:
            if whole:
                patronyms.append(dict(whole[n["name"]]))
                continue
            stem = spell(n) if region else ((n.get("plainPatronymStem") if plain else n.get("patronymStem")) or spell(n))
            patronyms.append({g: f"{affixes[g].get('prefix', '')}{stem}{affixes[g].get('suffix', '')}" for g in ("male", "female")})
    return {
        "mode": "drawn",
        "_key": f"{REAL_PREFIX}{culture_id}",
        "first_name": firsts,
        # Read by the generic drawn path only when the custom is "list".
        "last_name": [s["name"] for s in surname_forms] if custom == "list" else [],
        "real": {
            "culture": culture_id,
            "name": c["name"],
            "layer": layer,
            "spelling": spelling,
            "region": region_id,
            "order": c["order"],
            "custom": custom,
            "patronyms": patronyms,
            "surnames": surname_forms,
            "given_count": len(given),
        },
    }


def _label_text(n: Dict[str, Any]) -> str:
    """An entry's hand labels as a comment, e.g. " · war, rule · ruler · 7 c. · rare · not in use today"."""
    c = n.get("century")
    century = "" if c is None else (f"{-c} c. BC" if c < 0 else f"{c} c.")
    today = {"yes": "in use today", "changed": "in use today in a changed form", "no": "not in use today"}.get(n.get("today"), "")
    bits = [", ".join(n.get("themes") or []), ", ".join(n.get("ranks") or []), century, n.get("common") or "", today]
    return "".join(f" · {b}" for b in bits if b)


def allow_list_yaml(data: Dict[str, Any], culture_id: str, layer: Optional[str], given, surnames,
                    region: Optional[str] = None) -> str:
    """A ``names.real.allow`` block for config.yaml, each name with its etymology as a comment.

    Delete a line to take a name off the list; a name not on it is never drawn. With a region,
    the list keeps each name's list spelling (that is what ``allow`` matches) and the comment
    starts with how the region writes it.
    """
    c = next(c for c in data["cultures"] if c["id"] == culture_id)
    table = next((r["spellings"] for r in c.get("regions") or [] if r["id"] == region), None) if region else None
    shown = (lambda n: f"written {table[n]} · " if table and table.get(n, n) != n else "")  # noqa: E731
    width = max([12] + [len(n["name"]) + 6 for n in list(given) + list(surnames)])

    def line(name: str, about: str) -> str:
        return f"      - {json.dumps(name, ensure_ascii=False):<{width}}# {about}"

    out = [
        f"# {c['name']}{', layer ' + layer if layer else ''}{', spelt as in region ' + region if region else ''}."
        " Delete a line to take a name off the list.",
        "names:",
        f"  person_bank: real:{culture_id}",
        "  real:",
    ]
    if layer:
        out.append(f"    layer: {layer}")
    if region:
        out.append(f"    region: {region}")
    out += ["    allow:", "      given:"]
    for n in given:
        src = n.get("sources") or []
        out.append(line(n["name"], f"{shown(n['name'])}{n['gender']} · {n['from']} {n['roots']}, \"{n['meaning']}\""
                        + (f" · {', '.join(src)}" if src else "")
                        + (f" · origin {n['certainty']}" if n.get("certainty") else "") + _label_text(n)))
    if c["surnameList"]:
        out.append("      surnames:")
        for n in surnames:
            out.append(line(n["name"], f"{shown(n['name'])}{n['kind']} · {n['from']} {n['roots']}, \"{n['meaning']}\""
                            + (f" · origin {n['certainty']}" if n.get("certainty") else "") + _label_text(n)))
    return "\n".join(out) + "\n"
