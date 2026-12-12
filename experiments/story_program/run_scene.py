"""Write one scene of a real novel from a hand-written story program.

Step 3 of the story-program plan: test the writing calls on their own, with
a program written by hand rather than by the agent. Nothing is saved into the
novel: the scene, the step list and a report go to --out.

    # free: check the program and print every request, no model calls
    python experiments/story_program/run_scene.py NOVEL_DIR program.py \
        --intention "..." --key-change "..." --dry-run

    # paid: one call per step
    python experiments/story_program/run_scene.py NOVEL_DIR program.py \
        --intention "..." --key-change "..." --backend api --model claude-opus-5-5

The program writes scenes[n], where n is the next scene's tick (the novel's
current_tick) unless it says otherwise.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from novel_agent.configs.config import Config  # noqa: E402
from novel_agent.memory.manager import MemoryManager  # noqa: E402
from novel_agent.story_program import ProgramError, compile_program, run_scene  # noqa: E402
from novel_agent.story_program.records import (MemoryRecords, brief_for_scene,  # noqa: E402
                                               known_scenes, name_check_for,
                                               roster_from_memory)
from novel_agent.agent.paragraph_checks import make_check, stray_finder  # noqa: E402
from novel_agent.story_program.run import _cache_break  # noqa: E402

CACHE_MARK = _cache_break()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("novel", type=Path)
    ap.add_argument("program", type=Path)
    ap.add_argument("--intention", default="")
    ap.add_argument("--key-change", default="")
    ap.add_argument("--dry-run", action="store_true",
                    help="check and print the requests; no model calls")
    ap.add_argument("--no-checks", action="store_true",
                    help="skip the per-paragraph checks (names, summing up, length)")
    ap.add_argument("--backend", default="api")
    ap.add_argument("--model", default=None)
    ap.add_argument("--out", type=Path, default=None,
                    help="where to write the scene and report "
                         "(default work/story_program/<novel>/)")
    a = ap.parse_args(argv)

    novel = a.novel.resolve()
    config = Config(str(novel / "config.yaml"))
    memory = MemoryManager(novel)
    state = json.loads((novel / "state.json").read_text())
    out = a.out or Path("work/story_program") / novel.name
    out.mkdir(parents=True, exist_ok=True)

    roster = roster_from_memory(memory)
    try:
        program = compile_program(a.program.read_text(), roster,
                                  known_scenes=known_scenes(memory),
                                  name_check=name_check_for(memory, state))
    except ProgramError as e:
        print("The program was refused:")
        for p in e.problems:
            print(f"  - {p}")
        return 1
    for w in program.warnings:
        print(f"  warning: {w}")
    (out / "program.json").write_text(json.dumps(program.to_dict(), indent=2))

    records = MemoryRecords(memory, config)
    for plan in program.scenes:
        pov = plan.steps[0].who
        brief = brief_for_scene(memory, config, state, pov, plan.planned_words(),
                                a.intention, a.key_change)
        if a.dry_run:
            def write(prompt, max_tokens, _n=[0]):
                _n[0] += 1
                (out / f"scene{plan.number}_step{_n[0]:02d}.prompt.md").write_text(
                    prompt.replace(CACHE_MARK, ""))
                return f"[paragraph {_n[0]} would be written here]"
        else:
            from novel_agent.tools.llm_setup import initialize_llm_with_persona
            llm = initialize_llm_with_persona(
                backend=a.backend,
                model=a.model or config.get("llm.model"),
                timeout=config.get("llm.timeout", 300))

            def write(prompt, max_tokens):
                return llm.generate(prompt, max_tokens=max_tokens)

        # A dry run's placeholder paragraphs would fail every check.
        check = None if (a.dry_run or a.no_checks) else make_check(stray_finder(memory, state))
        text, report = run_scene(plan, records, brief, write, check=check)
        (out / f"scene{plan.number}.md").write_text(text + "\n")
        (out / f"scene{plan.number}.report.json").write_text(json.dumps(report, indent=2))
        words = sum(s["words"] for s in report["steps"])
        for s in report["steps"]:
            if s.get("rewritten"):
                left = s["problems_left"]["hard"] + s["problems_left"]["soft"]
                print(f"  step {s['step']} written again"
                      + (f"; still: {' '.join(left)}" if left else "; now passes"))
        print(f"scene {plan.number}: {len(plan.steps)} steps, {words} words"
              f"{' (dry run)' if a.dry_run else ''} -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
