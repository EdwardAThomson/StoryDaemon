"""Novel project management.

Handles creation and discovery of novel working directories.
"""
import os
import uuid
import yaml
from datetime import datetime
from typing import Optional, Dict, Any, TYPE_CHECKING
from ..utils.file_ops import write_json, write_file, read_json
from ..configs.config import Config

if TYPE_CHECKING:
    from .foundation import StoryFoundation


def create_novel_project(
    name: str,
    base_dir: Optional[str] = None,
    foundation: Optional["StoryFoundation"] = None,
    llm_backend: Optional[str] = None,
    llm_model: Optional[str] = None,
    plot_config: Optional[Dict[str, Any]] = None,
    name_banks: Optional[Dict[str, Any]] = None,
    protagonist_gender: Optional[str] = None,
    protagonist_age: Optional[str] = None,
) -> str:
    """Create a new novel project directory structure.
    
    Args:
        name: Name of the novel
        base_dir: Base directory (default: ~/novels from config)
        foundation: Optional story foundation (genre, premise, etc.)
        llm_backend: Optional LLM backend override to store in project config
        llm_model: Optional LLM model override to store in project config
        plot_config: Optional plot-first mode configuration
        name_banks: Optional names.* overrides (e.g. from --name-bank)
        protagonist_gender: The protagonist's gender (male | female) when the
            foundation does not carry one (e.g. from --protagonist-gender).
            Required one way or the other: creation fails before anything is
            written when neither states it, or when they disagree.
        protagonist_age: The protagonist's age group (young | adult | old),
            on the same terms as the gender (e.g. from --protagonist-age).
        
    Returns:
        Path to created project directory
        
    Raises:
        ValueError: If project already exists
        IOError: If directories cannot be created
    """
    # The protagonist's gender is settled before anything touches the disk:
    # a project that cannot mint its protagonist must fail whole, not leave a
    # half-created directory behind.
    from ..agent.name_hygiene import require_gender
    stated = getattr(foundation, "protagonist_gender", None) if foundation is not None else None
    if protagonist_gender and stated and protagonist_gender.strip().lower() != stated:
        raise ValueError(
            f"The protagonist's gender is given twice and disagrees: "
            f"{protagonist_gender!r} on the command line, {stated!r} in the foundation.")
    protagonist_gender = require_gender(protagonist_gender or stated, "the protagonist")
    if foundation is not None:
        foundation.protagonist_gender = protagonist_gender
    from ..agent.name_hygiene import require_age_group
    stated_age = getattr(foundation, "protagonist_age", None) if foundation is not None else None
    if protagonist_age and stated_age and protagonist_age.strip().lower() != stated_age:
        raise ValueError(
            f"The protagonist's age group is given twice and disagrees: "
            f"{protagonist_age!r} on the command line, {stated_age!r} in the foundation.")
    protagonist_age = require_age_group(protagonist_age or stated_age, "the protagonist")
    if foundation is not None:
        foundation.protagonist_age = protagonist_age

    config = Config()
    
    if base_dir is None:
        base_dir = config.get('paths.novels_dir')
    
    # Expand user path
    base_dir = os.path.expanduser(base_dir)
    
    # Generate unique project ID to prevent overwrites
    project_id = str(uuid.uuid4())[:8]  # Use first 8 chars for readability
    project_dirname = f"{name}_{project_id}"
    project_dir = os.path.join(base_dir, project_dirname)
    
    # This should never happen with UUID, but check anyway
    if os.path.exists(project_dir):
        raise ValueError(f"Project already exists: {project_dir}")
    
    try:
        # Create directory structure
        os.makedirs(os.path.join(project_dir, 'memory', 'characters'), exist_ok=True)
        os.makedirs(os.path.join(project_dir, 'memory', 'locations'), exist_ok=True)
        os.makedirs(os.path.join(project_dir, 'memory', 'scenes'), exist_ok=True)
        os.makedirs(os.path.join(project_dir, 'memory', 'index'), exist_ok=True)
        os.makedirs(os.path.join(project_dir, 'scenes'), exist_ok=True)
        os.makedirs(os.path.join(project_dir, 'plans'), exist_ok=True)
        os.makedirs(os.path.join(project_dir, 'errors'), exist_ok=True)
        
        # Create initial state file
        initial_state = {
            'novel_name': name,
            'project_id': project_id,
            'current_tick': 0,
            'active_character': None,
            'created_at': datetime.now().isoformat(),
            'last_updated': datetime.now().isoformat(),
        }
        
        # Add story foundation if provided
        if foundation:
            initial_state['story_foundation'] = foundation.to_dict()
        
        # Add story goals structure (Phase 7A.2)
        primary_goal = None
        if foundation and foundation.primary_goal:
            # User specified a primary goal in foundation
            primary_goal = {
                'description': foundation.primary_goal,
                'source': 'user_specified',
                'promoted_at_tick': 0
            }
        
        initial_state['story_goals'] = {
            'primary': primary_goal,  # User-specified or auto-promotes during ticks 10-15
            'secondary': [],
            'promotion_candidates': [],
            'promotion_tick': 0 if primary_goal else None
        }
        
        # Settle the name banks before anything is named. The protagonist is
        # minted below and must come from the same bank the ticks will use,
        # not from whatever the genre would have routed to.
        names_config = {
            'use_drawn_banks': config.get('names.use_drawn_banks', True),
            'person_bank': config.get('names.person_bank', 'auto'),
            'place_bank': config.get('names.place_bank', 'auto'),
            'title_bank': config.get('names.title_bank', 'auto'),
            'register': config.get('names.register', 'auto'),
            'real': config.get('names.real') or {},
        }
        for key, value in (name_banks or {}).items():
            if value:
                names_config[key] = value

        # Mint the protagonist now, in Python, before any tick runs. A project
        # used to start castless and rely on the planner to call
        # character.generate unprompted; when planning degraded, eight scenes
        # were written about a protagonist who existed only as a string parsed
        # out of the foundation. See cli/protagonist.py.
        # Unconditional: a project without a protagonist cannot write a scene,
        # and the writer now raises rather than substituting a phantom. With no
        # foundation to read a name from, one is minted.
        _create_protagonist(project_dir, foundation, initial_state, names_config,
                            protagonist_gender, protagonist_age)
        _warn_about_names_in_foundation(project_dir, foundation)

        write_json(os.path.join(project_dir, 'state.json'), initial_state)
        
        # Create initial config. Snapshot the current LLM backend/model settings so
        # that this project keeps using the same defaults even if global config
        # changes later. If explicit overrides are provided (e.g., from the
        # interactive setup wizard), prefer those over the global values.
        novel_config = {
            'llm': {
                'backend': llm_backend or config.get('llm.backend'),
                'codex_bin_path': config.get('llm.codex_bin_path'),
                'model': llm_model or config.get('llm.model'),
                'planner_max_tokens': config.get('llm.planner_max_tokens'),
            },
            'generation': {
                'target_word_count_min': config.get('generation.target_word_count_min'),
                'target_word_count_max': config.get('generation.target_word_count_max'),
                # Write-until-concluded scene loop (Phase 3): word-target sizing
                # replaced the old flat llm.writer_max_tokens ceiling.
                'scene_word_targets': config.get('generation.scene_word_targets'),
                'default_scene_length': config.get('generation.default_scene_length'),
                'scene_max_segments': config.get('generation.scene_max_segments'),
            },
            'names': names_config,
        }
        
        # Add plot-first configuration if provided
        if plot_config:
            novel_config['generation'].update(plot_config)
        
        config_path = os.path.join(project_dir, 'config.yaml')
        with open(config_path, 'w', encoding='utf-8') as f:
            yaml.dump(novel_config, f, default_flow_style=False, sort_keys=False)
        
        # Create README
        readme = f"""# {name}

Generated by StoryDaemon

## Project Structure

- `memory/` - Story memory (characters, locations, scenes)
- `scenes/` - Generated scene markdown files
- `plans/` - Planning JSON files for each tick
- `errors/` - Error logs when ticks fail
- `state.json` - Current story state
- `config.yaml` - Project-specific configuration

## Commands

Run from this directory:

```bash
novel tick              # Generate next scene
novel run --n 5         # Generate 5 scenes
novel summarize         # Compile all scenes
```

Created: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
"""
        write_file(os.path.join(project_dir, 'README.md'), readme)
        
        # Create empty open_loops.json
        write_json(os.path.join(project_dir, 'memory', 'open_loops.json'), {
            'loops': []
        })
        
        # Create empty relationships.json
        write_json(os.path.join(project_dir, 'memory', 'relationships.json'), {
            'relationships': []
        })
        
        # Create counters.json
        write_json(os.path.join(project_dir, 'memory', 'counters.json'), {
            'character': 0,
            'location': 0,
            'scene': 0,
            'open_loop': 0,
            'relationship': 0
        })

        # Version history: the novel is its own git repository from the start
        # (history.git, default True). Never fails project creation.
        if config.get('history.git', True):
            from .. import history
            history.init(project_dir, message="novel created")

        return project_dir
    
    except Exception as e:
        raise IOError(f"Error creating project structure: {e}")


