"""Token budgets for models that think before they answer (2026-12-04).

A reasoning model (Opus 5.5, gpt-5.x) spends its hidden thinking inside the
same max_tokens as its answer. A budget sized for the answer alone is then cut
off: on 2026-11-08 Opus spent 600-775 tokens thinking on the fact and lore
extractors (limits 2,000 and 1,500), and one scene's lore was lost without a
word, because a reply cut off mid-JSON parsed as "no lore". Per-plan-item
writing calls, sized from one paragraph's words, were cut off 34 times in 73.

Three things here keep that from recurring:

- ``reasoning_headroom``: tokens added on top of an answer-sized budget, from
  ``llm.reasoning_headroom`` (default 1000, above the 775 measured).
- ``generate_with_finish``: one call that also reports why the model stopped,
  where the backend says (the api backend's ``generate_with_meta``); None
  where it does not (the CLI backends).
- ``generate_json``: a JSON-answering call that tells a cut-off reply from a
  malformed one, retries a cut-off once at double the budget (the same budget
  would cut it off again), and prints a warning when the second reply is cut
  off too, so the loss shows in the tick output instead of vanishing.

Pure apart from the one LLM call; never raises on its own account.
"""

import logging
from typing import Optional, Tuple

logger = logging.getLogger(__name__)

DEFAULT_REASONING_HEADROOM = 1000


def reasoning_headroom(config) -> int:
    """Tokens to add to an answer-sized budget for the model's thinking."""
    try:
        value = int(config.get('llm.reasoning_headroom', DEFAULT_REASONING_HEADROOM))
    except (TypeError, ValueError, AttributeError):
        return DEFAULT_REASONING_HEADROOM
    return max(0, value)


def looks_truncated(text) -> bool:
    """True when a response was cut off mid-JSON rather than malformed.

    Scanning from the first brace ignores any preamble or code fence, and
    tracking string state stops a brace inside a description from counting.
    An unterminated string or an unclosed object at the end of the text is a
    response the model was still writing.
    """
    if not text or not isinstance(text, str):
        return False
    start = text.find('{')
    if start == -1:
        return False
    depth = 0
    in_string = False
    escaped = False
    for ch in text[start:]:
        if in_string:
            if escaped:
                escaped = False
            elif ch == '\\':
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == '{':
            depth += 1
        elif ch == '}':
            depth -= 1
    return in_string or depth > 0


def json_cut_off(text, finish_reason) -> bool:
    """True when a JSON reply was cut off by its budget.

    Either the text stops inside the JSON, or the backend says it stopped on
    the length limit and there is no whole JSON object in the text (a model
    that spent the entire budget thinking returns nothing at all).
    """
    if looks_truncated(text):
        return True
    if finish_reason == "length":
        return not (isinstance(text, str) and '{' in text and '}' in text)
    return False


def generate_with_finish(llm, prompt: str, max_tokens: int) -> Tuple[Optional[str], Optional[str]]:
    """One call, with the finish reason where the backend reports it."""
    meta = getattr(llm, "generate_with_meta", None)
    if callable(meta):
        result = meta(prompt, max_tokens=max_tokens)
        # Only a real (text, reason) pair counts; anything else (a test double
        # with no such method configured) falls back to the plain call.
        if (isinstance(result, tuple) and len(result) == 2
                and (result[0] is None or isinstance(result[0], str))):
            return result
    return llm.generate(prompt, max_tokens=max_tokens), None


def generate_json(llm, prompt: str, max_tokens: int, label: str) -> Optional[str]:
    """A JSON-answering call that survives a budget too small for thinking.

    Returns the reply text (possibly still cut off, which the caller's parser
    then degrades on, as before). ``label`` names the step in the messages,
    e.g. "fact extraction".
    """
    text, finish = generate_with_finish(llm, prompt, max_tokens)
    if not json_cut_off(text, finish):
        return text
    retry_budget = max_tokens * 2
    logger.warning("%s reply was cut off at %d tokens (finish=%s); retrying once at %d",
                   label, max_tokens, finish, retry_budget)
    text, finish = generate_with_finish(llm, prompt, retry_budget)
    if json_cut_off(text, finish):
        message = (f"{label} reply was cut off twice (at {max_tokens} and {retry_budget} "
                   f"tokens); this scene's {label} result is incomplete or lost")
        logger.error(message)
        print(f"        ⚠️  {message[0].upper()}{message[1:]}")
    return text
