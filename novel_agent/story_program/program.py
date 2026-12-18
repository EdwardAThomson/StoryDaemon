"""Read and check a story program, and turn it into a list of steps.

A story program looks like Python and is read by Python's own parser, but it
is NEVER run as Python: a program the agent writes could otherwise do
anything. Instead this module walks the parsed program, allows only a handful
of story functions, plain values, lists and variables, and builds the steps
itself. Anything else (imports, attribute access, loops, other functions) is
refused with its line number.

The language, as one scene::

    cast = [C000, C001]
    before = context(4) + facts(scenes[3]) + canon([C000, C001, L003])

    plan = [
        paragraph("action", C000, "arrives at the office after closing"),
        dialog(C001, C000, "make her leave without asking about the ledger"),
        paragraph("thoughts", C000, "realises he is protecting someone",
                  sees=ENDING),
    ]

    scenes[4] = scene(plan, L003, before, cast)

People and places are written only as ids. Python fills in the names when the
scene is written, so a program can never bring in a name from outside the
name generator.

The checks hold the program to what StoryDaemon already enforces:

- every id is a real record, every person in a step is in the scene's cast,
  dead or missing people do not act, speak or listen, and a destroyed or
  inaccessible place is not a setting;
- every dialogue turn has a listener who is present and is not the speaker;
- the mix of paragraph kinds stays within the targets Python sampled from the
  older novels (the same targets and tolerance as ``agent/paragraph_plan.py``),
  so the agent chooses the order, the people and what happens while Python
  owns the proportions;
- the steps' lengths fit the scene's word budget;
- no unrecorded person is named in a step's text.

Pure logic: no I/O, no model calls, no state. Problems that refuse a program
raise ``ProgramError`` with every problem listed; softer findings come back as
``Program.warnings``.
"""

import ast
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from ..agent.paragraph_plan import allowed_range, total_range
from ..agent.scene_skeleton import MODE_GUIDE, _word_range, mode_word_stats

# The story functions a program may call.
FUNCTIONS = ("paragraph", "dialog", "scene", "context", "facts", "canon")
# Names a program may not assign to.
RESERVED = set(FUNCTIONS) | {"ENDING", "scenes"}

# Record ids as minted by MemoryManager: C000, L003, F001, ...
ID_RE = re.compile(r"^[A-Z]{1,2}\d{3,}$")

# Plain words for the paragraph kinds, mapped to the block grammar's names.
# Every paragraph kind Python's sampled plan uses (scene_skeleton.MODE_GUIDE),
# so a program can be held to the same mix today's paragraph plan is.
KINDS = {
    "action": "ACTION",
    "thoughts": "INTERIORITY",
    "background": "LORE",
    "setting": "SETTING",
    "appearance": "CHARACTER_DESC",
    "transition": "TRANSITION",
    # the grammar's own names are accepted too
    "interiority": "INTERIORITY",
    "lore": "LORE",
    "character_desc": "CHARACTER_DESC",
}
PLAIN_KIND = {"ACTION": "action", "INTERIORITY": "thoughts", "LORE": "background",
              "SETTING": "setting", "CHARACTER_DESC": "appearance",
              "TRANSITION": "transition", "DIALOGUE": "dialogue"}
LENGTHS = ("short", "long")

# A scene's planned words may run this fraction over or under its budget.
WORD_BUDGET_TOLERANCE = 0.25
# An ENDING step earlier than this fraction of the scene is warned about.
EARLY_ENDING_FRACTION = 2 / 3
MAX_SOURCE_CHARS = 20000

UNAVAILABLE = {"dead", "missing", "destroyed", "inaccessible"}

# The parsed-program node types a story program may contain.
_ALLOWED_NODES = (
    ast.Module, ast.Assign, ast.Expr, ast.Name, ast.Load, ast.Store,
    ast.Constant, ast.List, ast.Call, ast.keyword, ast.BinOp, ast.Add,
    ast.Subscript,
)


