#!/usr/bin/env python3
"""Step 4: the agent writes a scene program, against today's paragraph plan.

Each tick plans once (the normal multi-stage planner, then today's paragraph
plan: Python samples the kinds, the model orders them). The writer is then
called twice from the identical writer context:

  A  today    the normal writer: one call for the whole scene, written to the
              model-ordered paragraph plan. This version is committed, so the
              story carries on from it and both arms see the same story so far.
  B  program  the agent writes this scene's story program (author.py), held to
              the SAME kind counts Python sampled for arm A and the same word
              target, then the runner writes it one call per step with the
              general paragraph checks. Saved beside the project, never
              committed.

Both arms get the same intention and key change, the same story so far and
the same writing rules. Outputs go to <project>/ab/scene_NNN_{today,program}.md
with a JSON record each (program source, authoring attempts, per-step report),
and every LLM call's cost is logged to <project>/usage.jsonl, tagged with its
arm. The run stops before any call once the spend cap is reached.

    venv/bin/python experiments/story_program/ab_program.py \\
        --name sp4-opus55-alcyone --foundation alcyone \\
        --model anthropic/claude-opus-5.5 --ticks 3 --max-usd 1.60

``--fake`` runs the whole thing on a canned model, for checking the plumbing
for free (no network).
"""

import argparse
import copy
import json
import os
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
DSL = REPO / "experiments" / "dsl_validation"
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(DSL))
import ab_sectioned as ab  # noqa: E402  (cost log, spend cap, arm tags)
import run_cell  # noqa: E402

AUTHOR_MAX_TOKENS = 6000


def program_arm(writer, writer_context, project, source=None, story_memory=False):
    """Arm B for one scene. Returns (text, record); text is "" on failure.

    ``source`` is a program already written (a replay): it is checked exactly
    as the agent's reply would be, and no authoring call is made. With
    ``story_memory`` every step is also shown what today's writer is given
    for the scene (step 5: the program's own context against that plus the
    shared story memory)."""
    from novel_agent.agent.paragraph_checks import make_check, stray_finder
    from novel_agent.agent.prompts import story_context_section
    from novel_agent.memory.manager import MemoryManager
    from novel_agent.story_program import author_scene_program, run_scene
    from novel_agent.story_program.records import (MemoryRecords, brief_for_scene,
                                                   descriptions_from_memory,
                                                   known_scenes, name_check_for,
                                                   roster_from_memory)
    memory = MemoryManager(project)
    state = json.loads((project / "state.json").read_text())
    number = int(state.get("current_tick", 0))
    skeleton = list(writer_context.get("scene_skeleton") or [])
    targets = dict(Counter(skeleton))
    word_target = int(writer_context.get("word_target") or 0)
    intention = writer_context.get("scene_intention") or ""
    key_change = writer_context.get("key_change") or ""
    brief_text = f"Intention: {intention}\nKey change: {key_change or '(none given)'}"
    record = {"number": number, "targets": targets, "word_target": word_target,
              "intention": intention, "key_change": key_change}
    if not targets or not word_target:
        record["error"] = "no sampled paragraph plan in the writer context"
        return "", record

    def generate(prompt):
        if source is not None:
            return f"```python\n{source}\n```"
        return writer._generate_segment(prompt, AUTHOR_MAX_TOKENS)[0] or ""

    roster = roster_from_memory(memory)
    program, report = author_scene_program(
        generate, story_context_section(writer_context, task="write"), number,
        brief_text, roster, descriptions_from_memory(memory), targets, word_target,
        known_scenes(memory), name_check=name_check_for(memory, state))
    record["authoring"] = report
    if program is None:
        record["error"] = "program refused with no resend left"
        return "", record
    plan = program.scenes[0]
    brief = brief_for_scene(memory, writer.config, state, plan.steps[0].who,
                            plan.planned_words(), intention, key_change)
    if story_memory:
        from novel_agent.story_program.records import story_memory_from_writer_context
        brief.memory = story_memory_from_writer_context(writer_context)
        record["story_memory_chars"] = len(brief.memory)
    finishes = []

    def write(prompt, max_tokens):
        text, finish = writer._generate_segment(prompt, max_tokens)
        finishes.append(finish)
        return text or ""

    text, run_report = run_scene(plan, MemoryRecords(memory, writer.config), brief, write,
                                 check=make_check(stray_finder(memory, state)))
    run_report["finishes"] = finishes
    record["program"] = program.to_dict()
    record["run"] = run_report
    return text, record


