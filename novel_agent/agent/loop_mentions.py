"""Count how often the story comes back to each open question.

The tick-10-to-15 goal promotion picks the protagonist's most-mentioned open
question as the story's goal, but until 2026-12-13 nothing ever counted a
mention, so ``scenes_mentioned`` stayed 0 and the promotion never fired (in
any novel). This module is the count.

A scene mentions an open question when either:

- the scene's summary is about it: the cosine similarity of the two
  embeddings is at least ``scene_threshold``; or
- the scene opens a new question that restates it: the new question's
  similarity to the old one is at least ``restate_threshold``. The fact
  extractor words the same question afresh in scene after scene ("What exact
  contents of the notebook...", "What additional meaning in the notebook..."),
  and the restating counts toward the question already asked.

The thresholds were set on the 2026-12-12 release rehearsal (gpt-5.4-mini):
at 0.5 and 0.7 the plot-first run (R1) would promote "What exact contents of
Livia's notebook will prove useful..." at tick 10 with 7 mentions, and the
reactive run (R2), whose questions changed every few scenes, would promote
nothing. Lower thresholds made both runs promote a different, narrower
question each time they were moved.

Pure logic: the embedding function is passed in, so tests use a fake one.
"""

from typing import Callable, Dict, List, Optional, Sequence

Embed = Callable[[List[str]], List[Sequence[float]]]


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


def scene_mentions(scene_summary: str, older: List[dict], new: List[dict],
                   embed: Embed, scene_threshold: float = 0.5,
                   restate_threshold: float = 0.7) -> Dict[str, str]:
    """Which older open questions this scene mentions, and why.

    ``older`` are the questions open before this scene, ``new`` the ones it
    opened; each is a dict with ``id`` and ``description``. Returns
    ``{loop_id: "scene" | "restated"}``. A question the scene itself opened
    is never counted as mentioned by it.
    """
    older = [q for q in older if (q.get("description") or "").strip()]
    if not older:
        return {}
    texts = [q["description"] for q in older]
    new_texts = [q["description"] for q in new if (q.get("description") or "").strip()]
    summary = (scene_summary or "").strip()
    vectors = embed(texts + new_texts + ([summary] if summary else []))
    old_v = vectors[:len(texts)]
    new_v = vectors[len(texts):len(texts) + len(new_texts)]
    summary_v = vectors[-1] if summary else None
    found: Dict[str, str] = {}
    for q, v in zip(older, old_v):
        if summary_v is not None and _cosine(v, summary_v) >= scene_threshold:
            found[q["id"]] = "scene"
        elif any(_cosine(v, n) >= restate_threshold for n in new_v):
            found[q["id"]] = "restated"
    return found


def default_embed() -> Optional[Embed]:
    """The embedding the vector store uses (ChromaDB's default model), or
    None when it cannot load, in which case nothing is counted."""
    try:
        from chromadb.utils import embedding_functions
        ef = embedding_functions.DefaultEmbeddingFunction()
        return lambda texts: [list(map(float, v)) for v in ef(texts)]
    except Exception:
        return None
