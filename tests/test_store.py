from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from ops_copilot.corpus import Chunk
from ops_copilot.embeddings import HashingEmbedder, normalize
from ops_copilot.store import build_index, connect, index_stats, search


def _chunks() -> list[Chunk]:
    return [
        Chunk(
            source="docs/runbook.md",
            heading="Restart a DTV4 decoder",
            body="Run dtvctl restart DTV4 and wait for the health probe.",
            ordinal=0,
        ),
        Chunk(
            source="docs/assets.md",
            heading="Asset naming",
            body="Screens use TV-n ids and decoders use DTVn ids.",
            ordinal=0,
        ),
    ]


def test_search_ranks_the_matching_heading_first(tmp_path: Path) -> None:
    embedder = HashingEmbedder()
    chunks = _chunks()
    index_db = tmp_path / "index.db"
    build_index(
        chunks,
        embedder.embed_texts([chunk.embedding_text for chunk in chunks]),
        index_db,
        embedding_model="hashing-test",
    )

    hits = search(index_db, embedder.embed_query("restart DTV4 decoder"), k=2)

    assert hits
    assert hits[0].citation == "docs/runbook.md#Restart a DTV4 decoder"
    assert hits[0].score > 0
    assert index_stats(index_db)["chunks"] == "2"


def test_index_is_read_only_for_search_connections(tmp_path: Path) -> None:
    embedder = HashingEmbedder()
    chunks = _chunks()
    index_db = tmp_path / "index.db"
    build_index(
        chunks,
        embedder.embed_texts([chunk.embedding_text for chunk in chunks]),
        index_db,
        embedding_model="hashing-test",
    )
    db = connect(index_db, readonly=True)
    try:
        with pytest.raises(sqlite3.OperationalError):
            db.execute("delete from chunks")
    finally:
        db.close()


def test_build_index_rejects_mismatched_inputs(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        build_index(_chunks(), [[0.1, 0.2]], tmp_path / "x.db", embedding_model="m")
    with pytest.raises(ValueError):
        build_index([], [], tmp_path / "x.db", embedding_model="m")


def test_search_rejects_invalid_k(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        search(tmp_path / "missing.db", [0.0], k=0)


def test_normalize_handles_zero_vectors() -> None:
    assert normalize([0.0, 0.0]) == [0.0, 0.0]
    assert normalize([3.0, 4.0]) == [0.6, 0.8]