def _create_protagonist(project_dir, foundation, initial_state,
                        names_config: Optional[Dict[str, Any]] = None,
                        protagonist_gender: Optional[str] = None,
                        protagonist_age: Optional[str] = None) -> None:
    """Create the protagonist entity and make it the active character.

    Never silently skipped: a project whose foundation names no protagonist and
    whose genre yields no minted name is a project that cannot write a scene,
    and it should say so at creation rather than eight scenes later.
    """
    from pathlib import Path
    from ..memory.manager import MemoryManager
    from ..tools.name_generator import NameGenerator
    from .protagonist import create_protagonist

    memory = MemoryManager(Path(project_dir))
    data_dir = Path(__file__).resolve().parent.parent / "data" / "names"
    settings = dict(names_config or {})
    generator = NameGenerator(
        data_dir,
        use_drawn_banks=settings.get("use_drawn_banks", True),
        person_bank=settings.get("person_bank"),
        place_bank=settings.get("place_bank"),
        title_bank=settings.get("title_bank"),
        register=settings.get("register"),
        real=settings.get("real") or None,
    ) if data_dir.exists() else None
    char_id = create_protagonist(memory, foundation, generator, gender=protagonist_gender,
                                 age_group=protagonist_age)
    initial_state['active_character'] = char_id


