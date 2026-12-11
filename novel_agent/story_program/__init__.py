"""Story programs: a scene written as a small program of writing steps.

Design: the "Story program: a DSL for StoryDaemon" doc (2026-12-05). A story
is written as a short program. Each function is one writing step, its
arguments are exactly what that step may see, and running the program writes
the text. This first slice is the reader, the checker and the runner, with no
wiring into the tick: nothing in StoryDaemon calls it yet.

- ``program.compile_program`` reads the program as text (never runs it as
  Python), refuses anything that is not story code, checks it against the
  story's records, and returns a plain list of steps.
- ``run.run_scene`` writes one scene from those steps, one model call per
  step, attaching the minimum every call must see.
- ``author.author_scene_program`` has the agent write a scene's program to
  Python's paragraph-mix targets and word budget, checks it, and sends it
  back once with the problems listed.
"""

from .program import (Entity, Program, ProgramError, Ref, ScenePlan, Step,
                      compile_program)
from .author import author_scene_program
from .checks import Verdict, make_check
from .run import SceneBrief, StoryRecords, run_scene, step_prompt

__all__ = [
    "Verdict", "make_check",
    "Entity", "Program", "ProgramError", "Ref", "ScenePlan", "Step",
    "compile_program", "author_scene_program", "SceneBrief", "StoryRecords", "run_scene", "step_prompt",
]
