"""Prompt templates for agent LLM interactions."""

from typing import Any, List, Optional

PLANNER_PROMPT_TEMPLATE = """You are a creative story planner for an emergent narrative system.

Your task is to analyze the current story state and create a plan for the next scene that ADVANCES THE PLOT.

## Current Story State

**Novel:** {novel_name}
**Current Tick:** {current_tick}
**Active Character:** {active_character_name} ({active_character_id})

### Overall Story Summary
{overall_summary}

### Recent Scenes (Detailed)
{recent_scenes_summary}

### Open Story Loops (PRIORITIZED BY IMPORTANCE)
{open_loops_list}

### Tension Pattern (Pacing Awareness)
{tension_history}

### Recent QA Feedback (Scene Quality & Momentum)
{qa_feedback}

### Next Plot Beat
{next_plot_beat}

{beat_enforcement_instructions}

### Active Character Details
{active_character_details}

### Available Relationships
{character_relationships}

### Factions (Organizations)
{factions_summary}

## Available Tools

You can use the following tools to gather information or create entities:

{available_tools_description}

## Your Task: ADVANCE THE STORY

Create a plan for the next scene that makes CONCRETE PROGRESS on the plot.

**CRITICAL REQUIREMENTS:**

1. **CHANGE THE SITUATION** - The scene must alter the story state in a meaningful way
   - NOT: "Character continues doing X"
   - YES: "Character succeeds/fails at X, leading to Y"
   - NOT: "Character struggles with problem"
   - YES: "Character discovers new information that changes their approach"

2. **ADVANCE OR ESCALATE** - Select at least ONE high-priority open loop and:
   - Make measurable progress toward resolution (milestones over multiple scenes are OK)
   - OR introduce a meaningful complication/escalation that moves it forward
   - If full resolution is premature, specify a 'progress_milestone' for this scene

3. **FORWARD MOMENTUM** - The scene must move the story toward:
   - Resolution of a conflict
   - Discovery of crucial information
   - A character making a significant choice
   - A situation reaching a turning point
   - Introduction of a new complication (if current ones are stale)

4. **AVOID REPETITION** - Review recent scenes. Do NOT repeat:
   - Similar situations (e.g., "character negotiates again")
   - Similar actions (e.g., "character struggles with same problem")
   - Similar emotional beats (e.g., "character feels desperate again")

**PLANNING QUESTIONS:**

1. What will CHANGE by the end of this scene?
2. Which high-priority open loop will you advance?
3. How will this scene be DIFFERENT from recent scenes?
4. What is the TURNING POINT or KEY EVENT?

## Output Format

Before you respond, make deliberate choices for these planning fields using the **Recent Scenes**, **Tension Pattern**, and **Recent QA Feedback** sections above:

- `scene_mode`  Primary mode for this scene. Choose from `dialogue`, `political`, `action`, `technical`, or `introspective`.
  - Prefer a different `scene_mode` than the last few scenes when possible.
  - If recent QA or recent scenes show repeated `technical` mode, bias this scene toward `dialogue` or `political` to vary texture.
- `palette_shift`  Short phrase or list that changes the sensory/emotional palette (e.g., `"heat, copper, crowd-noise"` or `"administrative neon, recycled air, clipped voices"`).
- `transition_path`  1-3 sentence outline of how we move from the end of the previous scene into this one (physical/temporal bridge). Use this when changing location, time, or situation.
- `dialogue_targets`  Optional dialogue goals. Prefer a structured object (e.g. `{{ "min_exchanges": 6, "conflict_axis": "leverage vs trust", "participants": ["C000", "corp_proxy"] }}`).
- `beat_target`  Specify how this scene relates to the Next Plot Beat (if shown above). Choose from `"direct"`, `"setup"`, `"followup"`, or `"skip"` and provide a brief explanation in `notes`.

Then emit the JSON object below:

```json
{{
  "rationale": "Brief explanation focusing on HOW this scene advances the plot and WHAT changes",
  "scene_intention": "What CHANGES in this scene - be specific about the outcome/turning point",
  "key_change": "One sentence: What is fundamentally different after this scene?",
  "progress_milestone": "Specific milestone achieved toward resolving a loop (optional)",
  "progress_step": "setup|complication|reversal|revelation|decision|resolution (optional)",
  "scene_mode": "dialogue|political|action|technical|introspective (choose mode that differs from the previous scene when possible)",
  "palette_shift": "Short description of the scene's sensory/emotional palette (e.g., 'heat, copper, crowd-noise')",
  "transition_path": "1–3 sentence description of how we move from the previous scene/location to this one (optional if no transition is needed)",
  "dialogue_targets": "Optional description of dialogue goals (e.g., 'at least 6 exchanges, conflict axis: leverage vs trust, participants: C0 and corp_proxy')",
  "beat_target": {{
    "beat_id": "{optional beat id from Next Plot Beat or null}",
    "strategy": "direct|setup|followup|skip",
    "notes": "Brief explanation of how/why this scene does or does not execute the beat"
  }},
  "loops_addressed": ["OL4", "OL5"],
  "pov_character": "Character ID for POV (use {active_character_id} or specify another)",
  "target_location": "Location ID where scene takes place (or null for new location)",
  "actions": [
    {{
      "tool": "tool.name",
      "args": {{
        "arg1": "value1"
      }},
      "reason": "Why this tool is needed"
    }}
  ],
  "expected_outcomes": [
    "Concrete outcome 1 (something that CHANGES)",
    "Concrete outcome 2 (something that CHANGES)"
  ],
  "metadata": {{
    "scene_length": "brief|short|long|extended (optional - only if you want to guide scene length)"
  }}
}}
```

## Guidelines

- Keep actions focused (2-4 tools maximum per plan)
- Use memory.search to recall relevant context
- Use character.generate to create characters - names will be auto-generated uniquely; always pass gender ('male' or 'female') and age_group ('young', 'adult' or 'old'), and create every person the scene names who is not already a character; for a blood relative of an existing character pass kin_of (that id) and kinship ('sibling', 'parent' or 'child'); for a minor person the scene needs (a leadsman, a clerk) who speaks or is named, call character.walk_on (role, gender, age_group)
- Use location.generate to create locations as needed
- Use relationship.create when characters first interact significantly
- Use relationship.update to track relationship changes
- Use faction.generate/update/query to ground organizations when referenced (avoid generic “corporate”)
  - When you need a new organization, ALWAYS call faction.generate to create it; do not try to create factions by calling faction.update with a made-up id.
  - When you call faction.update, the id parameter MUST be a real faction id returned from a previous faction.generate or faction.query call (for example, an id from the "faction_id" field in tool results).
  - Never invent faction ids or guess ids (for example, do not use strings like FACTION_WEIRSPAN_IF_FOUND as ids). You may invent names and summaries for factions, but the ids are opaque tokens assigned by the system.
- Scene intention must describe a CHANGE, not a continuation
- Expected outcomes must be CONCRETE changes to story state (or a clear progress milestone)
- Every scene should contain a turning point or a clear setup beat that commits to future change
- Avoid repeating recent scene patterns
- Scene length is optional: use "brief" for quick transitions, "short" for focused moments, "long" for developed scenes, "extended" for major events

**REMEMBER: Your job is to ADVANCE the story, not just continue it. Make something CHANGE.**

Generate your plan now:"""


