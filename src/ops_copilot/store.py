"""SQLite + sqlite-vec index for the runbook corpus."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import sqlite_vec

from .corpus import Chunk


@dataclass(frozen=True)
class Hit:
    """One retrieval result with a stable citation id."""

    citation: str
    source: str
    heading: str
    snippet: str
    score: float


def connect(index_db: Path, readonly: bool = False) -> sqlite3.Connection:
    """Open an index connection with sqlite-vec loaded."""
    if readonly:
        db = sqlite3.connect(f"file:{index_db}?mode=ro", uri=True)
    else:
        db = sqlite3.connect(index_db)
    db.enable_load_extension(True)
    sqlite_vec.load(db)
    db.enable_load_extension(False)
    return db


def build_index(
    chunks: Sequence[Chunk],
    embeddings: Sequence[Sequence[float]],
    index_db: Path,
    *,
    embedding_model: str,
) -> int:
    """Create the index from scratch. Returns the number of chunks stored."""
    if not chunks:
        raise ValueError("cannot build an index without chunks")
    if len(chunks) != len(embeddings):
        raise ValueError("chunks and embeddings must have the same length")
    dim = len(embeddings[0])
    if dim <= 0:
        raise ValueError("embeddings must be non-empty")
    if any(len(vector) != dim for vector in embeddings):
        raise ValueError("all embeddings must share the same dimension")

    index_db.parent.mkdir(parents=True, exist_ok=True)
    index_db.unlink(missing_ok=True)

    db = connect(index_db)
    try:
        db.executescript(
            """
            create table meta(key text primary key, value text not null);
            create table chunks(
                id integer primary key,
                source text not null,
                heading text not null,
                body text not null,
                ordinal integer not null
            );
            """
        )
        db.execute(
            f"create virtual table vec_chunks using vec0("
            f"embedding float[{dim}] distance_metric=cosine)"
        )
        for chunk_id, (chunk, vector) in enumerate(zip(chunks, embeddings, strict=True), start=1):
            db.execute(
                "insert into chunks(id, source, heading, body, ordinal) values (?, ?, ?, ?, ?)",
                (chunk_id, chunk.source, chunk.heading, chunk.body, chunk.ordinal),
            )
            db.execute(
                "insert into vec_chunks(rowid, embedding) values (?, ?)",
                (chunk_id, json.dumps(list(vector))),
            )
        meta = {
            "embedding_model": embedding_model,
            "dim": str(dim),
            "chunks": str(len(chunks)),
        }
        db.executemany("insert into meta(key, value) values (?, ?)", meta.items())
        db.commit()
    finally:
        db.close()
    return len(chunks)


def search(
    index_db: Path,
    query_embedding: Sequence[float],
    k: int = 4,
) -> list[Hit]:
    """Return the top ``k`` chunks by cosine distance, de-duplicated by citation."""
    if k <= 0:
        raise ValueError("k must be positive")
    db = connect(index_db, readonly=True)
    try:
        rows = db.execute(
            f"""
            with knn as (
                select rowid, distance from vec_chunks
                where embedding match ? and k = {int(k)}
            )
            select c.source, c.heading, c.body, knn.distance
            from knn join chunks c on c.id = knn.rowid
            order by knn.distance
            """,
            (json.dumps(list(query_embedding)),),
        ).fetchall()
    finally:
        db.close()

    best: dict[str, Hit] = {}
    for source, heading, body, distance in rows:
        citation = f"{source}#{heading}"
        hit = Hit(
            citation=citation,
            source=source,
            heading=heading,
            snippet=body[:400].strip(),
            score=round(1.0 - float(distance), 6),
        )
        if citation not in best or hit.score > best[citation].score:
            best[citation] = hit
    return sorted(best.values(), key=lambda item: item.score, reverse=True)[:k]


def index_stats(index_db: Path) -> dict[str, str]:
    """Read the metadata written at build time."""
    db = connect(index_db, readonly=True)
    try:
        return dict(db.execute("select key, value from meta").fetchall())
    finally:
        db.close()
