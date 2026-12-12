"""Main CLI entry point for StoryDaemon."""
import typer
from pathlib import Path
from typing import Annotated, Optional, Dict, Any, Tuple
from ..configs.config import Config
from .project import (
    create_novel_project,
    find_project_dir,
    load_project_state,
    save_project_state,
    get_project_config
)
from .foundation import (
    prompt_for_foundation,
    load_foundation_from_file,
    create_foundation_from_args,
    StoryFoundation,
)
from ..languages_import import (
    LanguageEntities,
    LanguagesMismatchError,
    UnknownLanguagesSchemaError,
    bank_file_path,
    default_languages_path,
    languages_state_record,
    load_languages,
    map_languages,
    persist_languages,
)
from ..world_import import (
    load_world,
    map_world,
    persist_world,
    world_state_record,
    UnknownWorldSchemaError,
    WorldEntities,
)
from llm_backends import DEFAULT_API_MODEL

from ..tools.llm_interface import send_prompt
from ..tools.llm_setup import initialize_llm_with_persona
from ..tools.registry import ToolRegistry
from ..tools.memory_tools import (
    MemorySearchTool,
    CharacterGenerateTool,
    WalkOnTool,
    LocationGenerateTool,
    RelationshipCreateTool,
    RelationshipUpdateTool,
    RelationshipQueryTool,
    FactionGenerateTool,
    FactionUpdateTool,
    FactionQueryTool
)
from ..tools.name_generator import NameGenerator, NameGeneratorTool
from ..tools.language_tools import language_tools_for
from ..memory.manager import MemoryManager
from ..memory.vector_store import VectorStore
from ..agent.agent import StoryAgent
from .recent_projects import RecentProjects
from .commands.plot import (
    get_plot_status,
    display_plot_status,
    display_plot_status_detailed,
    get_next_beat,
    display_next_beat,
    generate_and_append_beats_cli,
    display_generated_beats,
    revise_and_regenerate_beats_cli,
    display_revised_beats,
)


def _show_stage_stats(stats: dict):
    """Display multi-stage planner statistics."""
    typer.echo(f"\n📊 Multi-Stage Planning Stats:")
    typer.echo(f"   Stage 1 (Strategic): {stats.get('stage1_tokens', 0)} tokens, {stats.get('stage1_time', 0):.2f}s")
    typer.echo(f"   Stage 2 (Semantic): {stats.get('stage2_items', 0)} items, {stats.get('stage2_time', 0):.2f}s")
    typer.echo(f"   Stage 3 (Tactical): {stats.get('stage3_tokens', 0)} tokens, {stats.get('stage3_time', 0):.2f}s")
    total_time = stats.get('stage1_time', 0) + stats.get('stage2_time', 0) + stats.get('stage3_time', 0)
    total_tokens = stats.get('stage1_tokens', 0) + stats.get('stage3_tokens', 0)
    typer.echo(f"   Total: {total_tokens} tokens, {total_time:.2f}s")


def _show_story_stats(project_dir: Path, state: dict):
    """Display story statistics summary."""
    from ..memory.manager import MemoryManager
    
    memory = MemoryManager(project_dir)
    
    # Count entities
    scene_ids = memory.list_scenes()
    all_chars = memory.list_characters()
    all_locs = memory.list_locations()
    all_factions = memory.list_factions()
    all_loops = memory.load_open_loops()
    all_lore = memory.load_all_lore()
    
    # Calculate total word count and tension from scene files
    total_words = 0
    tensions = []
    for scene_id in scene_ids:
        scene = memory.load_scene(scene_id)
        if scene and scene.word_count:
            total_words += scene.word_count
        if scene and scene.tension_level is not None:
            tensions.append(scene.tension_level)
    
    avg_tension = sum(tensions) / len(tensions) if tensions else 0
    
    typer.echo(f"\n📖 Story Stats:")
    typer.echo(f"   Scenes: {len(scene_ids)} ({total_words:,} words)")
    typer.echo(f"   Characters: {len(all_chars)}")
    typer.echo(f"   Locations: {len(all_locs)}")
    typer.echo(f"   Factions: {len(all_factions)}")
    # Count truly open loops only; expired ones (left open at story end,
    # Phase 3, Slice 0 follow-ups) are terminal-but-distinct and shown apart.
    open_count = sum(1 for l in all_loops if getattr(l, "status", "open") == "open")
    expired_count = sum(1 for l in all_loops if getattr(l, "status", "") == "expired")
    loops_line = f"   Open Loops: {open_count}"
    if expired_count:
        loops_line += f" ({expired_count} expired at story end)"
    typer.echo(loops_line)
    typer.echo(f"   Lore Items: {len(all_lore)}")
    if tensions:
        typer.echo(f"   Avg Tension: {avg_tension:.1f}/10")


def _prompt_for_name_bank(genre: str) -> Optional[str]:
    """Ask which name bank the cast is drawn from.

    Defaults to the genre's own routing, and says which bank that is, so the
    choice is visible at creation rather than discovered later in config.yaml.
    """
    data_dir = Path(__file__).parent.parent / "data" / "names"
    banks = NameGenerator.available_banks()
    try:
        routed = NameGenerator(data_dir).resolve_person_bank(genre)
    except Exception:
        return None

    typer.echo("\n📛 Character name bank")
    typer.echo(f"   auto  - match the genre (this story: {routed})")
    typer.echo(f"   or:     {', '.join(banks)}")
    for _ in range(3):
        choice = (typer.prompt("   Name bank", default="auto") or "").strip().lower()
        if choice in ("", "auto"):
            return None
        if choice in banks:
            return choice
        typer.echo(f"   '{choice}' is not a name bank.")
    return None


def _prompt_for_llm_selection() -> tuple[str, str]:
    """Interactively select LLM backend and model for a new project.

    Returns a (backend, model) tuple which will be stored in the
    project's config.yaml. Defaults are derived from the global
    configuration and adjusted per backend so users can just press
    Enter to accept sensible values.
    """
    config = Config()

    default_backend = config.get("llm.backend", "codex")
    typer.echo("\n🧠 LLM Backend & Model")
    typer.echo("Select which LLM backend this project will use. This choice is "
               "stored in the project's config.yaml and used by `novel tick`/`run` "
               "unless you override it on the CLI.\n")

    options = [
        ("codex", "Codex CLI (default; uses local `codex` binary)"),
        ("api", "API backend (OpenAI GPT-5.x, Claude 4.5, Gemini 2.5 Pro)"),
        ("gemini-cli", "Gemini CLI (local `gemini` binary)"),
        ("claude-cli", "Claude Code CLI (local `claude` binary)"),
    ]

    # Determine which option index corresponds to the current default backend
    default_index = 1
    for idx, (value, _label) in enumerate(options, start=1):
        if value == default_backend:
            default_index = idx
            break

    typer.echo("Available backends:")
    for idx, (value, label) in enumerate(options, start=1):
        marker = " (default)" if value == default_backend else ""
        typer.echo(f"  {idx}. {label}{marker}")

    # Prompt for backend choice
    backend: Optional[str] = None
    while backend is None:
        choice = typer.prompt(
            "Choose LLM backend [1-4]",
            default=str(default_index),
        ).strip()
        try:
            idx = int(choice)
        except ValueError:
            typer.echo("Please enter a number between 1 and 4.")
            continue

        if 1 <= idx <= len(options):
            backend = options[idx - 1][0]
        else:
            typer.echo("Please enter a number between 1 and 4.")

    # Choose a sensible default model for the selected backend
    if backend == "gemini-cli":
        default_model = "gemini-2.5-pro"
    elif backend == "claude-cli":
        default_model = "claude-sonnet-4-5"
    else:
        # codex or api: fall back to configured defaults
        default_model = (
            config.get("llm.model")
            or config.get("llm.openai_model", DEFAULT_API_MODEL)
        )

    typer.echo(
        f"\nModel name for backend '{backend}' "
        f"(press Enter to use default: {default_model})"
    )
    model = typer.prompt("Model", default=default_model).strip()
    if not model:
        model = default_model

    return backend, model


app = typer.Typer(
    name="novel",
    help="StoryDaemon - Agentic novel generation system",
    add_completion=False
)

plot_app = typer.Typer(name="plot", help="Plot outline (PlotBeat Phase 3) commands")
app.add_typer(plot_app, name="plot")


PLACES_FILE_NAME = "places.txt"


def _languages_file_for(project_dir) -> Optional[Path]:
    """The project's per-people name banks (memory/languages.json), if any."""
    path = bank_file_path(project_dir)
    return path if path.exists() else None


def _load_world_entities(world_path: Path) -> WorldEntities:
    """Read and map a worldgen file, exiting with a clear message on failure."""
    import json as _json
    try:
        data = load_world(str(world_path))
    except FileNotFoundError:
        typer.echo(f"❌ World file not found: {world_path}", err=True)
        raise typer.Exit(1)
    except UnknownWorldSchemaError as e:
        typer.echo(f"❌ {e}", err=True)
        raise typer.Exit(1)
    except (_json.JSONDecodeError, UnicodeDecodeError) as e:
        typer.echo(f"❌ World file is not valid JSON: {world_path} ({e})", err=True)
        raise typer.Exit(1)
    config = Config()
    return map_world(
        data,
        max_towns=config.get('world.max_towns', 12),
        town_population_min=config.get('world.town_population_min', 3000),
        max_worlds=config.get('world.max_worlds', 24),
    )