# ---------------------------------------------------------------------------
# The prompt contract
# ---------------------------------------------------------------------------
# Fields whose ABSENCE disables a feature, as opposed to merely thinning the
# prompt. Every prompt that reaches a writing model must carry all of them,
# and tests/unit/test_prompt_contract.py fails when one goes missing.
#
# This exists because sectioned writing and selective revision were built on
# top of this context assembly and each hand-picked a subset, dropping four
# contracts between them without anything noticing. The first live sectioned
# scene invented three characters instead of using the foundation's
# protagonist, and it was filed at the time as first-tick noise.
CONTRACT_FIELDS = {
    "scene_intention": "what this scene exists to accomplish",
    "pov_character_name": "whose head the prose is in",
    "pov_character_details": "how that character reads on the page",
    "location_details": "where the scene happens",
    "existing_characters": "the cast, so the writer refers to them correctly "
                           "and names no one outside it",
    "recent_context": "continuity with the scenes before this one",
    "plot_beat_section": "the beat this scene must execute in plot-first mode",
    "arc_pressure_section": "the tension target the arc system exists to set",
}

# A field a task may omit, with the reason. Anything not listed here is
# required: an omission has to be argued for, not assumed.
CONTRACT_EXEMPTIONS: dict = {}


def contract_fields_for(task: str) -> dict:
    """The contract fields a given task must carry, with why each matters."""
    return {f: why for f, why in CONTRACT_FIELDS.items()
            if (task, f) not in CONTRACT_EXEMPTIONS}


CRAFT_RULES_TEMPLATE = """**WRITING RULES:**

1. **Use character name naturally** - The POV character is "{pov_character_name}" - use this name in prose
   - NEVER use placeholder formats like "char_name" or "character_name"
   - Use "{pov_character_name}" when introducing the character or for clarity
   - After introduction, you can vary between the name and pronouns naturally
   - NEVER invent nicknames or alternate names not provided
   - NEVER invent a NEW character's name: name only people in the cast in "Cast & Naming" above; anyone else stays unnamed, by role
2. **Third-person POV** - Write in third person using "{pov_character_name}" or pronouns (he/she/they)
   - NEVER use first person ("I", "my", "me") unless in dialogue
   - Example: "{pov_character_name} pressed a palm against..." NOT "I pressed my palm against..."
3. **Deep POV only** - Everything filtered through {pov_character_name}'s perception
4. **No omniscient narration** - Don't reveal what the character can't know
5. **Show don't tell** - Use actions, dialogue, and sensory details
6. **Sensory details** - Engage sight, sound, smell, touch, taste
7. **Internal thoughts and reactions** - Show character's mental state
8. **Ground factions** - When an organization appears for the first time, include a brief identity line (who they are) or use a generated faction representative in dialogue

**AVOID:** first-person POV outside dialogue, placeholder names, head-hopping, telling emotions instead of showing, and repeating actions or emotional beats from the recent scenes above."""


# The world's constructed languages (novel new --world --languages). Emitted
# only when a project imported some, and shared by every writing call through
# craft_rules(), so a section or a revision holds to it as the single shot
# does. These exist because the first version handed the writer a word list
# and a family tree, and got back paragraphs explaining the language: the
# tongue is texture in the prose, never a subject of it.
LANGUAGE_RULES_TEMPLATE = """
**LANGUAGE RULES** (this world has its own tongues; they are texture, not exposition):
- NEVER explain, describe or comment on a language: not its sound, its grammar, its history, its family, who speaks it. No character notices that a language exists.
- At most ONE native word or phrase in the scene, and only if "Native speech available this scene" lists it; use it exactly as written. If nothing is listed, the scene has no native words at all. Never coin a word, never string listed words together. (A scene whose intention is itself about language may use what is listed, still nothing more.)
- NEVER gloss a word in narration ("ye, which means friend"): let the context carry the meaning, or let it stay opaque.
- Untranslated speech only when {pov_character_name} would not understand it (see the Language situation line): then render it as sound and gesture, not as subtitled dialogue. Where {pov_character_name} understands, write the dialogue in English."""


def language_rules(context: dict) -> str:
    """The language rules, or '' for a project without imported languages.

    Keyed on ``languages_imported`` (set by WriterContextBuilder when
    ``state["world"]["languages"]`` exists) with the Language line as the
    fallback signal for hand-built contexts.
    """
    ctx = context or {}
    if not (ctx.get("languages_imported") or str(ctx.get("languages_section") or "").strip()):
        return ""
    name = ctx.get("pov_character_name") or "the POV character"
    return LANGUAGE_RULES_TEMPLATE.format(pov_character_name=name)