class ProgramError(ValueError):
    """The program was refused. ``problems`` lists every reason, in plain words.

    ``stage`` says how far the checker got. ``"read"``: the text could not be
    read as a story program (not Python, a construct outside the language, a
    call that is not a story function), so none of the story checks ran.
    ``"story"``: it was read whole and the story checks found the problems.
    The two need telling apart because a program refused at reading has not
    yet been told anything about its cast, its mix or its length."""

    def __init__(self, problems: List[str], stage: str = "story"):
        self.problems = list(problems)
        self.stage = stage
        super().__init__("; ".join(self.problems))


def expected_words(kind: str) -> float:
    """The words one step of this kind is counted as: the kind's measured
    average, the figure the paragraph plan itself sizes a scene by
    (``scene_skeleton.mean_expected_words``).

    Not the middle of the kind's range. Paragraph lengths are skewed (a
    DIALOGUE paragraph runs 22 words at the median and 41.5 on average), so
    the middle of the p25-p75 range sits 20-30% under the average, and a count
    built on it refused a program whose steps matched Python's own plan
    (2026-12-13: the sampled plan for a 1,400-word scene counted as 1,053)."""
    stats = mode_word_stats().get(kind) or {}
    mean = stats.get("mean")
    if mean:
        return float(mean)
    lo, hi = _word_range(kind)
    return (lo + hi) / 2.0


@dataclass
class Entity:
    """What the checker needs to know about one record."""
    id: str
    kind: str                       # "character" | "location" | anything else
    name: str = ""
    status: str = ""                # "" or alive/intact, or dead/missing/destroyed/inaccessible
    last_scene: Optional[int] = None  # the last scene this character appeared in


@dataclass
class Ref:
    """A piece of story context a step or scene is given, looked up at run time."""
    what: str                       # "context" | "facts" | "canon"
    scene: Optional[int] = None     # for context(n) and facts(scenes[n])
    ids: List[str] = field(default_factory=list)  # for canon([...])

    def key(self) -> Tuple:
        return (self.what, self.scene, tuple(self.ids))


@dataclass
class Step:
    """One writing call."""
    kind: str                       # ACTION | INTERIORITY | LORE | DIALOGUE
    who: str                        # point of view, or the speaker
    text: str                       # what happens, or what the speaker wants
    listener: str = ""
    sees: List[Ref] = field(default_factory=list)  # extra context for this step
    ending: bool = False            # this step may see the scene's turn
    length: str = ""                # "", "short" or "long"
    line: int = 0

    def word_range(self) -> Tuple[int, int]:
        lo, hi = _word_range(self.kind)
        mid = (lo + hi) // 2
        if self.length == "short":
            return lo, mid
        if self.length == "long":
            return mid, hi
        return lo, hi

    def expected_words(self) -> float:
        """What this step counts as toward the scene's word budget: the
        kind's average, moved by "short" or "long" in the proportion they
        move the middle of the step's range."""
        base = expected_words(self.kind)
        if not self.length:
            return base
        lo, hi = _word_range(self.kind)
        a, b = self.word_range()
        return base * (a + b) / float(lo + hi)


@dataclass
class ScenePlan:
    number: int
    setting: str
    cast: List[str]
    context: List[Ref]
    steps: List[Step]
    line: int = 0

    def kind_counts(self) -> Dict[str, int]:
        return dict(Counter(s.kind for s in self.steps))

    def planned_words(self) -> int:
        return int(round(sum(s.expected_words() for s in self.steps)))


@dataclass
class Program:
    scenes: List[ScenePlan]
    warnings: List[str] = field(default_factory=list)
    source: str = ""

    def to_dict(self) -> dict:
        """The step list, for saving beside the plan."""
        return {"scenes": [asdict(s) for s in self.scenes],
                "warnings": list(self.warnings),
                "source": self.source}


# ---------------------------------------------------------------- values

class _Id(str):
    """An id written bare in the program (C000), as opposed to a quoted string."""


@dataclass
class _Ctx:
    """Context pieces, and whether the scene's turn (ENDING) is among them."""
    refs: List[Ref]
    ending: bool = False

    def __add__(self, other: "_Ctx") -> "_Ctx":
        refs = list(self.refs)
        seen = {r.key() for r in refs}
        for r in other.refs:
            if r.key() not in seen:
                refs.append(r)
                seen.add(r.key())
        return _Ctx(refs, self.ending or other.ending)