def _load_language_entities(languages_path: Path, world_path: Path) -> LanguageEntities:
    """Read and map a worldgen languages file against its world, exiting
    with a clear message on failure."""
    import json as _json
    try:
        lang_data = load_languages(str(languages_path))
        world_data = load_world(str(world_path))
    except FileNotFoundError:
        typer.echo(f"❌ Languages file not found: {languages_path}", err=True)
        raise typer.Exit(1)
    except (UnknownLanguagesSchemaError, UnknownWorldSchemaError) as e:
        typer.echo(f"❌ {e}", err=True)
        raise typer.Exit(1)
    except (_json.JSONDecodeError, UnicodeDecodeError) as e:
        typer.echo(f"❌ Languages file is not valid JSON: {languages_path} ({e})", err=True)
        raise typer.Exit(1)
    config = Config()
    try:
        return map_languages(
            lang_data, world_data,
            words_per_language=config.get('world.language_words', 12))
    except LanguagesMismatchError as e:
        typer.echo(f"❌ {e}", err=True)
        raise typer.Exit(1)


def _resolve_languages_path(world: Optional[Path], languages: Optional[Path]) -> Tuple[Optional[Path], bool]:
    """The languages file to import, and whether it was found rather than given.

    ``--languages`` without ``--world`` is refused: the file is keyed by the
    world's realm or faction ids and means nothing without it. With a world
    and no ``--languages``, ``<world stem>-languages.json`` beside the world
    file is used when it exists, and the command says so.
    """
    if languages and not world:
        typer.echo("❌ --languages needs --world: the languages file is keyed by "
                   "the world's realm or faction ids.", err=True)
        raise typer.Exit(1)
    if languages or not world:
        return languages, False
    candidate = default_languages_path(world)
    if candidate.exists():
        return candidate, True
    return None, False


def _foundation_from_world(
    world_entities: WorldEntities,
    genre: Optional[str] = None,
    premise: Optional[str] = None,
    protagonist: Optional[str] = None,
    setting: Optional[str] = None,
    tone: Optional[str] = None,
    themes: Optional[str] = None,
    language_entities: Optional[LanguageEntities] = None,
) -> StoryFoundation:
    """A foundation whose genre and setting default to the imported world.

    Premise, archetype and tone are the author's to give; when they are not,
    they are filled with neutral text rather than refused, so
    ``--world --no-interactive`` yields a project that can tick. Nothing here
    chooses a story: the hooks are lore, not the premise. Imported languages
    add one sentence (who speaks what) to the world's own setting text only.
    """
    theme_list = [t.strip() for t in themes.split(",") if t.strip()] if themes else []
    world_setting = world_entities.setting
    if language_entities is not None and language_entities.setting_sentence():
        world_setting = f"{world_setting} {language_entities.setting_sentence()}"
    return StoryFoundation(
        genre=(genre or "").strip() or world_entities.genre,
        premise=(premise or "").strip() or (
            "A story set in this world; its central question is left to emerge "
            "from the first scenes and the world's own tensions."),
        protagonist_archetype=(protagonist or "").strip() or (
            "an ordinary inhabitant of this world, drawn into its tensions"),
        setting=(setting or "").strip() or world_setting,
        tone=(tone or "").strip() or "grounded, as the world suggests",
        themes=theme_list,
    )


def _import_world_into_project(project_dir: str, world_path: Path,
                               world_entities: WorldEntities) -> Dict[str, Any]:
    """Persist the mapped world through MemoryManager, index it, record it in state.

    The vector index is best-effort: if ChromaDB cannot open, the entities are
    still on disk and the first tick's re-index picks them up.
    """
    memory_manager = MemoryManager(Path(project_dir))
    vector_store = None
    try:
        vector_store = VectorStore(Path(project_dir))
    except Exception as e:
        typer.echo(f"⚠️  Vector index unavailable, entities saved without indexing: {e}")
    created = persist_world(memory_manager, world_entities, vector_store)
    if created.get("skipped_locations"):
        typer.echo(f"   Skipped duplicate locations: {', '.join(created['skipped_locations'])}")
    state = load_project_state(project_dir)
    state['world'] = world_state_record(str(world_path), world_entities, created)
    save_project_state(project_dir, state)
    return created


def _import_languages_into_project(project_dir: str, languages_path: Path,
                                   language_entities: LanguageEntities,
                                   auto_detected: bool = False) -> Dict[str, Any]:
    """Persist the languages: the per-people banks (names, lexicon, phrases)
    under memory/, and the notes block under state["world"]["languages"].
    No lore: a language is texture in the prose, not a fact to be told."""
    memory_manager = MemoryManager(Path(project_dir))
    created = persist_languages(memory_manager, language_entities)
    state = load_project_state(project_dir)
    state.setdefault('world', {})['languages'] = languages_state_record(
        str(languages_path), language_entities, created, auto_detected=auto_detected)
    save_project_state(project_dir, state)
    return created


def _resolve_protagonist_people(language_entities: Optional[LanguageEntities],
                                people: Optional[str]) -> Optional[str]:
    """The people id the author chose for the protagonist, checked before
    anything is created. Exact match only (id, people name or language name):
    this is the author's choice, so nothing is guessed. With imported
    languages a choice is required; without them one is refused."""
    given = (people or "").strip()
    if language_entities is None:
        if given:
            raise ValueError("--protagonist-people needs the world's languages "
                             "(--languages, or <world>-languages.json beside it).")
        return None
    peoples = [n for n in language_entities.languages if n.in_world]
    if not peoples:
        return None
    choices = ", ".join(f"{n.people} ({n.people_name}, {n.name})" for n in peoples)
    if not given:
        raise ValueError(
            "The world's languages are imported, so the protagonist is named in "
            "one people's tongue: pass --protagonist-people with one of "
            f"{choices}.")
    key = given.lower()
    for n in peoples:
        if key in {n.people.lower(), (n.people_name or "").lower(), (n.name or "").lower()}:
            return n.people
    raise ValueError(f"--protagonist-people {given!r} is none of this world's peoples: {choices}.")


def _name_protagonist_from_people(project_dir: str, people_id: str) -> str:
    """Redraw the protagonist's name from one people's bank, once the banks are
    on disk (they are written after the project, and its protagonist, exist).
    The 2026-12-12 rehearsal's protagonist was Idris Roseheart, from the
    fantasy bank, among walk-ons all named in the river people's tongue."""
    from ..tools.name_generator import NameGenerator
    state = load_project_state(project_dir)
    memory = MemoryManager(Path(project_dir))
    hero = memory.load_character(state.get("active_character") or "")
    if hero is None or (hero.metadata or {}).get("minted") != "generated":
        return ""  # the author named the protagonist; their name stands
    data_dir = Path(__file__).resolve().parent.parent / "data" / "names"
    gen = NameGenerator(data_dir, languages_file=_languages_file_for(project_dir))
    drawn = gen.generate_name(gender=hero.gender, affiliation=people_id)
    if drawn.get("people") != people_id:
        raise ValueError(f"No name could be drawn from {people_id}'s bank.")
    hero.first_name = drawn["first_name"]
    hero.family_name = drawn.get("last_name", "")
    hero.metadata = dict(hero.metadata or {}, worldgen={
        "people": people_id, "language": drawn.get("language", ""),
        "name_meaning": drawn.get("meaning", "")})
    memory.save_character(hero)
    return hero.full_name