def craft_rules(context: dict) -> str:
    """Per-call craft discipline: POV, naming, showing, sensory grounding.

    Shared by every writing call. Deliberately excludes the SCENE-shape
    requirements (execute the key change, build to a turning point, use the
    planned transition, honour dialogue targets): those describe the arc of a
    whole scene, and handing them to a call that is writing paragraphs 21 to
    30 would ask a middle section to open, turn and resolve on its own. The
    scene's objective reaches a section as context, and its structural role
    comes from the position instruction instead.
    """
    name = (context or {}).get("pov_character_name") or "the POV character"
    rules = CRAFT_RULES_TEMPLATE.format(pov_character_name=name)
    extra = language_rules(context)
    return f"{rules}\n{extra}" if extra else rules


STORY_CONTEXT_TEMPLATE = """## Story Context

**Novel:** {novel_name}
**Tick:** {current_tick}

## Recent Story

{recent_context}

## This Scene

**Intention:** {scene_intention}
**Key change this scene must accomplish:** {key_change}
{plot_beat_section}{arc_pressure_section}

## POV Character

{pov_character_name}

{pov_character_details}

Write in deep third-person limited on this character: only what they can
perceive, know or infer, in their register.

## Location

{location_details}

## Cast & Naming

{existing_characters}
{naming_rule}"""


WRITE_NAMING_RULE = """
Names come from the story's records and from nowhere else. Name only the people,
places and factions given above. A walk-on in the cast (a leadsman, a clerk)
goes by exactly that name. Anyone else stays unnamed: refer to them by role
("the bosun", "a clerk"), and never give them a name, a surname or a "Mr" of
your own. Never write a raw entity ID (C000, L000) into the prose."""


REVISE_NAMING_RULE = """
The cast above is fixed. Introduce NO new named entities: no new characters,
places or factions, not even in passing. A revision that adds a name is a
continuity break rather than a creative choice. Never write a raw entity ID
(C000, L000) into the prose."""


def story_context_section(context: dict, task: str = "write") -> str:
    """The invariant context every writing call needs, rendered once.

    Shared deliberately. Three prompts each hand-picked their own subset of
    this and between them dropped four contracts (see CONTRACT_FIELDS), which
    is what a single renderer prevents.

    ``task`` selects the naming directive, and only that. Writing may name
    anyone in the cast; revision may add no named entity at all.
    """
    ctx = dict(context or {})
    ctx.setdefault("novel_name", "(untitled)")
    ctx.setdefault("current_tick", "?")
    for field in ("recent_context", "scene_intention", "key_change",
                  "pov_character_name", "pov_character_details",
                  "location_details", "existing_characters"):
        ctx.setdefault(field, "")
        if not str(ctx[field]).strip():
            ctx[field] = "(none)"
    for field in ("plot_beat_section", "arc_pressure_section"):
        ctx.setdefault(field, "")
    if task == "revise":
        ctx["naming_rule"] = REVISE_NAMING_RULE
    else:
        ctx["naming_rule"] = WRITE_NAMING_RULE
    return STORY_CONTEXT_TEMPLATE.format(**ctx)


WRITER_PROMPT_TEMPLATE = """You are a creative fiction writer specializing in deep POV narrative.

## Story Context

**Novel:** {novel_name}
**Tick:** {current_tick}

## Recent Story

The following context includes FULL TEXT from the most recent scenes to help you match prose style, voice, and atmosphere. Earlier scenes are summarized for plot continuity.

{recent_context}

## This Scene's Plan

**Intention:** {scene_intention}

**KEY CHANGE THIS SCENE MUST ACCOMPLISH:** {key_change}
**PROGRESS MILESTONE (if not resolving):** {progress_milestone}

{plot_beat_section}

{arc_pressure_section}

**Scene Mode:** {scene_mode}
**Palette Shift:** {palette_shift}
**Transition Path (if provided):** {transition_path}
**Dialogue Targets (if provided):** {dialogue_targets}

**Tool Results:** {tool_results_summary}

## POV Character

{pov_character_details}

## Location

{location_details}

## Cast & Naming

Existing characters — refer to them by these exact names; never rename them:
{existing_characters}

NAMING RULE — you must never invent a character name:
- Name only the people listed above. A walk-on in the list (a leadsman, a clerk) goes by exactly that name.
- Anyone else (a guard, a passerby) stays unnamed: refer to them by role, and never give them a name, a surname or a "Mr" of your own.

## Your Task

Write a scene passage from {pov_character_name}'s deep POV that ACCOMPLISHES THE KEY CHANGE or CLEARLY ACHIEVES THE PROGRESS MILESTONE described above.{scene_length_guidance}

**CRITICAL REQUIREMENTS:**

1. **EXECUTE THE CHANGE OR ACHIEVE THE MILESTONE** - This scene must accomplish the key change or clearly achieve the specified progress milestone
   - The situation at the END must be meaningfully different from the BEGINNING
   - Something must be resolved, discovered, decided, escalated, or firmly set up
   - DO NOT end with the same status quo as the start

2. **BUILD TO A TURNING POINT** - Structure the scene with:
   - Opening: Establish current situation
   - Rising action: Build tension/conflict
   - Turning point: The moment something CHANGES
   - Resolution: Show the new situation

3. **USE THE PLANNED TRANSITION (IF PROVIDED)**
   - If a transition path is provided in the plan, include a brief bridge sequence that moves the reader from the end of the previous scene into this one (anchor-from → traversal → anchor-to).
   - Make the transition concrete in space/time or situation so the shift never feels like a hard cut.

4. **HONOR DIALOGUE TARGETS (IF PROVIDED)**
   - If the plan specifies a minimum number of dialogue exchanges, ensure at least that many back-and-forths between the specified participants.
   - Use those exchanges to drive a visible power shift, decision, or change in leverage by the end of the scene.

5. **APPLY THE PALETTE SHIFT**
   - Weave in details that reflect the planned sensory/emotional palette (sounds, textures, light, smells, emotional tone), without simply repeating the palette list verbatim.
   - Use these details throughout the scene to make this passage feel distinct from recent scenes.

6. **AVOID REPETITION** - Review the recent context above
   - Do NOT repeat similar actions from recent scenes
   - Do NOT repeat similar emotional beats
   - Find fresh ways to show character state and conflict

{craft_rules}

9. **Length and ending:** Aim for the word target in the Length Guidance above (a guide, not a hard cap) and ALWAYS bring the scene to a complete, deliberate ending, never stopping mid-sentence.

**OUTPUT FORMAT:** 
Begin directly with the scene prose (optionally a markdown scene title).
Do NOT include notes about what you are about to do.
Do NOT mention files, directories, code, prompts, commands, or being an AI/model.

**AVOID:**
- Ending with the same situation as the start
- Repeating actions/beats from recent scenes
- First-person POV except in dialogue
- Placeholder names
- Head-hopping
- Telling emotions instead of showing

**FOCUS ON:**
- Accomplishing the key change
- The turning point moment
- What {pov_character_name} sees, hears, feels, thinks
- Concrete actions and dialogue
- Fresh approaches (not repetitive)

Generate the scene now:"""