@dataclass
class _SceneNo:
    number: int


@dataclass
class _SceneVal:
    plan: List[Step]
    setting: str
    context: _Ctx
    cast: List[str]
    line: int


# Plain words for the Python constructs a model reaches for most often. The
# type's own name ("IfExp") tells the writer of the program nothing.
_REFUSED_IN_PLAIN_WORDS = {
    "IfExp": "'if' is not allowed; write the value itself (for a person or "
             "place, the bare id)",
    "If": "'if' is not allowed; write the steps the scene has",
    "For": "loops are not allowed; write each step out",
    "While": "loops are not allowed; write each step out",
    "ListComp": "loops are not allowed; write each step out",
    "GeneratorExp": "loops are not allowed; write each step out",
    "FunctionDef": "new functions cannot be defined; use the story functions",
    "Lambda": "new functions cannot be defined; use the story functions",
    "Import": "imports are not allowed",
    "ImportFrom": "imports are not allowed",
    "Attribute": "dots are not allowed; write ids and story functions bare",
    "JoinedStr": "f-strings are not allowed; write the text plainly in quotes",
    "Compare": "comparisons are not allowed",
    "BoolOp": "'and' and 'or' are not allowed",
    "UnaryOp": "'not' and minus signs are not allowed",
    "Dict": "{...} is not allowed; use a list of ids",
    "Set": "{...} is not allowed; use a list of ids",
    "Tuple": "(a, b) groups are not allowed; use a list [a, b]",
    "Starred": "* is not allowed",
    "AugAssign": "+= is not allowed; build the list in one assignment",
}


def _refused_node(node) -> str:
    name = type(node).__name__
    return _REFUSED_IN_PLAIN_WORDS.get(
        name, f"{name} is not allowed in a story program")


class _Refuse(Exception):
    pass


# ---------------------------------------------------------------- reader