@app.command()
def new(
    name: str = typer.Argument(..., help="Name of the novel"),
    dir: Optional[str] = typer.Option(
        None,
        "--dir",
        "-d",
        help="Base directory for novel (default: ~/novels)"
    ),
    interactive: bool = typer.Option(
        True,
        "--interactive/--no-interactive",
        help="Use interactive story foundation wizard (recommended for new users)"
    ),
    foundation_file: Optional[Path] = typer.Option(
        None,
        "--foundation",
        "-f",
        help="Load story foundation from YAML file"
    ),
    genre: Optional[str] = typer.Option(
        None,
        "--genre",
        help="Story genre (e.g., fantasy, sci-fi, thriller)"
    ),
    premise: Optional[str] = typer.Option(
        None,
        "--premise",
        help="Story premise (1-2 sentences)"
    ),
    protagonist: Optional[str] = typer.Option(
        None,
        "--protagonist",
        help="Protagonist archetype (personality/role)"
    ),
    protagonist_gender: Optional[str] = typer.Option(
        None,
        "--protagonist-gender",
        help=(
            "Protagonist's gender (male or female), recorded with the generated "
            "name. Required unless the foundation file sets protagonist_gender: "
            "it is never guessed or drawn at random."
        )
    ),
    protagonist_age: Optional[str] = typer.Option(
        None,
        "--protagonist-age",
        help=(
            "Protagonist's age group: young (up to about 30), adult or old (over "
            "about 60). Required unless the foundation file sets protagonist_age; "
            "it decides which personas fit and is never guessed."
        )
    ),
    goal: Optional[str] = typer.Option(
        None,
        "--goal",
        help=(
            "The story's main goal, one sentence (the foundation's primary_goal). "
            "The throughline check measures every scene against it; without it "
            "that check has nothing to measure."
        )
    ),
    protagonist_people: Optional[str] = typer.Option(
        None,
        "--protagonist-people",
        help=(
            "With imported languages: the people (id, name or language name) "
            "the protagonist belongs to; the name is drawn in that people's "
            "tongue. Required when languages are imported, so a protagonist "
            "is never named from another culture than the world by accident."
        )
    ),
    book_kind: Optional[str] = typer.Option(
        None,
        "--book-kind",
        help=(
            "Kind of book: literary, upmarket (in between) or commercial. "
            "Optional; recorded in the foundation for the structure checks "
            "that depend on it, and never guessed."
        )
    ),
    reader_age: Optional[str] = typer.Option(
        None,
        "--reader-age",
        help="Who the book is for: middle_grade, young_adult or adult. Optional."
    ),
    cruel_world: Optional[bool] = typer.Option(
        None,
        "--cruel-world/--no-cruel-world",
        help=(
            "The story promises a world where misfortune strikes without "
            "cause. Optional."
        )
    ),
    setting: Optional[str] = typer.Option(
        None,
        "--setting",
        help="Story setting (time/place/world)"
    ),
    tone: Optional[str] = typer.Option(
        None,
        "--tone",
        help="Story tone (mood/atmosphere)"
    ),
    themes: Optional[str] = typer.Option(
        None,
        "--themes",
        help="Story themes (comma-separated)"
    ),
    name_bank: Optional[str] = typer.Option(
        None,
        "--name-bank",
        help=(
            "Name bank for characters, overriding the genre "
            "(auto, " + ", ".join(NameGenerator.available_banks()) + "). "
            "Places and titles stay on auto, so Victorian names can sit in a "
            "science-fiction setting."
        )
    ),
    names_file: Optional[Path] = typer.Option(
        None,
        "--names-file",
        help=(
            "A YAML file with a names: block (e.g. written by "
            "scripts/real_names_list.py: a real culture, its layer, and the "
            "exact names the novel may use), applied before the protagonist "
            "is named."
        )
    ),
    names_list: Optional[Path] = typer.Option(
        None,
        "--names-list",
        help=(
            "A ready-made name list (JSON) written by world-building's "
            "'names --real <culture> --export-list <file>': the novel's people "
            "are named from exactly those names, as that file spells and "
            "builds them. Copied into the novel's config."
        )
    ),
    places_file: Optional[Path] = typer.Option(
        None,
        "--places-file",
        help=(
            "The place list the novel names its places from, and from nothing "
            "else (written by world-building: worldgen names --real <culture> "
            "--kind place --write-list <file>, then cut down by hand). It is "
            "copied into the novel's folder as places.txt, which you can keep "
            "editing; when every place on it is used, the tick fails."
        )
    ),
    world: Optional[Path] = typer.Option(
        None,
        "--world",
        help=(
            "Start from a worldgen world file (schema worldgen/sector@0.1 or "
            "worldgen/region@0.1). Its factions or realms, worlds or settlements, "
            "magic, calendar and story hooks are imported as factions, locations "
            "and lore, and the foundation's genre and setting default to the world's."
        )
    ),
    languages: Optional[Path] = typer.Option(
        None,
        "--languages",
        help=(
            "A worldgen languages file (schema worldgen/languages@0.1) for the "
            "same world: each people's language becomes a bank name.generate can "
            "draw from by affiliation, a lexicon and phrasebook the planner can "
            "request one native phrase from (language.phrase, language.word), "
            "and one line the writer sees. Without it, <world stem>-languages.json "
            "beside the world file is used when present."
        )
    ),
):
    """Create a new novel project with optional story foundation.

    Creates a complete project structure with memory directories,
    configuration files, and initial state. By default, runs the
    interactive story foundation wizard so the LLM has clear
    constraints (genre, premise, setting, etc.). Advanced users
    can disable the wizard with ``--no-interactive`` or supply a
    foundation via file/CLI options.

    Examples:
        # Recommended: interactive foundation setup (default)
        novel new my-story

        # Explicitly disable interactive wizard (bare project)
        novel new my-story --no-interactive

        # Load foundation from file (non-interactive)
        novel new my-story --foundation foundation.yaml

        # Specify foundation via command-line (non-interactive)
        novel new my-story --genre "science fiction" --premise "..." --protagonist "..." --setting "..." --tone "..."

        # Start from a worldgen world; genre and setting come from the file
        novel new my-story --world region.json --no-interactive

        # ... with its peoples' languages (auto-detected as region-languages.json)
        novel new my-story --world region.json --languages languages.json --no-interactive
    """
    try:
        # Determine foundation source
        foundation = None

        # A worldgen world is read and mapped before anything is created, so a
        # bad file fails here rather than after a project directory exists.
        world_entities: Optional[WorldEntities] = None
        language_entities: Optional[LanguageEntities] = None
        languages_path, languages_auto = _resolve_languages_path(world, languages)
        if world:
            world_entities = _load_world_entities(world)
            typer.echo(f"🌍 World: {world_entities.title} ({world_entities.schema})")
            typer.echo(f"   {world_entities.setting}")
        if languages_path is not None:
            language_entities = _load_language_entities(languages_path, world)
            spoken = ", ".join(n.name for n in language_entities.languages)
            found = " (found beside the world file)" if languages_auto else ""
            typer.echo(f"🗣️  Languages: {languages_path}{found}")
            typer.echo(f"   {len(language_entities.languages)} languages: {spoken}")
        try:
            hero_people = _resolve_protagonist_people(language_entities, protagonist_people)
        except ValueError as e:
            typer.echo(f"❌ {e}", err=True)
            raise typer.Exit(1)

        # If the user has provided an explicit non-interactive source
        # (foundation file or CLI foundation fields), disable the
        # interactive wizard even though it is the default.
        has_foundation_args = any([genre, premise, protagonist, setting, tone, themes])
        interactive_effective = interactive
        if foundation_file or has_foundation_args:
            interactive_effective = False

        llm_backend_override: Optional[str] = None
        llm_model_override: Optional[str] = None
        plot_config: Optional[Dict[str, Any]] = None
        name_banks: Optional[Dict[str, Any]] = None

        if name_bank:
            valid = NameGenerator.available_banks()
            if name_bank.strip().lower() not in valid + ["auto"]:
                typer.echo(
                    f"❌ Unknown name bank '{name_bank}'. "
                    f"Choose one of: auto, {', '.join(valid)}.", err=True)
                raise typer.Exit(1)
            name_banks = {"person_bank": name_bank.strip().lower()}

        if names_file:
            import yaml
            try:
                loaded = yaml.safe_load(Path(names_file).read_text(encoding="utf-8")) or {}
            except (OSError, yaml.YAMLError) as e:
                typer.echo(f"❌ Cannot read {names_file}: {e}", err=True)
                raise typer.Exit(1)
            block = loaded.get("names") if isinstance(loaded, dict) else None
            if not isinstance(block, dict):
                typer.echo(f"❌ {names_file} has no names: block.", err=True)
                raise typer.Exit(1)
            if name_banks and block.get("person_bank") and block["person_bank"] != name_banks.get("person_bank"):
                typer.echo("❌ --name-bank and --names-file name different banks.", err=True)
                raise typer.Exit(1)
            name_banks = {**(name_banks or {}), **block}

        if names_list:
            from ..tools import real_names
            if names_file:
                typer.echo("❌ Give --names-list or --names-file, not both.", err=True)
                raise typer.Exit(1)
            try:
                listed = real_names.read_name_list(Path(names_list))
            except ValueError as e:
                typer.echo(f"❌ {e}", err=True)
                raise typer.Exit(1)
            bank = f"{real_names.REAL_PREFIX}{listed['culture']['id']}"
            if name_banks and name_banks.get("person_bank") not in (None, bank):
                typer.echo(f"❌ --name-bank is {name_banks['person_bank']}, but {names_list} holds {bank} names.", err=True)
                raise typer.Exit(1)
            name_banks = {**(name_banks or {}), "person_bank": bank, "real": {"list": listed}}

        if places_file:
            from ..tools.place_list import PlaceListError, read_place_list
            try:
                listed = read_place_list(places_file)
            except PlaceListError as e:
                typer.echo(f"❌ {e}", err=True)
                raise typer.Exit(1)
            name_banks = {**(name_banks or {}), "places_file": PLACES_FILE_NAME}

        if interactive_effective:
            # Interactive prompting (recommended default)
            foundation, plot_config = prompt_for_foundation()
            if name_banks is None:
                chosen = _prompt_for_name_bank(getattr(foundation, "genre", "") or "")
                if chosen:
                    name_banks = {"person_bank": chosen}
            llm_backend_override, llm_model_override = _prompt_for_llm_selection()
        elif foundation_file:
            # Load from file
            # With --world the file may leave genre and setting out; the
            # world's fill them, as the --world help says (a 2026-12-12
            # rehearsal had to add them by hand).
            world_defaults = None
            if world_entities is not None:
                world_defaults = {"genre": world_entities.genre,
                                  "setting": _foundation_from_world(
                                      world_entities,
                                      language_entities=language_entities).setting}
            foundation = load_foundation_from_file(foundation_file, defaults=world_defaults)
            typer.echo(f"✅ Loaded foundation from: {foundation_file}")
        elif world_entities is not None:
            # The world supplies genre and setting wherever the user did not;
            # the rest is filled so the project has a usable foundation.
            foundation = _foundation_from_world(
                world_entities, genre=genre, premise=premise,
                protagonist=protagonist, setting=setting, tone=tone, themes=themes,
                language_entities=language_entities)
        else:
            # Try to create from command-line args (may return None)
            foundation = create_foundation_from_args(
                genre=genre,
                premise=premise,
                protagonist=protagonist,
                setting=setting,
                tone=tone,
                themes=themes
            )
        
        # The kind of book, when given on the command line, is recorded on the
        # foundation (a value there already must agree).
        if any(v is not None for v in (book_kind, reader_age, cruel_world)):
            if foundation is None:
                typer.echo(
                    "❌ --book-kind, --reader-age and --cruel-world describe a "
                    "story foundation; give one (--foundation, the wizard, or "
                    "the foundation options).", err=True)
                raise typer.Exit(1)
            from .foundation import apply_book_fields
            apply_book_fields(foundation, book_kind, reader_age, cruel_world)

        # The story's goal, when given on the command line (a different one in
        # the foundation file is refused, like the book fields).
        if (goal or "").strip():
            if foundation is None:
                typer.echo("❌ --goal belongs to a story foundation; give one "
                           "(--foundation, the wizard, or the foundation options).", err=True)
                raise typer.Exit(1)
            stated = (foundation.primary_goal or "").strip()
            if stated and stated != goal.strip():
                typer.echo(f"❌ The goal is given twice and disagrees: {goal.strip()!r} on "
                           f"the command line, {stated!r} in the foundation.", err=True)
                raise typer.Exit(1)
            foundation.primary_goal = goal.strip()

        # Create project with optional foundation, LLM overrides, and plot config
        project_dir = create_novel_project(
            name,
            dir,
            foundation=foundation,
            llm_backend=llm_backend_override,
            llm_model=llm_model_override,
            plot_config=plot_config,
            name_banks=name_banks,
            protagonist_gender=protagonist_gender,
            protagonist_age=protagonist_age,
        )
        typer.echo(f"✅ Created novel project: {project_dir}")

        if places_file:
            import shutil
            shutil.copyfile(places_file, Path(project_dir) / PLACES_FILE_NAME)
            typer.echo(
                f"🏘️  Place names come only from {PLACES_FILE_NAME} "
                f"({len(listed)} places, copied from {places_file})")
            from .. import history as novel_history
            if novel_history.has_repo(project_dir):
                novel_history.commit(project_dir, f"place list from {Path(places_file).name}")

        if world_entities is not None:
            created = _import_world_into_project(project_dir, world, world_entities)
            typer.echo(
                f"🌍 Imported world: {len(created['factions'])} factions, "
                f"{len(created['locations'])} locations, {len(created['lore'])} lore items")
            if language_entities is not None and languages_path is not None:
                lang_created = _import_languages_into_project(
                    project_dir, languages_path, language_entities, auto_detected=languages_auto)
                counts = language_entities.counts()
                typer.echo(
                    f"🗣️  Imported languages: {counts['languages']} languages, "
                    f"{counts['words']} words, {counts['phrases']} phrases, "
                    f"{counts['names']} names in "
                    f"{Path(lang_created['bank_file']).relative_to(project_dir)}")
                if hero_people:
                    renamed = _name_protagonist_from_people(project_dir, hero_people)
                    if renamed:
                        typer.echo(f"   Protagonist named in {hero_people}'s tongue: {renamed}")

        from .. import history as novel_history
        if novel_history.has_repo(project_dir):
            if world_entities is not None:
                novel_history.commit(project_dir, f"world imported from {Path(world).name}")
            typer.echo("🗂️  Version history on: every tick is committed (git log in the novel folder)")
        elif Config().get('history.git', True):
            typer.echo("   Version history off: git is not on the PATH")

        if name_banks and name_banks.get("person_bank"):
            typer.echo(f"   Character names: {name_banks['person_bank']} bank")

        if foundation:
            typer.echo(f"\n📚 Story foundation set:")
            typer.echo(f"   Genre: {foundation.genre}")
            typer.echo(f"   Setting: {foundation.setting}")
            if (foundation.primary_goal or "").strip():
                typer.echo(f"   Goal: {foundation.primary_goal}")
            else:
                # 2026-12-12 rehearsal: no goal was set, the automatic one
                # never came, and the throughline check measured nothing for
                # the whole novel.
                typer.echo("   ⚠️  No story goal: the throughline check will measure "
                           "nothing. Set primary_goal in the foundation or pass --goal.")
        
        if plot_config and plot_config.get("use_plot_first"):
            typer.echo(f"\n📋 Plot-first mode enabled:")
            if not plot_config.get("allow_beat_skip") and not plot_config.get("fallback_to_reactive"):
                typer.echo(f"   Mode: Strict (beats enforced)")
            else:
                typer.echo(f"   Mode: Lenient/Standard")
            typer.echo(f"   Beats will auto-generate starting from tick 2")
        
        typer.echo(f"\n📝 Next steps:")
        typer.echo(f"  cd {project_dir}")
        typer.echo(f"  novel tick  # Run a few ticks to establish characters/world")
        if plot_config and plot_config.get("use_plot_first"):
            typer.echo(f"  # Plot beats will auto-generate from tick 2 onwards")
    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)
    except IOError as e:
        typer.echo(f"❌ Error creating project: {e}", err=True)
        raise typer.Exit(1)


