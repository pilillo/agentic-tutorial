"""A deliberately tiny vector store: SQLite + brute-force cosine similarity.

Good enough for a few thousand items. In production swap it for pgvector,
LanceDB, Qdrant, Chroma, ... - the agent code doesn't change.
"""

import json
import math
import re
import sqlite3
import zlib
from dataclasses import dataclass, field
from types import SimpleNamespace


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


@dataclass
class Hit:
    id: int
    text: str
    score: float
    meta: dict = field(default_factory=dict)


class VectorStore:
    """Items live in namespaces (one per user, or one per document collection)."""

    def __init__(self, embedder, path: str = ":memory:"):
        self.embedder = embedder
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, namespace TEXT, text TEXT,"
            " meta TEXT, vector TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP)"
        )

    async def add(self, namespace: str, texts: list[str], metas: list[dict] | None = None) -> None:
        vectors = (await self.embedder.embed_documents(texts)).embeddings
        metas = metas or [{} for _ in texts]
        self.db.executemany(
            "INSERT INTO items (namespace, text, meta, vector) VALUES (?, ?, ?, ?)",
            [(namespace, t, json.dumps(m), json.dumps(list(v))) for t, m, v in zip(texts, metas, vectors)],
        )
        self.db.commit()

    async def search(self, namespace: str, query: str, k: int = 3, min_score: float = 0.0) -> list[Hit]:
        q = (await self.embedder.embed_query(query)).embeddings[0]
        hits = [
            Hit(id, text, cosine(q, json.loads(vec)), json.loads(meta))
            for id, text, meta, vec in self.db.execute(
                "SELECT id, text, meta, vector FROM items WHERE namespace = ?", (namespace,)
            )
        ]
        hits = [h for h in hits if h.score >= min_score]
        return sorted(hits, key=lambda h: h.score, reverse=True)[:k]

    def all(self, namespace: str) -> list[Hit]:
        rows = self.db.execute("SELECT id, text, meta FROM items WHERE namespace = ? ORDER BY id", (namespace,))
        return [Hit(id, text, 1.0, json.loads(meta)) for id, text, meta in rows]

    def delete_namespace(self, namespace: str) -> None:
        self.db.execute("DELETE FROM items WHERE namespace = ?", (namespace,))
        self.db.commit()


class KeywordEmbedder:
    """Offline stand-in for a real embedding model: hashed bag of words.

    It only matches shared words (no synonyms), but it is deterministic, so
    tests and MODEL=test runs still retrieve sensible results.
    """

    dims = 512

    def _embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dims
        for word in re.findall(r"[a-z0-9]+", text.lower()):
            word = word[:-1] if len(word) > 3 and word.endswith("s") else word  # crude plural folding
            vec[zlib.crc32(word.encode()) % self.dims] += 1.0
        return vec

    async def embed_documents(self, texts: list[str]):
        return SimpleNamespace(embeddings=[self._embed(t) for t in texts])

    async def embed_query(self, text: str):
        return SimpleNamespace(embeddings=[self._embed(text)])