def _warn_about_names_in_foundation(project_dir, foundation) -> None:
    """Say so when the premise, archetype or setting names people.

    Names in a novel come from the generator. A name written into the
    foundation's prose reaches the planner and the writer verbatim and ends up
    in the prose beside the minted cast (one run used a premise's "Yusuf" 128
    times for a character the generator had called Richard Huntington). This
    only warns: the foundation is the author's text and is never rewritten.
    Never raises.
    """
    import logging
    try:
        from ..agent.name_hygiene import foreign_names
        from ..memory.manager import MemoryManager
        from pathlib import Path
        if foundation is None:
            return
        text = " ".join(
            (getattr(foundation, k, "") or "")
            for k in ("premise", "protagonist_archetype", "setting"))
        memory = MemoryManager(Path(project_dir))
        known = [getattr(foundation, "protagonist_name", "") or ""]
        for cid in memory.list_characters():
            c = memory.load_character(cid)
            if c:
                known.append(c.full_name)
        names = foreign_names(text, known)
        if names:
            msg = (
                "The story foundation names people the generator did not mint: "
                + ", ".join(names)
                + ". Names come from the generator; describe people by role in the "
                "premise, archetype and setting, or set protagonist_name for the "
                "protagonist. These names will otherwise reach the prose.")
            logging.getLogger(__name__).warning(msg)
            print(f"⚠️  {msg}")
    except Exception as e:  # a hygiene warning must never stop project creation
        logging.getLogger(__name__).debug("Foundation name check skipped: %s", e)


def find_project_dir(start_dir: Optional[str] = None) -> str:
    """Find novel project directory by looking for state.json.
    
    Searches current directory and parent directories up to 3 levels.
    
    Args:
        start_dir: Directory to start search (default: current dir)
        
    Returns:
        Path to project directory
        
    Raises:
        ValueError: If no project found
    """
    if start_dir is None:
        start_dir = os.getcwd()
    
    start_dir = os.path.abspath(start_dir)
    
    # Check current directory
    if os.path.exists(os.path.join(start_dir, 'state.json')):
        return start_dir
    
    # Check parent directories (up to 3 levels)
    current = start_dir
    for _ in range(3):
        parent = os.path.dirname(current)
        if parent == current:  # Reached root
            break
        
        if os.path.exists(os.path.join(parent, 'state.json')):
            return parent
        
        current = parent
    
    raise ValueError(
        "No novel project found. Run 'novel new <name>' to create one, "
        "or use --project flag to specify path."
    )


def load_project_state(project_dir: str) -> dict:
    """Load project state from state.json.
    
    Args:
        project_dir: Path to project directory
        
    Returns:
        State dictionary
        
    Raises:
        FileNotFoundError: If state.json doesn't exist
        ValueError: If state.json is invalid
    """
    state_path = os.path.join(project_dir, 'state.json')
    return read_json(state_path)


def save_project_state(project_dir: str, state: dict):
    """Save project state to state.json.
    
    Args:
        project_dir: Path to project directory
        state: State dictionary to save
        
    Raises:
        IOError: If state cannot be saved
    """
    state['last_updated'] = datetime.now().isoformat()
    state_path = os.path.join(project_dir, 'state.json')
    write_json(state_path, state)


def get_project_config(project_dir: str) -> Config:
    """Load project-specific configuration.
    
    Args:
        project_dir: Path to project directory
        
    Returns:
        Config object with project settings
    """
    config_path = os.path.join(project_dir, 'config.yaml')
    return Config(config_path if os.path.exists(config_path) else None)
