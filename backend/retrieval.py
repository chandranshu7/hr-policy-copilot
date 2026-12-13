"""Policy search.

We embed each numbered clause on its own, because a clause covers one topic and so gives a
sharp match. We return the whole section it belongs to, because the LLM needs the context
(tables, exceptions) around it.
"""

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding

POLICY_DIR = Path(__file__).parent.parent / "policies"
EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"


@dataclass(frozen=True)
class Chunk:
    policy_id: str  # "HR-LV-001"
    policy_title: str  # "Leave & Time Off Policy"
    section: str  # "2"
    heading: str  # "Vacation"
    text: str

    def as_text(self) -> str:
        return (
            f"{self.policy_title} ({self.policy_id})\n"
            f"Section {self.section}: {self.heading}\n{self.text}"
        )

    def passages(self) -> list[str]:
        """The clauses ("2.1 ...", "2.2 ..."), each with its heading added for context."""
        clauses = re.split(r"^(?=\d+\.\d+ )", self.text, flags=re.MULTILINE)
        return [f"{self.policy_title}, {self.heading}: {c.strip()}" for c in clauses if c.strip()]


def split_policy(markdown: str) -> list[Chunk]:
    """One chunk per "## N. Heading" section, so tables stay with the rules around them."""
    title = re.search(r"^# .*? — (.+)$", markdown, re.MULTILINE).group(1)
    policy_id = re.search(r"\*\*Policy ID:\*\* (\S+)", markdown).group(1)
    # Splitting on a pattern with 2 groups gives [intro, number, heading, text, number, ...].
    parts = re.split(r"^## (\d+)\. (.+)$", markdown, flags=re.MULTILINE)
    return [
        Chunk(policy_id, title, section, heading, text.strip())
        for section, heading, text in zip(parts[1::3], parts[2::3], parts[3::3])
    ]


@lru_cache
def load_index() -> tuple[TextEmbedding, list[Chunk], np.ndarray]:
    """Load the model and embed every clause. Runs once, then stays in memory.

    Row i of the vectors belongs to owners[i], the section that clause came from.
    """
    # ponytail: in-memory search over ~100 clauses; move to pgvector for many thousands.
    model = TextEmbedding(EMBEDDING_MODEL)
    sections = [
        chunk for path in sorted(POLICY_DIR.glob("*.md")) for chunk in split_policy(path.read_text())
    ]
    passages = [(chunk, passage) for chunk in sections for passage in chunk.passages()]
    owners = [chunk for chunk, _ in passages]
    vectors = np.array(list(model.embed([passage for _, passage in passages])))
    return model, owners, vectors


def search(question: str, top_k: int = 5) -> list[Chunk]:
    """The top_k sections, each ranked by its best-matching clause."""
    model, owners, vectors = load_index()
    question_vector = next(iter(model.query_embed(question)))
    # The vectors have length 1, so the dot product is the cosine similarity.
    scores = vectors @ question_vector
    best_first = [owners[i] for i in np.argsort(scores)[::-1]]
    return list(dict.fromkeys(best_first))[:top_k]  # removes repeats, keeps the order