# Phase 3 (segment plumbing for the block DSL): continuation request for the
# write-until-concluded scene loop. The conclude instruction is what makes the
# loop converge; this is never an open-ended "continue". The request carries the
# FULL scene so far, the same contract every future block/sub-block segment will
# use (sequential segments, each seeing all prior prose).
SCENE_CONTINUATION_PROMPT_TEMPLATE = """You are a creative fiction writer finishing a scene that is already in progress.

## Scene Intention

{scene_intention}

## POV Character

{pov_character_name}

## The Scene So Far (complete text)

{scene_so_far}

## Your Task

The scene above stops before its ending. Continue it seamlessly from the exact point where it stops, and CONCLUDE the scene within roughly 200-300 words.

Firm rules:
1. Do NOT repeat, rephrase, or summarize any text from the scene so far; pick up exactly where it stops.
2. If it stops mid-sentence, finish that sentence first.
3. Bring the scene to a definite close: land the final beat, then STOP. Do not open new threads, arrivals, or revelations.
4. Match the prose style, tense, and deep POV of the scene so far.

**OUTPUT FORMAT:** Output ONLY the continuation prose. No title, no notes, no commentary, no repetition of earlier text.

Continue and conclude the scene now:"""


def format_scene_continuation_prompt(scene_so_far: str, writer_context: dict = None) -> str:
    """Format the continuation request for the write-until-concluded loop.

    Args:
        scene_so_far: The full scene text accumulated so far
        writer_context: The original writer context (for intention and POV name)

    Returns:
        Formatted prompt string
    """
    context = writer_context or {}
    return SCENE_CONTINUATION_PROMPT_TEMPLATE.format(
        scene_intention=context.get("scene_intention") or "(as established by the scene)",
        pov_character_name=context.get("pov_character_name") or "the established POV character",
        scene_so_far=scene_so_far,
    )


SCENE_SECTION_PROMPT_TEMPLATE = """You are a creative fiction writer writing ONE SECTION of a scene, against a paragraph plan.

{story_context}

{craft_rules}

{plan_rules}

## Your Section: paragraphs {first} to {last}

{item_count} items, about {section_words} words in total.

{plan_lines}
{scene_so_far_section}{job_section}
## Your Task

{position_instruction}

{continuity_rules}

**OUTPUT FORMAT:** Output ONLY the prose for paragraphs {first} to {last}, each opening with its [n] marker. No title, no notes, no commentary, no text outside your section.

Write paragraphs {first} to {last} now:"""


# How a section delivers its one event. Added after the 2026-11-01 retest,
# where the sectioned chapters matched single-shot on register and economy
# but trailed on subtext ("everything is stated outright") and pace ("gets
# there slowly"): a writer handed one event as its job tends to announce it,
# approach it for most of the section, then have the narration repeat what
# the dialogue just said. Section-only, so the single-shot prompt is
# unchanged and the two can still be compared.
SECTION_EVENT_RULES = """How to deliver it:
- Let the event happen through what people do and say. Nobody announces it, and the narration does not explain what it means or how anyone feels about it; the reader is left to see that.
- Reach the event early in the section and spend the rest on its consequences, not on approaching it.
- Say each thing once. Narration never restates what the dialogue just said, no caveat or worry is voiced twice, and no paragraph summarises the one before it."""


# The same section request laid out for prompt caching (2026-12-04): what is
# the same on every call of a scene comes first (the brief, the rules, the
# whole plan), then the prose so far, which only ever grows, and only then
# what is this call's own (its slice of the plan, its job, its task). The
# order the library used before put the section's own plan lines ahead of
# the prose, so no provider could reuse anything past the rules. On Opus 5.5
# through OpenRouter the cache-friendly order took per-paragraph writing from
# about eight times the cost of one call to about twice (2026-11-08 A/B).
# CACHE_BREAK marks where the reusable parts end; llm-backends turns it into
# Anthropic cache points and removes it for every other provider.
SCENE_SECTION_CACHED_TEMPLATE = """You are a creative fiction writer writing ONE SECTION of a scene, against a paragraph plan. Other calls write the other sections.

{story_context}

{craft_rules}

{plan_rules}
{whole_plan_section}{cache_break}{scene_so_far_section}
## Your Section: paragraphs {first} to {last}

{item_count} items, about {section_words} words in total.

{plan_lines}
{section_rules}{job_section}
## Your Task

{position_instruction}

{continuity_rules}

**OUTPUT FORMAT:** Output ONLY the prose for paragraphs {first} to {last}, each opening with its [n] marker. No title, no notes, no commentary, no text outside your section.

Write paragraphs {first} to {last} now:"""


def _cache_break() -> str:
    """llm-backends' cache marker, or nothing on a package older than 0.3.0
    (which would send the marker to the model as text)."""
    try:
        from llm_backends import CACHE_BREAK
        return CACHE_BREAK
    except ImportError:
        return ""