def install_ab(project):
    from novel_agent.agent.writer import SceneWriter
    original = SceneWriter.write_scene
    out = project / "ab"
    out.mkdir(exist_ok=True)

    def ab_write(self, writer_context):
        n = len(list(out.glob("scene_*_today.md")))
        (out / f"scene_{n:03d}_context.json").write_text(
            json.dumps(writer_context, indent=1, default=str))
        ab.ARM["name"] = "today"
        a = original(self, copy.deepcopy(writer_context))
        (out / f"scene_{n:03d}_today.md").write_text(a.get("text", ""))
        (out / f"scene_{n:03d}_today.json").write_text(json.dumps(
            {k: v for k, v in a.items() if k != "text"}, indent=2, default=str))
        ab.ARM["name"] = "program"
        try:
            text, record = program_arm(self, copy.deepcopy(writer_context), project)
        except Exception as e:  # noqa: BLE001  (arm B must never cost the tick)
            text, record = "", {"error": f"{type(e).__name__}: {e}"}
        finally:
            ab.ARM["name"] = "plan"
        (out / f"scene_{n:03d}_program.md").write_text(text)
        (out / f"scene_{n:03d}_program.json").write_text(
            json.dumps(record, indent=2, default=str))
        b_words = len(text.split())
        print(f"[sp4] scene {n}: today {a.get('word_count')} words, program {b_words} words"
              + (f" (FAILED: {record.get('error')})" if record.get("error") else "")
              + f", spent so far ${ab.SPENT['usd']:.3f}")
        return a

    SceneWriter.write_scene = ab_write


def replay_program(project, n, max_usd, records=None, fake=False, story_memory=False):
    """Write scene ``n`` from the program saved for it, with no planning, no
    authoring call and no tick: for a scene whose program was refused by a
    checker fault since fixed (2026-12-13, scene 1 of sp4b). The saved program
    goes through today's checker, then the same runner, checks and caching.

    ``records`` is a folder holding the novel's records as they stood when the
    scene was first written (the plan's tools run, the scene not yet saved).
    The novel itself has moved on, and writing from its present records would
    show the writer what later scenes established. Nothing in the novel or in
    ``records`` is changed; the scene is saved beside the others as
    ``ab/scene_NNN_program_replay.md``."""
    from novel_agent.agent.writer import SceneWriter
    from novel_agent.cli.project import get_project_config
    from novel_agent.tools.llm_setup import initialize_llm_with_persona
    out = project / "ab"
    ctx = json.loads((out / f"scene_{n:03d}_context.json").read_text())
    saved = json.loads((out / f"scene_{n:03d}_program.json").read_text())
    source = saved["authoring"]["sources"][-1]
    config = get_project_config(project)
    if fake:
        install_fake()
    else:
        ab.install_requests(project / "usage.jsonl", max_usd)
    llm = initialize_llm_with_persona(backend=config.get("llm.backend"),
                                      model=config.get("llm.model"),
                                      timeout=config.get("llm.timeout", 300))
    ab.ARM["name"] = "program"
    text, record = program_arm(SceneWriter(llm, config), ctx,
                               Path(records) if records else project, source=source,
                               story_memory=story_memory)
    record["replay"] = {"of": f"scene_{n:03d}_program.json, last program",
                        "records": str(records or project), "fake": bool(fake),
                        "story_memory": bool(story_memory)}
    tag = "memory" if story_memory else "replay"
    if fake:
        tag += "_fake"
    (out / f"scene_{n:03d}_program_{tag}.md").write_text(text)
    (out / f"scene_{n:03d}_program_{tag}.json").write_text(
        json.dumps(record, indent=2, default=str))
    print(f"[sp4] replayed scene {n}: program {len(text.split())} words"
          + (f" (FAILED: {record.get('error')})" if record.get("error") else "")
          + f", spent ${ab.SPENT['usd']:.3f}")


