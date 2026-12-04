"""Fact extraction from scene prose for dynamic entity updates."""

import json
import logging
from typing import Dict, Any, List, Optional

from .prompts import format_fact_extraction_prompt, loop_creation_rules
from .consequences import status_change_rules
from .llm_budget import generate_json, reasoning_headroom

logger = logging.getLogger(__name__)


class FactExtractor:
    """Extracts structured facts from scene prose using LLM."""
    
    def __init__(self, llm_interface, memory_manager, config):
        """Initialize fact extractor.
        
        Args:
            llm_interface: LLM interface for text generation
            memory_manager: Memory manager for accessing entities
            config: Configuration object
        """
        self.llm = llm_interface
        self.memory = memory_manager
        self.config = config
    
    def extract_facts(self, scene_text: str, scene_context: dict) -> dict:
        """Extract structured facts from scene prose.
        
        Args:
            scene_text: The generated scene prose
            scene_context: Context used to write the scene (POV character, location, etc.)
        
        Returns:
            Dictionary with extracted facts:
            {
                "character_updates": [...],
                "location_updates": [...],
                "open_loops_created": [...],
                "open_loops_resolved": [...],
                "relationship_changes": [...]
            }
        """
        try:
            # Build extraction prompt
            prompt = self._build_extraction_prompt(scene_text, scene_context)
            
            # The answer's budget plus room for a reasoning model's thinking;
            # a reply cut off anyway is retried once at double (llm_budget.py).
            max_tokens = self.config.get('llm.extractor_max_tokens', 2000) + reasoning_headroom(self.config)

            # Call LLM
            logger.info("Extracting facts from scene prose...")
            response = generate_json(self.llm, prompt, max_tokens, "fact extraction")

            # A provider can return None (e.g. an empty/filtered completion);
            # degrade cleanly instead of letting a TypeError drive control flow.
            if response is None:
                logger.warning(
                    "Fact extraction got a null LLM response; "
                    "continuing without dynamic entity updates."
                )
                return self._empty_facts()

            # Parse response
            facts = self._parse_extraction_response(response)
            
            logger.info(f"Extracted facts: {len(facts.get('character_updates', []))} character updates, "
                       f"{len(facts.get('location_updates', []))} location updates, "
                       f"{len(facts.get('open_loops_created', []))} loops created, "
                       f"{len(facts.get('open_loops_resolved', []))} loops resolved")
            
            return facts
            
        except Exception as e:
            message = str(e)
            lower_msg = message.lower()
            if "timed out" in lower_msg:
                logger.error(
                    "Fact extraction timed out or was too slow; "
                    "continuing without dynamic entity updates. Details: %s",
                    message,
                )
            else:
                logger.error(
                    "Fact extraction failed; continuing without dynamic entity updates. "
                    "Details: %s",
                    message,
                )
            # Return empty facts on error
            return self._empty_facts()
    
    def _build_extraction_prompt(self, scene_text: str, scene_context: dict) -> str:
        """Build prompt for fact extraction.
        
        Args:
            scene_text: Scene prose
            scene_context: Scene context
        
        Returns:
            Formatted prompt string
        """
        # Get POV character and location IDs
        pov_character_id = scene_context.get('pov_character_id', 'Unknown')
        location_id = scene_context.get('location_id', 'Unknown')
        
        # Format existing open loops
        existing_open_loops = self._format_open_loops()
        
        # Build context dict for prompt
        prompt_context = {
            'scene_text': scene_text,
            'pov_character_id': pov_character_id,
            'location_id': location_id,
            'existing_open_loops': existing_open_loops,
            # What qualifies as an open loop (Phase 3, loop-aging Slice L2a).
            # Empty string when coherence.loop_scene_local_filter is off, which
            # restores the pre-L2a prompt byte for byte.
            'loop_creation_rules': loop_creation_rules(self.config),
            # Every character and location with its exact id, so an update
            # (or a death) of anyone besides the POV need not guess an id.
            'entity_roster': self._entity_roster(),
            # Deaths and destruction (agent/consequences.py); "" when
            # coherence.entity_status is off.
            'status_change_rules': status_change_rules(self.config),
        }
        
        return format_fact_extraction_prompt(prompt_context)
    
    def _entity_roster(self) -> str:
        """Characters and locations with exact ids, or "" (never raises)."""
        try:
            from .story_context import cast_roster, location_roster
            parts = []
            cast = cast_roster(self.memory)
            if cast:
                parts.append("Characters:\n" + cast)
            places = location_roster(self.memory)
            if places:
                parts.append("Locations:\n" + places)
            return ("\n".join(parts) + "\n") if parts else ""
        except Exception:
            return ""

    def _format_open_loops(self) -> str:
        """Format existing open loops for context.
        
        Returns:
            Formatted string of current open loops
        """
        try:
            loops = self.memory.get_open_loops(status="open")
            
            if not loops:
                return "No open loops currently."
            
            lines = []
            for loop in loops:
                lines.append(f"- **{loop.id}**: {loop.description} (importance: {loop.importance})")
            
            return "\n".join(lines)
            
        except Exception as e:
            logger.warning(f"Error formatting open loops: {e}")
            return "Unable to load open loops."
    
    def _parse_extraction_response(self, response: str) -> dict:
        """Parse LLM response into structured fact data.
        
        Args:
            response: Raw LLM response
        
        Returns:
            Structured facts dictionary
        """
        try:
            # Clean response - remove markdown code blocks if present
            cleaned = response.strip()
            if cleaned.startswith('```json'):
                cleaned = cleaned[7:]  # Remove ```json
            if cleaned.startswith('```'):
                cleaned = cleaned[3:]  # Remove ```
            if cleaned.endswith('```'):
                cleaned = cleaned[:-3]  # Remove trailing ```
            cleaned = cleaned.strip()
            
            # Parse JSON
            facts = json.loads(cleaned)
            
            # Validate and normalize structure. "or []" (not a .get default):
            # a key present with an explicit JSON null would otherwise pass
            # None downstream, where len() raises TypeError.
            parsed = {
                "character_updates": facts.get("character_updates") or [],
                "location_updates": facts.get("location_updates") or [],
                "open_loops_created": facts.get("open_loops_created") or [],
                "open_loops_resolved": facts.get("open_loops_resolved") or [],
                "relationship_changes": facts.get("relationship_changes") or []
            }
            # Proposed deaths/destruction (agent/consequences.py). Present only
            # when claimed, so a scene with none parses exactly as before.
            if facts.get("status_changes"):
                parsed["status_changes"] = facts["status_changes"]
            return parsed
            
        except json.JSONDecodeError as e:
            logger.error(f"JSON parsing error: {e}")
            logger.error(f"Response was: {response[:500]}...")
            raise
    
    def _empty_facts(self) -> dict:
        """Return empty facts structure.
        
        Returns:
            Empty facts dictionary
        """
        return {
            "character_updates": [],
            "location_updates": [],
            "open_loops_created": [],
            "open_loops_resolved": [],
            "relationship_changes": []
        }