# tick() and run() declare their options with Annotated so every default is a
# real Python value. resume() calls them as plain functions, and with the older
# `x = typer.Option(default, ...)` style such a caller receives the OptionInfo
# object itself for any argument it leaves out.
@app.command()
def tick(
    project: Annotated[Optional[str], typer.Option(
        "--project",
        "-p",
        help="Path to novel project (default: current directory)"
    )] = None,
    save_prompts: Annotated[bool, typer.Option(
        "--save-prompts",
        help="Save prompts to prompts/ directory for inspection"
    )] = False,
    llm_backend: Annotated[Optional[str], typer.Option(
        "--llm-backend",
        help="LLM backend: codex, api (multi-provider API), gemini-cli (Gemini CLI), or claude-cli (Claude Code CLI)"
    )] = None,
    llm_model: Annotated[Optional[str], typer.Option(
        "--llm-model",
        help="Model name for API backend (e.g., gpt-5.5, claude-sonnet-4-5, claude-haiku-4-5, gemini-3-flash-preview)"
    )] = None,
    codex_bin: Annotated[Optional[str], typer.Option(
        "--codex-bin",
        help="Path to Codex CLI binary"
    )] = None,
):
    """Run one story generation tick.
    
    Executes the full story generation pipeline:
    - Planning with LLM
    - Tool execution
    - Scene prose generation
    - Quality evaluation
    - Scene commit to disk and memory
    
    Example:
        novel tick
        novel tick --project ~/novels/my-story
    """
    try:
        # Find project directory
        project_dir = Path(find_project_dir(project))
        typer.echo(f"📖 Running tick for project: {project_dir}")
        
        # Track as recent project
        recent = RecentProjects()
        state = load_project_state(project_dir)
        recent.add_project(str(project_dir), state.get('novel_name'))
        
        # Load config
        config = get_project_config(project_dir)
        
        # Determine LLM backend configuration
        backend = llm_backend or config.get('llm.backend', 'codex')
        codex_bin_effective = codex_bin or config.get('llm.codex_bin_path', 'codex')
        # Prefer generic llm.model, fall back to legacy openai_model, then default
        model = (
            llm_model
            or config.get('llm.model')
            or config.get('llm.openai_model', DEFAULT_API_MODEL)
        )
        
        # Show prompt saving status
        if save_prompts:
            typer.echo(f"   💾 Saving prompts to: {project_dir}/prompts/")
        
        current_tick = state['current_tick']
        typer.echo(f"   Current tick: {current_tick}")
        
        # Initialize LLM backend
        try:
            llm = initialize_llm_with_persona(
                backend=backend,
                codex_bin=codex_bin_effective,
                model=model,
                timeout=config.get('llm.timeout', 300),
            )
            typer.echo(f"✅ LLM backend initialized: {backend}")
        except RuntimeError as e:
            typer.echo(f"❌ {e}", err=True)
            raise typer.Exit(1)
        
        # Initialize tool registry
        typer.echo(f"🔧 Registering tools...")
        tool_registry = ToolRegistry()
        
        # Initialize memory components
        memory_manager = MemoryManager(project_dir)
        vector_store = VectorStore(project_dir)
        
        # Register all tools
        # Get data directory for name generator
        data_dir = Path(__file__).parent.parent / "data" / "names"
        genre = (state.get('story_foundation') or {}).get('genre') or 'scifi'
        # Name banks come from the names.* config block, falling back to genre
        # routing. Settled here, once, so no tool asks the model for it. An
        # imported world's languages add per-people banks from memory/.
        name_gen_tool = NameGeneratorTool.from_config(
            data_dir, config, genre, languages_file=_languages_file_for(project_dir),
            project_dir=project_dir)
        
        # Get beat_mode for strict name generation enforcement
        beat_mode = config.get('plot.beat_mode', 'soft_hint')

        tool_registry.register(name_gen_tool)
        tool_registry.register(MemorySearchTool(memory_manager, vector_store))
        character_tool = CharacterGenerateTool(memory_manager, vector_store, name_gen_tool.generator, beat_mode=beat_mode, genre=genre)
        tool_registry.register(character_tool)
        tool_registry.register(WalkOnTool(character_tool))
        tool_registry.register(LocationGenerateTool(memory_manager, vector_store, name_gen_tool.generator, genre=genre))
        tool_registry.register(RelationshipCreateTool(memory_manager))
        tool_registry.register(RelationshipUpdateTool(memory_manager))
        tool_registry.register(RelationshipQueryTool(memory_manager))
        # Faction tools
        tool_registry.register(FactionGenerateTool(memory_manager, vector_store, name_gen_tool.generator, genre=genre))
        tool_registry.register(FactionUpdateTool(memory_manager, vector_store))
        tool_registry.register(FactionQueryTool(memory_manager, vector_store))
        # Native-language tools, only when the world's languages were imported
        for language_tool in language_tools_for(_languages_file_for(project_dir), name_gen_tool.generator):
            tool_registry.register(language_tool)
        
        typer.echo(f"   Registered {len(tool_registry)} tools")
        
        # Create agent
        typer.echo(f"🤖 Initializing story agent...")
        agent = StoryAgent(project_dir, llm, tool_registry, config, save_prompts=save_prompts)
        
        # Execute tick
        typer.echo(f"\n⚙️  Executing tick {current_tick}...")
        
        result = agent.tick()
        
        typer.echo(f"\n✅ Tick {current_tick} completed successfully!")
        typer.echo(f"   📋 Plan: {result['plan_file']}")
        typer.echo(f"   📝 Scene: {result['scene_file']}")
        typer.echo(f"   📊 Word count: {result['word_count']}")
        typer.echo(f"   🔧 Actions: {result['actions_executed']}")
        
        # Show entity updates if any
        entities = result.get('entities_updated', {})
        if entities and any(entities.values()):
            typer.echo(f"\n   📊 Entity Updates:")
            if entities.get('characters_updated'):
                typer.echo(f"      👤 Characters: {entities['characters_updated']}")
            if entities.get('locations_updated'):
                typer.echo(f"      📍 Locations: {entities['locations_updated']}")
            if entities.get('loops_created'):
                typer.echo(f"      🔄 Loops created: {entities['loops_created']}")
            if entities.get('loops_resolved'):
                typer.echo(f"      ✓ Loops resolved: {entities['loops_resolved']}")
            if entities.get('relationships_updated'):
                typer.echo(f"      🤝 Relationships: {entities['relationships_updated']}")
        
        # Show warnings if any
        if result.get('eval_warnings'):
            typer.echo(f"\n   ⚠️  Warnings: {len(result['eval_warnings'])}")
            for warning in result['eval_warnings']:
                typer.echo(f"      - {warning}")
        
        typer.echo(f"\n   ⏭️  Next tick: {current_tick + 1}")
        
        # Show multi-stage planner stats if available (Phase 7A.5)
        if result.get('stage_stats'):
            _show_stage_stats(result['stage_stats'])
        
        # Show story stats summary
        _show_story_stats(project_dir, state)
        
    except RuntimeError as e:
        # Tool execution error - details saved to /errors/
        typer.echo(f"\n❌ Tick execution failed", err=True)
        typer.echo(f"   Error: {str(e)}", err=True)
        typer.echo(f"\n📋 Error details saved to {project_dir}/errors/", err=True)
        typer.echo(f"\n🔧 Recovery options:", err=True)
        typer.echo(f"   1. Fix the issue and run 'novel tick' again", err=True)
        typer.echo(f"   2. Manually edit the plan file", err=True)
        typer.echo(f"   3. Skip this tick (edit state.json)", err=True)
        raise typer.Exit(1)
    
    except ValueError as e:
        typer.echo(f"❌ Validation error: {e}", err=True)
        raise typer.Exit(1)
    
    except Exception as e:
        typer.echo(f"❌ Unexpected error: {e}", err=True)
        import traceback
        typer.echo(traceback.format_exc(), err=True)
        raise typer.Exit(1)