class _Reader:
    """Builds the steps from the parsed program, never executing it."""

    def __init__(self):
        self.env: Dict[str, object] = {}
        self.scenes: Dict[int, ScenePlan] = {}
        self.problems: List[str] = []

    def fail(self, node, message: str):
        raise _Refuse(f"line {getattr(node, 'lineno', '?')}: {message}")

    # statements --------------------------------------------------------

    def statement(self, node):
        if isinstance(node, ast.Expr):
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                return              # a bare string is a note; ignore it
            self.fail(node, "a line must assign something (name = ...); "
                            "a bare call does nothing")
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            self.fail(node, "only simple assignments (name = ...) are allowed")
        target, value = node.targets[0], self.value(node.value)
        if isinstance(target, ast.Name):
            name = target.id
            if name in RESERVED:
                self.fail(node, f"{name!r} is a story word and cannot be assigned to")
            if ID_RE.match(name):
                self.fail(node, f"{name!r} looks like a record id and cannot be "
                                f"assigned to")
            if isinstance(value, _SceneVal):
                self.fail(node, "a scene must be assigned to scenes[n], "
                                "e.g. scenes[4] = scene(...)")
            self.env[name] = value
            return
        if isinstance(target, ast.Subscript):
            number = self.scene_index(target)
            if not isinstance(value, _SceneVal):
                self.fail(node, f"scenes[{number}] must be given a scene(...)")
            if number in self.scenes:
                self.fail(node, f"scenes[{number}] is written twice")
            self.scenes[number] = ScenePlan(
                number=number, setting=value.setting, cast=list(value.cast),
                context=list(value.context.refs), steps=list(value.plan),
                line=node.lineno)
            return
        self.fail(node, "only a name or scenes[n] can be assigned to")

    def scene_index(self, node) -> int:
        if not (isinstance(node.value, ast.Name) and node.value.id == "scenes"):
            self.fail(node, "only scenes[n] can be indexed")
        idx = node.slice
        if not (isinstance(idx, ast.Constant) and type(idx.value) is int
                and idx.value >= 0):
            self.fail(node, "a scene number must be a whole number, e.g. scenes[4]")
        return idx.value

    # expressions -------------------------------------------------------

    def value(self, node):
        if isinstance(node, ast.Constant):
            if type(node.value) in (str, int):
                return node.value
            self.fail(node, f"{node.value!r} is not allowed; use text in quotes "
                            f"or a whole number")
        if isinstance(node, ast.Name):
            name = node.id
            if name == "ENDING":
                return _Ctx([], ending=True)
            if name in self.env:
                return self.env[name]
            if name in FUNCTIONS:
                self.fail(node, f"{name} must be called, e.g. {name}(...)")
            if name == "scenes":
                self.fail(node, "use scenes[n] for one scene")
            if ID_RE.match(name):
                return _Id(name)
            self.fail(node, f"{name!r} is not defined (people and places are "
                            f"written as ids, e.g. C001)")
        if isinstance(node, ast.List):
            return [self.value(e) for e in node.elts]
        if isinstance(node, ast.Subscript):
            return _SceneNo(self.scene_index(node))
        if isinstance(node, ast.BinOp):
            left, right = self.value(node.left), self.value(node.right)
            if isinstance(left, _Ctx) and isinstance(right, _Ctx):
                return left + right
            if isinstance(left, list) and isinstance(right, list):
                return left + right
            self.fail(node, "+ joins context (context, facts, canon, ENDING) or "
                            "two lists")
        if isinstance(node, ast.Call):
            return self.call(node)
        self.fail(node, _refused_node(node))

    def bind(self, node, params: Sequence[str], required: int,
             keywords_only: Sequence[str] = ()) -> Dict[str, object]:
        """Match a call's arguments to the function's parameters, by position
        then by name."""
        fname = node.func.id
        if len(node.args) > len(params):
            self.fail(node, f"{fname} takes at most {len(params)} values in order "
                            f"({', '.join(params)})")
        out = {p: self.value(a) for p, a in zip(params, node.args)}
        for kw in node.keywords:
            if kw.arg is None:
                self.fail(node, "** is not allowed")
            if kw.arg not in params and kw.arg not in keywords_only:
                allowed = list(params) + list(keywords_only)
                self.fail(node, f"{fname} has no {kw.arg!r}; it takes "
                                f"{', '.join(allowed)}")
            if kw.arg in out:
                self.fail(node, f"{fname} is given {kw.arg!r} twice")
            out[kw.arg] = self.value(kw.value)
        missing = [p for p in params[:required] if p not in out]
        if missing:
            self.fail(node, f"{fname} needs {', '.join(missing)}")
        return out

    def need_id(self, node, value, what: str) -> str:
        if not isinstance(value, _Id):
            self.fail(node, f"{what} must be a record id written bare, e.g. C001, "
                            f"not {value!r}")
        return str(value)

    def need_text(self, node, value, what: str) -> str:
        if not isinstance(value, str) or isinstance(value, _Id) or not value.strip():
            self.fail(node, f"{what} must be text in quotes")
        return value.strip()

    def step_extras(self, node, args) -> Tuple[List[Ref], bool, str]:
        sees, ending = [], False
        if "sees" in args:
            v = args["sees"]
            if not isinstance(v, _Ctx):
                self.fail(node, "sees must be context: context(n), facts(scenes[n]), "
                                "canon([...]) or ENDING, joined with +")
            sees, ending = list(v.refs), v.ending
        length = ""
        if "length" in args:
            length = args["length"]
            if length not in LENGTHS:
                self.fail(node, f"length must be one of {', '.join(LENGTHS)}")
        return sees, ending, length

    def call(self, node):
        if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS:
            called = node.func.id if isinstance(node.func, ast.Name) else ""
            if called.lower() in KINDS:
                self.fail(node, f"{called} is a paragraph kind, not a function; "
                                f"write paragraph(\"{called.lower()}\", pov, what)")
            if called.lower() == "dialogue":
                self.fail(node, "the function is spelt dialog(speaker, listener, aim)")
            self.fail(node, (f"{called} is not a story function; " if called else "")
                            + "only the story functions can be called: "
                            + ", ".join(FUNCTIONS))
        fname = node.func.id

        if fname == "paragraph":
            a = self.bind(node, ("kind", "pov", "what"), 3, ("sees", "length"))
            kind_word = self.need_text(node, a["kind"], "the paragraph kind").lower()
            if kind_word in ("dialog", "dialogue"):
                self.fail(node, "write speech with dialog(speaker, listener, aim)")
            if kind_word not in KINDS:
                self.fail(node, f"unknown paragraph kind {kind_word!r}; use "
                                f"action, thoughts, background, setting, "
                                f"appearance or transition")
            sees, ending, length = self.step_extras(node, a)
            return Step(kind=KINDS[kind_word],
                        who=self.need_id(node, a["pov"], "the point of view"),
                        text=self.need_text(node, a["what"], "what happens"),
                        sees=sees, ending=ending, length=length, line=node.lineno)

        if fname == "dialog":
            a = self.bind(node, ("speaker", "listener", "aim"), 3, ("sees", "length"))
            sees, ending, length = self.step_extras(node, a)
            return Step(kind="DIALOGUE",
                        who=self.need_id(node, a["speaker"], "the speaker"),
                        listener=self.need_id(node, a["listener"], "the listener"),
                        text=self.need_text(node, a["aim"], "what the speaker wants"),
                        sees=sees, ending=ending, length=length, line=node.lineno)

        if fname == "scene":
            a = self.bind(node, ("plan", "setting", "context", "cast"), 4)
            plan = a["plan"]
            if not isinstance(plan, list) or not plan:
                self.fail(node, "a scene's plan must be a list of paragraph(...) "
                                "and dialog(...) steps")
            for s in plan:
                if not isinstance(s, Step):
                    self.fail(node, "every item of a scene's plan must be a "
                                    "paragraph(...) or dialog(...)")
            ctx = a["context"]
            if not isinstance(ctx, _Ctx):
                self.fail(node, "a scene's context must be context(n), "
                                "facts(scenes[n]) or canon([...]), joined with +")
            if ctx.ending:
                self.fail(node, "ENDING cannot be given to the whole scene; mark "
                                "only the step that lands the turn with sees=ENDING")
            cast = a["cast"]
            if not isinstance(cast, list) or not cast:
                self.fail(node, "a scene's cast must be a list of ids, e.g. [C000, C001]")
            cast_ids = [self.need_id(node, c, "every cast member") for c in cast]
            return _SceneVal(plan=plan,
                             setting=self.need_id(node, a["setting"], "the setting"),
                             context=ctx, cast=cast_ids, line=node.lineno)

        if fname == "context":
            a = self.bind(node, ("n",), 1)
            n = a["n"]
            if type(n) is not int or n < 0:
                self.fail(node, "context(n) needs a scene number")
            return _Ctx([Ref("context", scene=n)])

        if fname == "facts":
            a = self.bind(node, ("scene",), 1)
            s = a["scene"]
            if isinstance(s, _SceneNo):
                n = s.number
            elif type(s) is int and s >= 0:
                n = s
            else:
                self.fail(node, "facts needs a scene, e.g. facts(scenes[3])")
            return _Ctx([Ref("facts", scene=n)])

        if fname == "canon":
            a = self.bind(node, ("ids",), 1)
            ids = a["ids"]
            if isinstance(ids, _Id):
                ids = [ids]
            if not isinstance(ids, list) or not ids:
                self.fail(node, "canon needs a list of ids, e.g. canon([C000, L003])")
            return _Ctx([Ref("canon", ids=[self.need_id(node, i, "canon") for i in ids])])

        self.fail(node, f"{fname} is not callable here")  # pragma: no cover