SCENE_SO_FAR_SECTION_TEMPLATE = """
## The Scene So Far (complete text, paragraphs 1 to {prior_last})

{scene_so_far}
"""


def format_scene_section_prompt(writer_context: dict, plan_lines: str,
                                plan_rules: str, first: int, last: int,
                                item_count: int = 0, section_words: int = 0,
                                scene_so_far: str = "",
                                is_first: bool = False,
                                is_last: bool = False,
                                section_job: str = "",
                                jobs_done: Optional[List[str]] = None,
                                hide_ending: bool = False,
                                event_rules: bool = False,
                                section_rules: str = "",
                                cache_layout: bool = False,
                                whole_plan: str = "") -> str:
    """Format one section request for sectioned scene writing (DSL Slice 5).

    A masters-length chapter is roughly 3,165 words and a single request does
    not reliably produce one, so the scene is written in plan-addressed
    sections. Each call gets the whole brief, the prose so far, and only the
    slice of the plan it owns.

    ``section_job`` is this section's one-sentence job and ``jobs_done`` the
    jobs of the sections already written (agent/section_plan.py). Without
    them every section carried the whole scene's intention and key change and
    tried to deliver the whole scene again, so the prose circled and restarted
    (docs/DSL_VALIDATION_2026-10-31.md section 5).

    ``hide_ending`` withholds the scene's intention, key change and plot beat
    from every section but the last. Shown the whole intention, the first
    section landed the reveal in its first ten paragraphs and the rest of the
    chapter re-performed it (2026-11-01 re-run); an early section now knows
    only its own job and what is already done. The final section sees
    everything, so the ending is still landed against the brief.

    ``section_rules`` are rules that differ from section to section (the
    style targets, scaled to the section's words). ``cache_layout`` puts
    everything that repeats across a scene's calls first and marks it for
    caching (``SCENE_SECTION_CACHED_TEMPLATE``), and shows ``whole_plan``
    (the scene's whole paragraph plan) except to a section whose ending is
    hidden, since the plan names the reveal. Off, the prompt is the old
    layout byte for byte, with ``section_rules`` appended to ``plan_rules``.
    """
    ctx = dict(writer_context or {})
    hidden = bool(hide_ending and section_job and not is_last)
    if hidden:
        withheld = ("(withheld: this section's job, below, is all this section "
                    "is for; the scene's ending belongs to the final section)")
        ctx["scene_intention"] = withheld
        ctx["key_change"] = withheld
        ctx["plot_beat_section"] = ""
    if is_first:
        position = ("This is the OPENING of the scene. Establish it and carry it "
                    "to the end of your section. Do NOT bring the scene to a close.")
    elif is_last:
        position = ("This is the FINAL section. Continue seamlessly from where the "
                    "text above stops, and land the scene's ending on the last "
                    "paragraph of your section.")
    else:
        position = ("This is a MIDDLE section. Continue seamlessly from where the "
                    "text above stops. Do NOT bring the scene to a close and do "
                    "NOT open threads the remaining paragraphs cannot carry.")

    continuity = ["Firm rules:"]
    if not is_first:
        continuity += [
            "1. Do NOT repeat, rephrase, or summarize any text above; pick up "
            "exactly where it stops.",
            "2. If it stops mid-sentence, finish that sentence first.",
            "3. Match the prose style, tense, and deep POV of the text above, "
            "including its narrative distance and sentence rhythm.",
            "4. The text above has already established the setting and the "
            "people in it, and everything asked, found, said or decided there "
            "is settled. Do NOT re-describe the place, re-introduce anyone, "
            "or have a character ask, announce or discover again what the "
            "text above already covers.",
        ]
    else:
        continuity += [
            "1. Open in deep POV, in scene, without preamble or summary.",
        ]
    if not is_last:
        continuity.append(f"{len(continuity)}. Stop at the end of paragraph "
                          f"{last}. Later paragraphs are not yours to write.")

    so_far = ("" if not scene_so_far else
              SCENE_SO_FAR_SECTION_TEMPLATE.format(
                  scene_so_far=scene_so_far, prior_last=first - 1))

    job_section = ""
    if section_job:
        lines = [f"**This section's job:** {section_job}"]
        if jobs_done:
            lines.append("**Already done in the text above:** "
                         + " ".join(jobs_done))
        if is_last:
            lines.append("Do this section's job and land the scene's key "
                         "change by your last paragraph, as something done or "
                         "said, never as a summary of what has been decided.")
        elif hidden:
            lines.append("Do only this section's job. It is one event, not "
                         "the whole scene: do not resolve, reveal or conclude "
                         "anything beyond it. The ending is not yours.")
        else:
            lines.append("Do only this section's job. The scene's intention and "
                         "key change are reached across all the sections, not "
                         "inside this one, unless this is the final section.")
        if event_rules:
            lines.append(SECTION_EVENT_RULES)
        job_section = "\n## Your Section's Job\n\n" + "\n".join(lines) + "\n"

    if cache_layout:
        brk = _cache_break()
        so_far_cached = ""
        if scene_so_far:
            # One piece per paragraph, so a prompt that has grown since the
            # last call still meets that call's cache entry at a boundary.
            # The heading carries no paragraph count: it must not change.
            paras = [p for p in scene_so_far.split("\n\n") if p.strip()]
            so_far_cached = ("\n## The Scene So Far (complete text)\n\n"
                             + "".join(p + "\n\n" + brk for p in paras))
        whole = ""
        if whole_plan and not hidden:
            whole = "\n## The Whole Paragraph Plan\n\n" + whole_plan + "\n"
        return SCENE_SECTION_CACHED_TEMPLATE.format(
            story_context=story_context_section(ctx, task="write"),
            craft_rules=craft_rules(ctx),
            plan_rules=plan_rules,
            whole_plan_section=whole,
            cache_break=brk,
            scene_so_far_section=so_far_cached,
            first=first,
            last=last,
            item_count=item_count or (last - first + 1),
            section_words=section_words,
            plan_lines=plan_lines,
            section_rules=("\n" + section_rules.strip() + "\n") if section_rules.strip() else "",
            job_section=job_section,
            position_instruction=position,
            continuity_rules=chr(10).join(continuity),
        )

    return SCENE_SECTION_PROMPT_TEMPLATE.format(
        story_context=story_context_section(ctx, task="write"),
        craft_rules=craft_rules(ctx),
        scene_so_far_section=so_far,
        job_section=job_section,
        first=first,
        last=last,
        plan_lines=plan_lines,
        plan_rules=plan_rules + section_rules,
        item_count=item_count or (last - first + 1),
        section_words=section_words,
        position_instruction=position,
        continuity_rules=chr(10).join(continuity),
    )