@app.command()
def run(
    n: Annotated[int, typer.Option(
        "--n",
        "-n",
        help="Number of ticks to run"
    )] = 5,
    project: Annotated[Optional[str], typer.Option(
        "--project",
        "-p",
        help="Path to novel project"
    )] = None,
    checkpoint_interval: Annotated[int, typer.Option(
        "--checkpoint-interval",
        help="Create checkpoint every N ticks (0 to disable)"
    )] = 10,
    retries: Annotated[int, typer.Option(
        "--retries",
        help="Retry a failed tick up to N times before stopping (helps transient CLI-backend timeouts)"
    )] = 1,
    llm_backend: Annotated[Optional[str], typer.Option(
        "--llm-backend",
        help="LLM backend: codex, api (multi-provider API), gemini-cli (Gemini CLI), or claude-cli (Claude Code CLI)"
    )] = None,
    llm_model: Annotated[Optional[str], typer.Option(
        "--llm-model",
        help="Model name for API backend (e.g., gpt-5.5, claude-sonnet-4-5, claude-haiku-4-5, gemini-3-flash-preview)"
    )] = None,
    codex_bin: Annotated[Optional[str], typer.Option(
        "--codex-bin",
        help="Path to Codex CLI binary"
    )] = None,
):
    """Run multiple story generation ticks.
    
    Runs N consecutive ticks, generating multiple scenes.
    Automatically creates checkpoints at specified intervals.
    
    Example:
        novel run --n 10
        novel run --n 5 --project ~/novels/my-story
        novel run --n 20 --checkpoint-interval 5
    """
    retries = max(0, retries)

    from ..memory.checkpoint import create_checkpoint, should_create_checkpoint
    
    try:
        project_dir = Path(find_project_dir(project))
        typer.echo(f"📖 Running {n} ticks for project: {project_dir}")
        
        # Track as recent project
        recent = RecentProjects()
        state = load_project_state(project_dir)
        recent.add_project(str(project_dir), state.get('novel_name'))
        
        # Show LLM backend info once before the loop
        config = get_project_config(project_dir)
        backend_display = llm_backend or config.get('llm.backend', 'codex')
        model_display = (
            llm_model
            or config.get('llm.model')
            or config.get('llm.openai_model', DEFAULT_API_MODEL)
        )
        typer.echo(f"🤖 LLM backend: {backend_display} (model={model_display})")
        
        if checkpoint_interval > 0:
            typer.echo(f"💾 Checkpoints enabled (every {checkpoint_interval} ticks)\n")
        else:
            typer.echo(f"💾 Checkpoints disabled\n")
        
        # Track last checkpoint
        state = load_project_state(project_dir)
        last_checkpoint_tick = None
        
        # Find last checkpoint if any
        from ..memory.checkpoint import list_checkpoints
        checkpoints = list_checkpoints(project_dir)
        if checkpoints:
            last_checkpoint_tick = max(c.tick for c in checkpoints)
        
        successful_ticks = 0
        
        for i in range(n):
            typer.echo(f"--- Tick {i+1}/{n} ---")

            # Retry a failed tick before giving up. CLI-agent backends
            # (gemini-cli / claude-cli) occasionally time out on a heavy planner
            # call, and the same tick usually succeeds on a fresh attempt. Each
            # attempt reloads fresh state, so a retry is a clean re-run.
            tick_ok = False
            for attempt in range(retries + 1):
                try:
                    # Load fresh state
                    state = load_project_state(project_dir)
                    config = get_project_config(project_dir)
                    current_tick = state['current_tick']

                    # Initialize LLM backend
                    backend = llm_backend or config.get('llm.backend', 'codex')
                    codex_bin_effective = codex_bin or config.get('llm.codex_bin_path', 'codex')
                    model = (
                        llm_model
                        or config.get('llm.model')
                        or config.get('llm.openai_model', DEFAULT_API_MODEL)
                    )
                    llm = initialize_llm_with_persona(
                        backend=backend,
                        codex_bin=codex_bin_effective,
                        model=model,
                        timeout=config.get('llm.timeout', 300),
                    )

                    # Initialize tool registry
                    tool_registry = ToolRegistry()
                    memory_manager = MemoryManager(project_dir)
                    vector_store = VectorStore(project_dir)

                    # Get data directory for name generator
                    data_dir = Path(__file__).parent.parent / "data" / "names"
                    genre = (state.get('story_foundation') or {}).get('genre') or 'scifi'
                    # Same resolution as tick(): config first, genre routing
                    # second, the model nowhere.
                    name_gen_tool = NameGeneratorTool.from_config(
                        data_dir, config, genre, languages_file=_languages_file_for(project_dir),
                        project_dir=project_dir)

                    # Get beat_mode for strict name generation enforcement
                    beat_mode = config.get('plot.beat_mode', 'soft_hint')

                    tool_registry.register(name_gen_tool)
                    tool_registry.register(MemorySearchTool(memory_manager, vector_store))
                    character_tool = CharacterGenerateTool(memory_manager, vector_store, name_gen_tool.generator, beat_mode=beat_mode, genre=genre)
                    tool_registry.register(character_tool)
                    tool_registry.register(WalkOnTool(character_tool))
                    tool_registry.register(LocationGenerateTool(memory_manager, vector_store, name_gen_tool.generator, genre=genre))
                    tool_registry.register(RelationshipCreateTool(memory_manager))
                    tool_registry.register(RelationshipUpdateTool(memory_manager))
                    tool_registry.register(RelationshipQueryTool(memory_manager))
                    # Faction tools
                    tool_registry.register(FactionGenerateTool(memory_manager, vector_store, name_gen_tool.generator, genre=genre))
                    tool_registry.register(FactionUpdateTool(memory_manager, vector_store))
                    tool_registry.register(FactionQueryTool(memory_manager, vector_store))
                    # Native-language tools, only when the world's languages were imported
                    for language_tool in language_tools_for(_languages_file_for(project_dir), name_gen_tool.generator):
                        tool_registry.register(language_tool)

                    # Create agent
                    agent = StoryAgent(project_dir, llm, tool_registry, config)

                    # Execute tick
                    result = agent.tick()

                    typer.echo(f"   ✅ Tick {current_tick} completed")
                    typer.echo(f"   📝 Scene: {result['scene_file']}")
                    typer.echo(f"   📊 Words: {result['word_count']}\n")

                    successful_ticks += 1

                    # Check if we should create checkpoint
                    if checkpoint_interval > 0:
                        new_tick = current_tick + 1  # Tick was incremented
                        if should_create_checkpoint(new_tick, checkpoint_interval, last_checkpoint_tick):
                            typer.echo(f"   💾 Creating checkpoint...")
                            try:
                                checkpoint_path = create_checkpoint(
                                    project_dir,
                                    new_tick,
                                    f"auto (novel run --n {n})"
                                )
                                typer.echo(f"   ✅ Checkpoint created: {checkpoint_path.name}\n")
                                last_checkpoint_tick = new_tick
                            except Exception as e:
                                typer.echo(f"   ⚠️  Checkpoint failed: {e}\n")

                    tick_ok = True
                    break  # tick succeeded; stop retrying

                except Exception as e:
                    if attempt < retries:
                        typer.echo(f"   ⚠️  Tick failed (attempt {attempt + 1}/{retries + 1}): {e}")
                        typer.echo(f"   Retrying...\n")
                        continue
                    typer.echo(f"   ❌ Tick failed after {retries + 1} attempts: {e}\n")

            if not tick_ok:
                typer.echo(f"   Stopping after {successful_ticks} successful ticks")
                break
        
        typer.echo(f"\n✅ Completed {successful_ticks}/{n} ticks")
        
    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)
    except Exception as e:
        typer.echo(f"❌ Unexpected error: {e}", err=True)
        raise typer.Exit(1)