def install_fake():
    """A canned model for a free plumbing check: plans, programs, paragraphs."""
    from llm_backends import multi_provider_llm as mp

    def gen(self, prompt, max_tokens=None, **kw):
        if "How to Write a Scene Program" in prompt:
            import re
            ids = re.findall(r"^- (C\d{3}): ", prompt, re.M)
            loc = (re.findall(r"^- (L\d{3}): ", prompt, re.M) or ["L000"])[0]
            num = re.search(r"Scene number: (\d+)", prompt).group(1)
            lines = re.findall(r"^- (action|thoughts|background|setting|appearance|transition|dialog): (\d+)", prompt, re.M)
            a, b = (ids + ids)[:2]
            steps = []
            for kind, k in lines:
                for _ in range(int(k)):
                    steps.append(f'dialog({a}, {b}, "press the point")' if kind == "dialog"
                                 else f'paragraph("{kind}", {a}, "something happens")')
            steps[-1] = steps[-1][:-1] + ", sees=ENDING)"
            return ("```python\ncast = [" + ", ".join(dict.fromkeys([a, b])) + "]\nplan = [\n    "
                    + ",\n    ".join(steps) + f",\n]\nscenes[{num}] = scene(plan, {loc}, context({num}), cast)\n```")
        return "The fake model wrote a quiet paragraph about the sea and the rail."

    for name in ("generate",):
        setattr(mp.MultiProviderInterface, name, gen)
    if hasattr(mp.MultiProviderInterface, "generate_with_meta"):
        mp.MultiProviderInterface.generate_with_meta = lambda self, p, max_tokens=None, **k: (gen(self, p), "stop")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--foundation", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--ticks", type=int, required=True)
    ap.add_argument("--max-usd", type=float, required=True,
                    help="spend cap for this invocation; no call starts past it")
    ap.add_argument("--fake", action="store_true", help="canned model, no network")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    ap.add_argument("--retries", type=int, default=1,
                    help="times a failed tick is tried again (the first run had 0, "
                         "and one held name ended it)")
    ap.add_argument("--replay-program", type=int, default=None, metavar="N",
                    help="write scene N from its saved program; no planning, "
                         "no authoring call, no tick")
    ap.add_argument("--records", default=None,
                    help="with --replay-program: a folder with the novel's "
                         "records as they stood before scene N was saved")
    ap.add_argument("--story-memory", action="store_true",
                    help="with --replay-program: also show every step the story "
                         "memory today's writer is given (saved as "
                         "scene_NNN_program_memory.md)")
    args = ap.parse_args()

    if args.replay_program is not None:
        project = run_cell.find_project(args.name)
        try:
            replay_program(project, args.replay_program, args.max_usd,
                           args.records, args.fake, args.story_memory)
        except ab.StopRun as e:
            print(f"[sp4] STOPPED: {e}. Spent ${ab.SPENT['usd']:.3f}.")
            sys.exit(3)
        return

    sets = ["generation.enable_scene_skeleton=true",
            "generation.character_personas=true",
            "generation.paragraph_plan_by_model=true"] + args.set
    argv = sys.argv
    sys.argv = [argv[0], "--name", args.name, "--foundation", args.foundation,
                "--model", args.model, "--ticks", "0"]
    for s in sets:
        sys.argv += ["--set", s]
    run_cell.main()               # creates the project (or finds it); runs nothing
    sys.argv = argv
    project = run_cell.find_project(args.name)
    state = json.loads((project / "state.json").read_text())
    remaining = args.ticks - state.get("current_tick", 0)
    print(f"[sp4] {project.name}: tick {state.get('current_tick')} -> {args.ticks}, "
          f"cap ${args.max_usd:.2f}")
    if remaining <= 0:
        return

    if args.fake:
        install_fake()
    else:
        ab.install_requests(project / "usage.jsonl", args.max_usd)
    install_ab(project)
    os.chdir(project)
    from novel_agent.cli.main import run
    try:
        run(n=remaining, project=str(project), checkpoint_interval=0, retries=args.retries)
    except ab.StopRun as e:
        print(f"[sp4] STOPPED: {e}. Spent ${ab.SPENT['usd']:.3f} this invocation.")
        sys.exit(3)
    print(f"[sp4] done. Spent ${ab.SPENT['usd']:.3f} this invocation.")


if __name__ == "__main__":
    main()