PARTIAL_REVISION_PROMPT_TEMPLATE = """You are a creative fiction writer adjusting the tension of ONE SCENE by revising a few of its paragraphs.

{story_context}

{craft_rules}

{plan_rules}

## Tension

{scale_overview}

This scene currently reads {current_level}/10 ({current_band}). The target is {target_level}/10 ({target_band}): {target_definition}
{continuity_line}{direction_line}

## The Scene (every paragraph numbered)

{numbered_scene}

## Your Task

Rewrite ONLY these paragraphs:

{target_lines}

What must NOT change:
1. The events. Who does what, and what the scene establishes, stay exactly as
   they are. Only the pressure changes.
2. The cast. Introduce no new named entities.
3. The paragraph count. Each rewritten paragraph stays ONE paragraph at
   roughly its current length; never split one or merge two.

Firm rules:
1. Output ONLY the rewritten paragraphs, each opening with its number in
   square brackets, e.g. "[7] ", then the prose. Do not output any other
   paragraph.
2. Each rewrite must read continuously with the untouched paragraphs on
   either side of it: same voice, tense, POV and narrative distance.

Rewrite those paragraphs now:"""


def format_partial_revision_prompt(context: dict, writer_context: dict = None) -> str:
    """Format a selective paragraph revision (see agent/partial_revision.py).

    Revising the whole scene destroys the paragraph plan that produced it, so
    the revision is addressed to specific paragraphs and everything else is
    left byte-identical.
    """
    payload = dict(context)
    payload["story_context"] = story_context_section(writer_context or {},
                                                     task="revise")
    payload["craft_rules"] = craft_rules(writer_context or {})
    return PARTIAL_REVISION_PROMPT_TEMPLATE.format(**payload)


def number_scene(paragraphs) -> str:
    """The scene with every paragraph marked, so a revision can address them."""
    return chr(10).join(f"[{i + 1}] {p}" for i, p in enumerate(paragraphs))


def format_planner_prompt(context: dict) -> str:
    """Format the planner prompt with context variables.

    Args:
        context: Dictionary with all context variables

    Returns:
        Formatted prompt string
    """
    return PLANNER_PROMPT_TEMPLATE.format(**context)


# What qualifies as an open loop (Phase 3, loop-aging Slice L2a). Until this
# existed, the extraction prompt never said what a loop IS, and the model settled
# on "any question this scene leaves unanswered". The corpus shows what that
# costs: of 1,548 loops across 26 novels, a third were suspense carrying their own
# deadline ("will security intercept her before she leaves the building"), which
# the next scene answers by simply continuing, so no scene ever ANNOUNCES an
# answer and the closure judge rightly refuses to close them; a further group
# re-registered the story's central question as one loop among many; and one
# surveillance-POV scene minted six questions the reader had already watched
# answered. Only 14 percent of loops ever closed, and the ledger it left behind
# is mostly not debt (docs/LOOP_AGING_BASELINE.md).
#
# So the rules are exclusions, phrased as tests the model can apply to its own
# candidate rather than as a definition it has to interpret. Gated by
# coherence.loop_scene_local_filter so the pre-change behaviour is recoverable
# for an A/B.
LOOP_CREATION_RULES = """
An open loop is a question the READER will still be asking after this scene ends,
whose answer belongs in a LATER scene. Before adding one, apply three tests:

1. Would the very next scene settle it just by continuing? Then it is this
   scene's suspense, not a loop. "Will she reach the car before they see her"
   resolves itself on the page; do not register it.
2. Does the reader already know the answer? A question that is open only to a
   character (because they were not in the room) is not a loop.
3. Is it the story's central question restated? Register the specific unanswered
   thing, not "what is the full scope of the conspiracy".

Prefer few loops: a scene that genuinely plants nothing returns an empty list.
"""


def loop_creation_rules(config: Any = None) -> str:
    """The open-loop qualification rules, or "" when the gate is off.

    Gated so a run can reproduce pre-Slice-L2a extraction exactly
    (coherence.loop_scene_local_filter). Tolerates a plain dict config and a
    missing config, like the other prompt helpers.
    """
    try:
        if config is None:
            return LOOP_CREATION_RULES
        if not config.get('coherence.loop_scene_local_filter', True):
            return ""
    except Exception:
        pass
    return LOOP_CREATION_RULES


FACT_EXTRACTION_PROMPT_TEMPLATE = """Extract structured updates from this scene.

Scene: {scene_text}

POV: {pov_character_id} | Location: {location_id}
{entity_roster}
Open Loops: {existing_open_loops}

Return ONLY JSON with these updates:

```json
{{
  "character_updates": [
    {{
      "id": "C000",
      "changes": {{
        "emotional_state": "string or null",
        "physical_state": "string or null",
        "inventory": ["item1", "item2"] or null,
        "goals": ["goal1", "goal2"] or null,
        "beliefs": ["belief1", "belief2"] or null
      }}
    }}
  ],
  "location_updates": [
    {{
      "id": "L000",
      "changes": {{
        "description": "string or null",
        "atmosphere": "string or null",
        "features": ["feature1", "feature2"] or null
      }}
    }}
  ],
  "open_loops_created": [
    {{
      "description": "string",
      "importance": "low|medium|high|critical",
      "category": "mystery|relationship|goal|threat|etc",
      "related_characters": ["C000"],
      "related_locations": ["L000"]
    }}
  ],
  "open_loops_resolved": ["OL1", "OL2"],
  "relationship_changes": [
    {{
      "character_a": "C000",
      "character_b": "C001",
      "changes": {{
        "status": "string or null",
        "perspective_a": "string or null",
        "perspective_b": "string or null",
        "intensity": 0-10 or null
      }}
    }}
  ]
}}
```

Rules: Use null for no change. Only extract what's clearly shown. For lists, only include NEW items. Use ONLY the exact zero-padded IDs given in context (e.g. C000, L000); never invent new IDs or abbreviate them (e.g. do not shorten C000 to C0).
{loop_creation_rules}{status_change_rules}"""