@app.command()
def summarize(
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project"
    )
):
    """Compile summaries of all scenes.
    
    Generates a summary document from all scene files.
    
    Example:
        novel summarize
        novel summarize --project ~/novels/my-story
    """
    try:
        project_dir = find_project_dir(project)
        typer.echo(f"📖 Summarizing project: {project_dir}")
        
        # TODO: Implement summarization (Phase 2-3)
        typer.echo(f"TODO: Implement scene summarization")
        
    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@app.command()
def status(
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project"
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Output as JSON"
    )
):
    """Show current project status.
    
    Displays project information, current tick, and statistics.
    
    Example:
        novel status
        novel status --json
    """
    from .commands.status import get_status_info, display_status, display_status_json
    
    try:
        project_dir = Path(find_project_dir(project))
        state = load_project_state(project_dir)
        
        info = get_status_info(project_dir, state)
        
        if json_output:
            display_status_json(info)
        else:
            display_status(info)
        
    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@app.command(name="list")
def list_entities(
    entity_type: str = typer.Argument(
        ...,
        help="Entity type to list: characters, locations, loops, scenes, factions"
    ),
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project"
    ),
    verbose: bool = typer.Option(
        False,
        "-v",
        "--verbose",
        help="Show detailed information"
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Output as JSON"
    )
):
    """List entities in the project.
    
    Examples:
        novel list characters
        novel list locations --verbose
        novel list loops --json
        novel list scenes
    """
    from .commands.list import (
        list_characters, list_locations, list_open_loops, list_scenes, list_factions,
        display_characters, display_locations, display_loops, display_scenes, display_factions,
        display_json
    )
    
    try:
        project_dir = Path(find_project_dir(project))
        
        if entity_type == "characters":
            items = list_characters(project_dir, verbose)
            if json_output:
                display_json(items)
            else:
                display_characters(items, verbose)
        
        elif entity_type == "locations":
            items = list_locations(project_dir, verbose)
            if json_output:
                display_json(items)
            else:
                display_locations(items, verbose)
        
        elif entity_type == "loops":
            items = list_open_loops(project_dir, verbose)
            if json_output:
                display_json(items)
            else:
                display_loops(items, verbose)
        
        elif entity_type == "scenes":
            items = list_scenes(project_dir, verbose)
            if json_output:
                display_json(items)
            else:
                display_scenes(items, verbose)
        elif entity_type == "factions":
            items = list_factions(project_dir, verbose)
            if json_output:
                display_json(items)
            else:
                display_factions(items, verbose)
        
        else:
            typer.echo(f"❌ Unknown entity type: {entity_type}", err=True)
            typer.echo("Valid types: characters, locations, loops, scenes, factions", err=True)
            raise typer.Exit(1)
        
    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@app.command()
def inspect(
    id: Optional[str] = typer.Option(
        None,
        "--id",
        help="Entity ID (C0, L0, S001, etc.)"
    ),
    file: Optional[str] = typer.Option(
        None,
        "--file",
        help="Direct file path"
    ),
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project"
    ),
    raw: bool = typer.Option(
        False,
        "--raw",
        help="Output raw JSON"
    ),
    history_limit: int = typer.Option(
        5,
        "--history-limit",
        help="Number of history entries to show"
    )
):
    """Inspect detailed information about an entity.
    
    Examples:
        novel inspect --id C0
        novel inspect --id L3 --verbose
        novel inspect --file memory/characters/C0.json --raw
    """
    from .commands.inspect import inspect_entity
    
    try:
        project_dir = Path(find_project_dir(project))
        
        file_path = Path(file) if file else None
        success = inspect_entity(project_dir, id, file_path, raw, history_limit)
        
        if not success:
            raise typer.Exit(1)
        
    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@app.command()
def goals(
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project"
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Output as JSON"
    )
):
    """Show goal hierarchy and protagonist goals.
    
    Displays the story goal, protagonist goals (immediate, arc, story),
    and goal progress tracking.
    
    Example:
        novel goals
        novel goals --json
    """
    from .commands.goals import get_goals_info, display_goals, display_goals_json

    try:
        project_dir = Path(find_project_dir(project))
        state = load_project_state(project_dir)

        info = get_goals_info(project_dir, state)

        if json_output:
            display_goals_json(info)
        else:
            display_goals(info)

    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@app.command()
def metrics(
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project"
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Output as JSON"
    )
):
    """Show the per-tick coherence rubric (Phase 3 instrumentation).

    Displays open-loop churn, contradictions detected, tension, and goal relevance
    recorded each tick in memory/metrics.jsonl.

    Example:
        novel metrics
        novel metrics --json
    """
    from .commands.metrics import get_metrics_info, display_metrics, display_metrics_json

    try:
        project_dir = Path(find_project_dir(project))

        info = get_metrics_info(project_dir)

        if json_output:
            display_metrics_json(info)
        else:
            display_metrics(info)

    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@app.command()