# ---------------------------------------------------------------- the story checks

def _check_scene(plan: ScenePlan, roster: Mapping[str, Entity],
                 targets: Optional[Dict[str, int]],
                 word_budget: Optional[int],
                 known_scenes: Optional[set],
                 name_check: Optional[Callable[[str], List[str]]],
                 ) -> Tuple[List[str], List[str]]:
    """(problems, warnings) for one scene."""
    problems: List[str] = []
    warnings: List[str] = []
    tag = f"scene {plan.number}"

    def entity(i: str, line: int, as_kind: Optional[str] = None) -> Optional[Entity]:
        e = roster.get(i)
        if e is None:
            problems.append(f"line {line}: {i} is not a record in this story")
            return None
        if as_kind and e.kind != as_kind:
            problems.append(f"line {line}: {i} is a {e.kind or 'record'}, "
                            f"not a {as_kind}")
            return None
        return e

    # setting and cast
    setting = entity(plan.setting, plan.line, "location")
    if setting and setting.status in UNAVAILABLE:
        problems.append(f"line {plan.line}: {tag} is set at {plan.setting}, "
                        f"which is {setting.status}")
    seen = set()
    for c in plan.cast:
        if c in seen:
            problems.append(f"line {plan.line}: {c} is in the cast twice")
        seen.add(c)
        e = entity(c, plan.line, "character")
        if e and e.status in UNAVAILABLE:
            problems.append(f"line {plan.line}: {c} is {e.status} and cannot be "
                            f"in {tag}")
    cast = set(plan.cast)

    # context references
    def check_refs(refs: List[Ref], line: int):
        for r in refs:
            if r.what == "canon":
                for i in r.ids:
                    entity(i, line)
            elif r.what == "facts":
                if r.scene >= plan.number:
                    problems.append(f"line {line}: facts(scenes[{r.scene}]) is not "
                                    f"written before {tag}")
                elif known_scenes is not None and r.scene not in known_scenes:
                    problems.append(f"line {line}: scene {r.scene} has not been "
                                    f"written, so it has no facts")
            elif r.what == "context" and r.scene != plan.number:
                warnings.append(f"line {line}: {tag} is given context({r.scene}); "
                                f"did you mean context({plan.number})?")
    check_refs(plan.context, plan.line)

    # the steps
    for n, s in enumerate(plan.steps, 1):
        where = f"line {s.line}"
        if s.who not in cast:
            role = "the speaker" if s.kind == "DIALOGUE" else "the point of view"
            problems.append(f"{where}: {s.who} is {role} but is not in the cast "
                            f"of {tag}")
        if s.kind == "DIALOGUE":
            if s.listener == s.who:
                problems.append(f"{where}: {s.who} cannot speak to themselves; "
                                f"give a listener who is present")
            elif s.listener not in cast:
                problems.append(f"{where}: {s.listener} is the listener but is not "
                                f"in the cast of {tag}")
        check_refs(s.sees, s.line)

    # the ending: only a step marked ENDING sees the scene's turn
    ending_steps = [n for n, s in enumerate(plan.steps, 1) if s.ending]
    if not ending_steps:
        warnings.append(f"{tag}: no step is given ENDING, so no call is shown "
                        f"the scene's turn")
    else:
        early = [n for n in ending_steps
                 if n < EARLY_ENDING_FRACTION * len(plan.steps)]
        if early:
            warnings.append(f"{tag}: step {early[0]} of {len(plan.steps)} sees the "
                            f"ending; steps that see the turn early tend to give "
                            f"it away")

    # recent facts: a character last seen in an earlier scene whose facts were
    # not passed in may be written without what happened to them there
    passed = {r.scene for r in plan.context if r.what == "facts"}
    for s in plan.steps:
        passed |= {r.scene for r in s.sees if r.what == "facts"}
    for c in plan.cast:
        e = roster.get(c)
        if (e and e.last_scene is not None and e.last_scene < plan.number
                and e.last_scene not in passed):
            warnings.append(f"{tag}: {c} was last in scene {e.last_scene}, but "
                            f"facts(scenes[{e.last_scene}]) is not passed in")

    # the mix of paragraph kinds, held to Python's sampled targets
    if targets:
        want, got = dict(targets), plan.kind_counts()
        lo, hi = total_range(sum(want.values()))
        if not lo <= len(plan.steps) <= hi:
            problems.append(f"{tag}: {len(plan.steps)} steps; the scene needs "
                            f"{lo} to {hi}")
        for kind in MODE_GUIDE:
            a, b = allowed_range(want[kind]) if kind in want else (0, 1)
            if not a <= got.get(kind, 0) <= b:
                problems.append(f"{tag}: {got.get(kind, 0)} {PLAIN_KIND[kind]} "
                                f"paragraphs; use {a} to {b}")

    # the word budget
    if word_budget:
        planned = plan.planned_words()
        lo = int(word_budget * (1 - WORD_BUDGET_TOLERANCE))
        hi = int(word_budget * (1 + WORD_BUDGET_TOLERANCE))
        if not lo <= planned <= hi:
            fix = ("add steps, or mark some long" if planned < lo
                   else "drop steps, or mark some short")
            problems.append(f"{tag}: the steps come to about {planned} words; the "
                            f"scene's budget is {word_budget} ({lo} to {hi}). "
                            f"Each step counts as its kind's average length: "
                            f"{fix}")

    # no unrecorded person named in the steps' text
    if name_check is not None:
        try:
            names = name_check(" ".join(s.text for s in plan.steps))
        except Exception:  # noqa: BLE001  an instrument must not invent a refusal
            names = []
        for name in names:
            problems.append(f"{tag}: {name!r} is named but has no record; write "
                            f"people as ids from the cast, or by role")
    return problems, warnings