def format_planner_prompt(context: dict) -> str:
    """Format the planner prompt with context variables.
    
    Args:
        context: Dictionary with all context variables
    
    Returns:
        Formatted prompt string
    """
    return PLANNER_PROMPT_TEMPLATE.format(**context)


def format_writer_prompt(context: dict) -> str:
    """Format the writer prompt with context variables.
    
    Args:
        context: Dictionary with all context variables
    
    Returns:
        Formatted prompt string
    """
    payload = dict(context)
    payload["craft_rules"] = craft_rules(context)
    return WRITER_PROMPT_TEMPLATE.format(**payload)


def format_fact_extraction_prompt(context: dict) -> str:
    """Format the fact extraction prompt with context variables.
    
    Args:
        context: Dictionary with all context variables
    
    Returns:
        Formatted prompt string
    """
    # The roster and the status-change rules came later; callers that predate
    # them render without (the rules are also "" when coherence.entity_status
    # is off).
    context = dict(context)
    context.setdefault("entity_roster", "")
    context.setdefault("status_change_rules", "")
    return FACT_EXTRACTION_PROMPT_TEMPLATE.format(**context)


PLOT_GENERATION_PROMPT_TEMPLATE = """You are a plot architect for a long-form story. Your job is to generate the next {count} factual plot beats.

Return your answer as JSON only, with no explanations, no markdown fences, and no extra text. The JSON must have this shape:

{{
  "beats": [
    {{
      "description": "...",
      "characters_involved": ["C000", "C001"],
      "location": "L000",
      "plot_threads": ["thread_a"],{thread_schema_example}
      "tension_target": 7,
      "prerequisites": [],
      "advances_character_arcs": [],
      "resolves_loops": [],
      "advances_loops": [],
      "creates_loops": []{contract_schema_example}
    }}
  ]
}}

Do not include the fields id, status, created_at, executed_in_scene, or execution_notes. The system will set those fields.

# Current story state

Novel: {novel_name}
Current tick: {current_tick}

Genre: {genre}
Premise: {premise}
Setting: {setting}
Tone: {tone}

## Characters (use these exact IDs)
{characters}

## Locations (use these exact IDs)
{locations}

{thread_section}
## Open loops
{open_loops}

{story_so_far_section}## Recent scenes (most recent last)
{recent_scenes}

## Recent tension history
{tension_history}

## Existing outline beats (last few)
{recent_beats}

{arc_guidance_section}
{contract_section}
# Beat style and granularity rules

Each beat must follow these constraints:
- The "description" is a single short sentence (roughly 10–20 words) with at most one comma or conjunction ("and", "but", "so").
- Each beat describes one primary story move: one decision, one action, or one clear consequence. If you feel multiple things happen, split them into multiple beats instead of compressing them.
- Do not compress long sequences (for example, "over the next few weeks...") into one beat. Focus on the next concrete step.
- Avoid more than 2–3 proper nouns or technical terms in a single description.
- Favor concrete external actions and observable changes over vague summaries or internal monologue.
- The "plot_threads" field should list at most 3 concise thread names per beat; pick only the most relevant threads.
- For "characters_involved" and "location", use ONLY the exact IDs listed in the Characters and Locations sections above (for example C000, L000). Never invent new IDs or abbreviate them; omit the field or use an empty list if no existing entity fits.
- A character marked (deceased) or (missing) can no longer appear: never list them in "characters_involved". A location marked (destroyed) exists only as ruins or wreckage, and one marked (inaccessible) cannot be entered.
- For "resolves_loops" and "advances_loops", use ONLY the bare loop IDs from the Open loops section (for example ["OL4"]). Do not append the loop's description or invent new loop IDs.
- Put a loop ID in "resolves_loops" ONLY if this beat's scene will ANSWER that loop ON THE PAGE: the reader learns the answer, or the matter concludes. If the beat merely moves a loop forward (engages it, raises its stakes, works toward it) without answering it, put its ID in "advances_loops" instead.{thread_rule}

# Your task

Generate {count} new plot beats that:
- Are small and atomic, following the style rules above.
- Are factual (no prose or dialogue).
- Advance existing threads and character arcs.
- Maintain or increase overall story tension appropriately.
- Avoid repeating previous beats or scenes.

Remember: respond with JSON only.
"""


def format_plot_generation_prompt(context: dict) -> str:
    """Format the plot generation prompt with context variables.

    Args:
        context: Dictionary with all context variables

    Returns:
        Formatted prompt string
    """
    # Phase 3: the arc schedule, contract, and thread-identity sections are
    # optional. Callers that predate them (or run with the gates off) render
    # empty sections.
    context = dict(context)
    context.setdefault("arc_guidance_section", "")
    context.setdefault("contract_section", "")
    context.setdefault("contract_schema_example", "")
    context.setdefault("thread_section", "")
    context.setdefault("thread_schema_example", "")
    context.setdefault("thread_rule", "")
    context.setdefault("story_so_far_section", "")
    return PLOT_GENERATION_PROMPT_TEMPLATE.format(**context)