def threads(
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project"
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Output as JSON"
    )
):
    """List story threads (Phase 3, interleaving Slice T1 instrumentation).

    Shows each thread seeded from beat plot_threads labels: scenes served,
    tick run pattern, tension range, members, and last activity. Read-only.

    Example:
        novel threads
        novel threads --json
    """
    from .commands.threads import get_threads_info, display_threads, display_threads_json

    try:
        project_dir = Path(find_project_dir(project))

        info = get_threads_info(project_dir)

        if json_output:
            display_threads_json(info)
        else:
            display_threads(info)

    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@app.command()
def changes(
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project"
    ),
    verbose: bool = typer.Option(
        False,
        "--verbose",
        "-v",
        help="List the changes behind each verdict"
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Output as JSON"
    )
):
    """Did each scene change the story? (free check, no model calls)

    One line per scene: moved (a judge agreed something changed), maybe (only
    the extractor says so) or STILL (nothing but mood or description). Read-only.

    Example:
        novel changes
        novel changes -v
    """
    from .commands.changes import get_changes_info, display_changes, display_changes_json

    try:
        project_dir = Path(find_project_dir(project))
        config = Config(str(project_dir / "config.yaml"))
        info = get_changes_info(
            project_dir,
            closures_judged=bool(config.get('coherence.loop_closure', True)))

        if json_output:
            display_changes_json(info)
        else:
            display_changes(info, verbose=verbose)

    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@app.command()
def loops(
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project"
    ),
    all_statuses: bool = typer.Option(
        False,
        "--all",
        help="Include resolved, abandoned and expired loops, not just open ones"
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Output as JSON"
    )
):
    """List open loops with their age and horizon (Phase 3, loop-aging Slice L1).

    Oldest loop first. The horizon says what kind of question each loop asks:
    "scene" suspense that the prose already walked past, an "arc" question with a
    payable answer, or the story's "throughline" restated. Only an arc loop can
    be overdue. Read-only, and it never rewrites the ledger.

    Example:
        novel loops
        novel loops --all --json
    """
    from .commands.loops import get_loops_info, display_loops, display_loops_json

    try:
        project_dir = Path(find_project_dir(project))

        info = get_loops_info(project_dir, status=None if all_statuses else "open")

        if json_output:
            display_loops_json(info)
        else:
            display_loops(info)

    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@app.command()
def lore(
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project"
    ),
    group_by: str = typer.Option(
        "category",
        "--group-by",
        "-g",
        help="Group by: category, type, or none"
    ),
    category: Optional[str] = typer.Option(
        None,
        "--category",
        "-c",
        help="Filter by category"
    ),
    lore_type: Optional[str] = typer.Option(
        None,
        "--type",
        "-t",
        help="Filter by type (rule, fact, constraint, capability, limitation)"
    ),
    importance: Optional[str] = typer.Option(
        None,
        "--importance",
        "-i",
        help="Filter by importance (critical, important, normal, minor)"
    ),
    stats: bool = typer.Option(
        False,
        "--stats",
        "-s",
        help="Show statistics only"
    ),
    json_output: bool = typer.Option(
        False,
        "--json",
        help="Output as JSON"
    )
):
    """Show world lore and rules (Phase 7A.4).
    
    Displays established world rules, constraints, and facts extracted
    from scenes. Helps maintain consistency and track world-building.
    
    Examples:
        novel lore                           # Show all lore grouped by category
        novel lore --group-by type           # Group by type instead
        novel lore --category magic          # Show only magic lore
        novel lore --importance critical     # Show only critical lore
        novel lore --stats                   # Show statistics
        novel lore --json                    # JSON output
    """
    from .commands.lore import (
        get_lore_info, display_lore, display_lore_json, display_lore_stats
    )
    
    try:
        project_dir = Path(find_project_dir(project))
        
        info = get_lore_info(project_dir)
        
        if json_output:
            display_lore_json(info)
        elif stats:
            display_lore_stats(info)
        else:
            display_lore(
                info,
                group_by=group_by,
                filter_category=category,
                filter_type=lore_type,
                filter_importance=importance
            )
        
    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@app.command()
def compile(
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project"
    ),
    output: Optional[str] = typer.Option(
        None,
        "--output",
        "-o",
        help="Output file path (default: manuscript.<ext> for the chosen format)"
    ),
    format: str = typer.Option(
        "markdown",
        "--format",
        help="Output format: markdown, html, prose, epub, pdf (prose = clean text, no headers)"
    ),
    include_metadata: bool = typer.Option(
        True,
        "--include-metadata/--no-metadata",
        help="Include metadata appendix"
    ),
    scenes: Optional[str] = typer.Option(
        None,
        "--scenes",
        help="Scene range: 1-10 or 5,7,9"
    )
):
    """Compile all scenes into a single manuscript.

    Examples:
        novel compile
        novel compile --output draft.md --scenes 1-10
        novel compile --format html --output manuscript.html
        novel compile --format prose --output story.txt  # Clean prose, no headers
        novel compile --format epub                      # -> manuscript.epub
        novel compile --format pdf -o draft.pdf
    """
    from .commands.compile import compile_manuscript, default_output_for_format

    try:
        project_dir = Path(find_project_dir(project))
        output_path = Path(output) if output else Path(default_output_for_format(format))
        
        success = compile_manuscript(
            project_dir,
            output_path,
            format,
            include_metadata,
            scenes
        )
        
        if not success:
            raise typer.Exit(1)
        
    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@plot_app.command("status")
def plot_status(
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project (default: current directory)",
    ),
    detailed: bool = typer.Option(
        False,
        "--detailed",
        "-d",
        help="Show detailed beat list with status and execution info",
    ),
):
    """Show plot outline status (beats and validation)."""
    try:
        project_dir = Path(find_project_dir(project))
        info = get_plot_status(project_dir)
        display_plot_status(info)
        if detailed:
            display_plot_status_detailed(project_dir)
    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@plot_app.command("next")
def plot_next(
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project (default: current directory)",
    ),
):
    """Show the next pending plot beat, if any."""
    try:
        project_dir = Path(find_project_dir(project))
        beat = get_next_beat(project_dir)
        display_next_beat(beat)
    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@plot_app.command("generate")
def plot_generate(
    count: int = typer.Option(
        5,
        "--count",
        "-n",
        help="Number of beats to generate (stub; Phase 3 prompt to be implemented)",
    ),
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project (default: current directory)",
    ),
):
    """Generate plot beats using the PlotBeat Phase 3 prompt and append them.

    This is CLI-only and does not change the agent tick loop. Beats are stored
    in plot_outline.json and can be inspected with `novel plot status` and
    `novel plot next`.
    """
    try:
        project_dir = Path(find_project_dir(project))
        config = get_project_config(str(project_dir))

        # Determine LLM backend/model from project config (no CLI overrides for now)
        backend = config.get("llm.backend", "codex")
        codex_bin_effective = config.get("llm.codex_bin_path", "codex")
        model = (
            config.get("llm.model")
            or config.get("llm.openai_model", DEFAULT_API_MODEL)
        )

        typer.echo(f"📍 Project: {project_dir}")
        typer.echo(f"🔧 Using LLM backend: {backend} (model={model})")

        # Initialize LLM and generate beats
        try:
            initialize_llm_with_persona(backend=backend, codex_bin=codex_bin_effective, model=model)
        except RuntimeError as e:
            typer.echo(f"❌ Failed to initialize LLM backend: {e}", err=True)
            raise typer.Exit(1)

        result = generate_and_append_beats_cli(project_dir, count)
        display_generated_beats(result)

    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@plot_app.command("revise")
def plot_revise(
    count: int = typer.Option(
        5,
        "--count",
        "-n",
        help="Number of fresh beats to regenerate for the new horizon",
    ),
    reason: str = typer.Option(
        "manual revise",
        "--reason",
        "-r",
        help="Why the horizon is being revised (recorded on abandoned beats)",
    ),
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project (default: current directory)",
    ),
):
    """Rolling horizon: abandon the pending beats and regenerate them from canon.

    Manually triggers the Phase 2 rolling-horizon mechanism: the existing pending
    beats are abandoned and a fresh horizon is re-derived from what the story has
    actually become (recent scenes, open loops, live rosters). New beats are
    generated first, so an LLM failure leaves the current outline untouched.
    Completed / in-progress beats are never disturbed.
    """
    try:
        project_dir = Path(find_project_dir(project))
        config = get_project_config(str(project_dir))

        backend = config.get("llm.backend", "codex")
        codex_bin_effective = config.get("llm.codex_bin_path", "codex")
        model = (
            config.get("llm.model")
            or config.get("llm.openai_model", DEFAULT_API_MODEL)
        )

        typer.echo(f"📍 Project: {project_dir}")
        typer.echo(f"🔧 Using LLM backend: {backend} (model={model})")

        try:
            initialize_llm_with_persona(backend=backend, codex_bin=codex_bin_effective, model=model)
        except RuntimeError as e:
            typer.echo(f"❌ Failed to initialize LLM backend: {e}", err=True)
            raise typer.Exit(1)

        result = revise_and_regenerate_beats_cli(project_dir, count, reason=reason)
        display_revised_beats(result)

    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@plot_app.command("clear")