def compile_program(source: str,
                    roster: Mapping[str, Entity],
                    targets: Optional[Mapping[int, Dict[str, int]]] = None,
                    word_budgets: Optional[Mapping[int, int]] = None,
                    known_scenes: Optional[Sequence[int]] = None,
                    name_check: Optional[Callable[[str], List[str]]] = None,
                    ) -> Program:
    """Read, check and compile a story program. Raises ``ProgramError``.

    ``roster`` maps record ids to ``Entity``. ``targets`` maps a scene number
    to its sampled kind counts ({"DIALOGUE": 6, ...}, as
    ``paragraph_plan.targets`` gives them); ``word_budgets`` maps a scene
    number to its word target. ``known_scenes`` are the scenes already
    written (whose facts exist). ``name_check`` returns the unrecorded person
    names in a text (``name_hygiene``), as the paragraph plan uses it.
    """
    if not isinstance(source, str) or not source.strip():
        raise ProgramError(["the program is empty"], stage="read")
    if len(source) > MAX_SOURCE_CHARS:
        raise ProgramError([f"the program is longer than {MAX_SOURCE_CHARS} "
                            f"characters"], stage="read")
    try:
        tree = ast.parse(source, mode="exec")
    except SyntaxError as e:
        raise ProgramError([f"line {e.lineno}: the program cannot be read "
                            f"({e.msg})"], stage="read")

    # Refuse any construct outside the story language before building anything.
    refused = []
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            if isinstance(node, (ast.expr_context, ast.operator, ast.boolop,
                                 ast.unaryop, ast.cmpop)):
                continue    # the construct that holds it is reported instead
            line = f"line {getattr(node, 'lineno', '?')}: {_refused_node(node)}"
            if line not in refused:
                refused.append(line)
        elif isinstance(node, ast.Name) and node.id.startswith("_"):
            refused.append(f"line {node.lineno}: names starting with _ are not allowed")
        elif isinstance(node, ast.BinOp) and not isinstance(node.op, ast.Add):
            refused.append(f"line {node.lineno}: only + is allowed")
    if refused:
        raise ProgramError(refused, stage="read")

    reader = _Reader()
    try:
        for stmt in tree.body:
            reader.statement(stmt)
    except _Refuse as e:
        raise ProgramError([str(e)], stage="read")
    if not reader.scenes:
        raise ProgramError(["the program writes no scene; assign one with "
                            "scenes[n] = scene(...)"], stage="read")

    problems: List[str] = []
    warnings: List[str] = []
    known = set(known_scenes) if known_scenes is not None else None
    for number in sorted(reader.scenes):
        p, w = _check_scene(reader.scenes[number], roster,
                            (targets or {}).get(number),
                            (word_budgets or {}).get(number),
                            known, name_check)
        problems += p
        warnings += w
    if problems:
        raise ProgramError(problems)
    return Program(scenes=[reader.scenes[n] for n in sorted(reader.scenes)],
                   warnings=warnings, source=source)