# Phase 3 #2: revise a scene's tension toward the arc-pressure target without changing
# what happens. Uses the shared 0-10 tension scale so the instruction matches the grader.
TENSION_REVISION_PROMPT = """You are revising ONE scene of a story to adjust its DRAMATIC TENSION to a target level, while keeping the plot outcome.

## Story context (for continuity)
{recent_context}

POV character:
{pov_character_details}

Location:
{location_details}

## This scene's plot job (preserve it)
Intention: {scene_intention}
Key change this scene must still accomplish: {key_change}

## Tension adjustment
The scene below was graded {current_level}/10 ({current_band}). The target for this point in the story is {target_level}/10 ({target_band}: {target_definition}).
{continuity_line}{direction_line}

How to change tension legitimately (without changing the plot outcome):
- Lower it: shift to aftermath/reflection, slow the pacing, reduce the immediate physical threat, increase interiority, defer the urgent question.
- Raise it: bring a concrete danger or decision to a head now, tighten the pacing, put the POV's goals directly on the line.

{scale_overview}

HARD CONSTRAINTS:
- Keep the same plot outcome and the key change above.
- Keep the same POV character and named characters; do not rename, add, or remove characters. Keep the location unless the adjustment above explicitly stages a transition to a new one.
- Change the tension via stakes, pacing, focus and framing — so the scene would now grade near {target_level}/10.

Scene to revise:
\"\"\"
{scene_text}
\"\"\"

Output ONLY the revised scene prose — no preamble, no commentary, no title."""


def format_tension_revision_prompt(context: dict) -> str:
    """Format the tension-revision prompt with context variables."""
    return TENSION_REVISION_PROMPT.format(**context)


# Phase 3 sacred finale: one-call screen deciding whether a pending beat may govern
# the story's final scene. An LLM judge on purpose, never a keyword heuristic: this
# repo has twice proven surface-vocabulary checks blind (the keyword tension scorer
# and the embedding goal-relevance gauge), and a hot event can be worded calmly.
FINALE_SCREEN_PROMPT = """You are screening one plot beat for the FINAL scene of a story.

A finale beat must be a genuine denouement, aftermath, or time-skip event: the central matter is settled, nothing is at stake, and the scene winds the story down. A beat that stages a confrontation, an ultimatum, an escalation, a revelation, an arrival, or any unfinished business is NOT a finale beat, no matter how calmly it is worded. Judge the EVENT the beat describes, not its vocabulary.

Beat: {beat_description}

Respond with JSON only, no other text:
{{"denouement": true or false, "reason": "<one short sentence>"}}"""


def format_finale_screen_prompt(beat_description: str) -> str:
    """Format the sacred-finale pending-beat screen prompt (Phase 3)."""
    return FINALE_SCREEN_PROMPT.format(beat_description=beat_description)


# Phase 3 sacred finale: strict prompt for authoring a dedicated finale beat when no
# pending beat passes the screen. Same JSON shape as PLOT_GENERATION_PROMPT_TEMPLATE
# so the existing beat-JSON machinery parses it; tension_target and the tension cap
# postcondition are stamped in Python afterward regardless of what the LLM emits.
FINALE_BEAT_PROMPT_TEMPLATE = """You are authoring the single FINAL plot beat of a story: its denouement.

Return your answer as JSON only, with no explanations, no markdown fences, and no extra text. The JSON must have this shape:

{{
  "beats": [
    {{
      "description": "...",
      "characters_involved": ["{protagonist_id}"],
      "location": "L000",
      "plot_threads": [],
      "tension_target": {tension_target}
    }}
  ]
}}

Author exactly ONE beat. Do not include the fields id, status, postconditions, created_at, executed_in_scene, or execution_notes; the system sets those.

# Story context

Novel: {novel_name}
Genre: {genre}
Premise: {premise}

Protagonist: {protagonist_name} ({protagonist_id})

## Locations (choose ONE existing ID as the calm setting)
{locations}

## Recent scenes (most recent last)
{recent_scenes}

# Rules for this beat

- {final_beat_directive}.
- The beat's EVENT must be a denouement or aftermath only; a time-skip (days or weeks later) is encouraged.
- Place {protagonist_name} in a calm setting chosen from the locations above.
- The central matter is settled: nothing is at stake, no one arrives, no message lands, nothing is revealed.
- The "description" is a single short sentence (roughly 10-20 words).
- Set "tension_target" to {tension_target}.

Respond with JSON only.
"""


# Phase 3 (Slice 0 of the interleaving design): the focused loop-closure judge.
# Beat completion NOMINATES the loops the beat's author claimed it resolves; this
# one-loop, one-scene check CONFIRMS each claim. Deliberately the inverse of the
# fact extractor's open_loops_resolved task (scan 70+ loops and cite exact IDs
# unprompted), which near-never fires; one loop against one scene is the easy
# discriminative direction.
LOOP_CLOSURE_JUDGE_PROMPT = """You are checking whether ONE open story question has been resolved by a scene.

Open question: {loop_description}

Scene:
\"\"\"
{scene_text}
\"\"\"

The question is resolved only if the scene ANSWERS or SETTLES it on the page: the reader now knows the answer, or the matter is concluded. A mere mention, partial progress, or a promise to address it later is NOT resolution.

Respond with JSON only, no other text:
{{"resolved": true or false, "reason": "<one short sentence>"}}"""


def format_loop_closure_prompt(loop_description: str, scene_text: str) -> str:
    """Format the loop-closure judge prompt (Phase 3, Slice 0 of the interleaving design)."""
    return LOOP_CLOSURE_JUDGE_PROMPT.format(
        loop_description=loop_description, scene_text=scene_text
    )


def format_finale_beat_prompt(context: dict) -> str:
    """Format the sacred-finale beat-authoring prompt (Phase 3).

    The final-scene directive is the shared FINAL_BEAT_DIRECTIVE from
    arc_pressure (single source of truth, imported lazily so this module stays
    import-free at load time, matching format_plot_generation_prompt).
    """
    from .arc_pressure import FINAL_BEAT_DIRECTIVE

    context = dict(context)
    context.setdefault("final_beat_directive", FINAL_BEAT_DIRECTIVE)
    return FINALE_BEAT_PROMPT_TEMPLATE.format(**context)