def plot_clear(
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project (default: current directory)",
    ),
    yes: bool = typer.Option(
        False,
        "--yes",
        "-y",
        help="Skip confirmation prompt",
    ),
):
    """Clear all plot beats from the project.
    
    This deletes the plot_outline.json file. Beats will auto-regenerate
    when plot-first mode is active and the agent reaches the configured
    start tick (default: tick 2).
    
    Examples:
        novel plot clear              # With confirmation
        novel plot clear --yes        # Skip confirmation
    """
    try:
        from .commands.plot import clear_plot_outline
        
        project_dir = Path(find_project_dir(project))
        clear_plot_outline(project_dir, confirm=not yes)
        
    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@app.command()
def plan(
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project"
    ),
    save: Optional[str] = typer.Option(
        None,
        "--save",
        help="Save plan to file"
    ),
    verbose: bool = typer.Option(
        False,
        "-v",
        "--verbose",
        help="Show full context and prompts"
    )
):
    """Preview the next plan without executing it.
    
    Examples:
        novel plan
        novel plan --save preview.json
        novel plan --verbose
    """
    from .commands.plan import preview_plan
    
    try:
        project_dir = Path(find_project_dir(project))
        save_path = Path(save) if save else None
        
        success = preview_plan(project_dir, save_path, verbose)
        
        if not success:
            raise typer.Exit(1)
        
    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@app.command()
def checkpoint(
    action: str = typer.Argument(
        ...,
        help="Action: create, list, restore, delete"
    ),
    checkpoint_id: Optional[str] = typer.Option(
        None,
        "--id",
        help="Checkpoint ID (for restore/delete)"
    ),
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project"
    ),
    message: Optional[str] = typer.Option(
        None,
        "--message",
        "-m",
        help="Description for checkpoint creation"
    )
):
    """Manage project checkpoints.
    
    Examples:
        novel checkpoint create --message "Before major plot twist"
        novel checkpoint list
        novel checkpoint restore --id checkpoint_tick_010
        novel checkpoint delete --id checkpoint_tick_005
    """
    from .commands.checkpoint import (
        create_checkpoint_cmd,
        list_checkpoints_cmd,
        restore_checkpoint_cmd,
        delete_checkpoint_cmd
    )
    
    try:
        project_dir = Path(find_project_dir(project))
        
        if action == "create":
            create_checkpoint_cmd(project_dir, message)
        elif action == "list":
            list_checkpoints_cmd(project_dir)
        elif action == "restore":
            if not checkpoint_id:
                typer.echo("❌ --id required for restore", err=True)
                raise typer.Exit(1)
            restore_checkpoint_cmd(project_dir, checkpoint_id)
        elif action == "delete":
            if not checkpoint_id:
                typer.echo("❌ --id required for delete", err=True)
                raise typer.Exit(1)
            delete_checkpoint_cmd(project_dir, checkpoint_id)
        else:
            typer.echo(f"❌ Unknown action: {action}", err=True)
            typer.echo("Valid actions: create, list, restore, delete", err=True)
            raise typer.Exit(1)
        
    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)
    except IOError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@app.command()
def history(
    action: str = typer.Argument(
        "show",
        help="Action: show (default) or enable"
    ),
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project"
    ),
    limit: int = typer.Option(
        10,
        "--limit",
        "-n",
        help="How many commits to show"
    ),
):
    """Show or enable the novel's version history (one git commit per tick).

    Examples:
        novel history            # last 10 commits
        novel history enable     # turn history on for an existing novel
    """
    from .commands.history import enable_history_cmd, show_history_cmd

    try:
        project_dir = Path(find_project_dir(project))
    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)
    if action == "show":
        show_history_cmd(project_dir, limit)
    elif action == "enable":
        if not enable_history_cmd(project_dir):
            raise typer.Exit(1)
    else:
        typer.echo(f"❌ Unknown action: {action}", err=True)
        typer.echo("Valid actions: show, enable", err=True)
        raise typer.Exit(1)


@app.command()
def recent(
    limit: int = typer.Option(
        10,
        "--limit",
        "-n",
        help="Number of recent projects to show"
    )
):
    """Show recently accessed novel projects.
    
    Lists projects you've worked on recently, ordered by last access time.
    Use this to find project paths with UUIDs.
    
    Example:
        novel recent
        novel recent --limit 5
    """
    try:
        recent_tracker = RecentProjects()
        projects = recent_tracker.get_recent(limit=limit)
        
        if not projects:
            typer.echo("📚 No recent projects found")
            typer.echo("\n💡 Tip: Run 'novel tick' or 'novel run' on a project to track it")
            return
        
        typer.echo(f"📚 Recent Projects (last {len(projects)}):\n")
        
        for i, proj in enumerate(projects, 1):
            path = Path(proj['path'])
            name = proj.get('name', path.name)
            last_accessed = proj.get('last_accessed', 'unknown')
            
            # Load state to get tick count and UUID
            try:
                state = load_project_state(path)
                tick_count = state.get('current_tick', 0)
                tick_info = f"{tick_count} scenes"
                project_id = state.get('project_id', None)
            except:
                tick_info = "?"
                project_id = None
            
            typer.echo(f"  {i}. {name}")
            if project_id:
                typer.echo(f"     UUID: {project_id}")
            typer.echo(f"     Path: {path}")
            typer.echo(f"     Scenes: {tick_info}")
            typer.echo(f"     Last accessed: {last_accessed[:19]}")  # Trim milliseconds
            typer.echo()
        
        typer.echo("💡 Tip: Use 'novel resume' or 'novel resume --uuid <UUID>'")
        
    except Exception as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@app.command()
def resume(
    n: int = typer.Option(
        1,
        "--n",
        "-n",
        help="Number of ticks to run"
    ),
    uuid: Optional[str] = typer.Option(
        None,
        "--uuid",
        "-u",
        help="Resume project by UUID (e.g., 'f9f163a7')"
    )
):
    """Resume working on a recent project.
    
    Automatically finds and continues your most recently accessed project,
    or a specific project by UUID.
    
    Example:
        novel resume                    # Run 1 tick on most recent project
        novel resume --n 5              # Run 5 ticks on most recent project
        novel resume --uuid f9f163a7    # Resume specific project by UUID
    """
    try:
        recent_tracker = RecentProjects()
        
        # If UUID specified, find project by UUID
        if uuid:
            projects = recent_tracker.get_recent()
            matching_project = None
            
            for proj in projects:
                path = Path(proj['path'])
                # Check if path ends with UUID or state.json contains UUID
                if uuid in str(path):
                    matching_project = proj['path']
                    break
                # Also check state.json for project_id
                try:
                    state = load_project_state(path)
                    if state.get('project_id') == uuid:
                        matching_project = proj['path']
                        break
                except:
                    continue
            
            if not matching_project:
                typer.echo(f"❌ No recent project found with UUID: {uuid}")
                typer.echo("\n💡 Tip: Use 'novel recent' to see available projects")
                raise typer.Exit(1)
            
            recent_path = matching_project
        else:
            # Use most recent project
            recent_path = recent_tracker.get_most_recent()
            
            if not recent_path:
                typer.echo("❌ No recent projects found")
                typer.echo("\n💡 Tip: Create a project with 'novel new <name>'")
                raise typer.Exit(1)
        
        # Load project info
        state = load_project_state(Path(recent_path))
        project_name = state.get('novel_name', Path(recent_path).name)
        project_id = state.get('project_id', 'unknown')
        current_tick = state.get('current_tick', 0)
        
        typer.echo(f"📖 Resuming: {project_name}")
        typer.echo(f"   Path: {recent_path}")
        typer.echo(f"   Current progress: {current_tick} scenes")
        typer.echo()
        
        # Run the ticks using the run command logic
        if n == 1:
            # Use tick command for single tick
            from pathlib import Path as P
            tick(project=str(recent_path))
        else:
            # Use run command for multiple ticks
            run(n=n, project=str(recent_path))
        
    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)
    except Exception as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


@app.command()
def titles(
    project: Optional[str] = typer.Option(
        None,
        "--project",
        "-p",
        help="Path to novel project (default: current directory)",
    ),
    count: int = typer.Option(
        10,
        "--count",
        "-n",
        help="Number of title suggestions to generate",
    ),
    output: Optional[str] = typer.Option(
        None,
        "--output",
        "-o",
        help="Output file for suggestions (default: print to console only)",
    ),
):
    """Generate title suggestions for the story.
    
    Uses the LLM to suggest compelling titles based on the story's
    foundation, themes, characters, and content.
    
    Examples:
        novel titles
        novel titles --count 15
        novel titles --output title_ideas.txt
    """
    from .commands.titles import generate_titles
    
    try:
        project_dir = Path(find_project_dir(project))
        output_path = Path(output) if output else None
        
        generate_titles(project_dir, count=count, output_file=output_path)
        
    except ValueError as e:
        typer.echo(f"❌ Error: {e}", err=True)
        raise typer.Exit(1)


def main():
    """Entry point for CLI."""
    app()


if __name__ == "__main__":
    main()
