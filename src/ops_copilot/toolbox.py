"""The three tools, shared by the MCP server, the agent and the tests."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import actions, corpus, inventory, store
from .config import Settings
from .embeddings import Embedder

MAX_K = 8


@dataclass(frozen=True)
class Toolbox:
    """Tool implementations plus everything they need, injected explicitly."""

    settings: Settings
    embedder: Embedder

    def search_runbook(self, query: str, k: int = 4) -> dict[str, Any]:
        query = query.strip()
        if not query:
            return {"ok": False, "error": {"code": "empty_query", "message": "query is empty"}}
        limit = max(1, min(int(k), MAX_K))
        try:
            hits = store.search(self.settings.index_db, self.embedder.embed_query(query), limit)
        except (sqlite3.Error, FileNotFoundError):
            return {
                "ok": False,
                "error": {
                    "code": "index_missing",
                    "message": "the runbook index is not built; run `ops-copilot init`",
                },
            }
        citations = [
            {
                "id": hit.citation,
                "source": hit.source,
                "heading": hit.heading,
                "snippet": hit.snippet,
                "score": hit.score,
            }
            for hit in hits
        ]
        return {"ok": True, "query": query, "count": len(citations), "citations": citations}

    def get_asset(self, asset_id: str) -> dict[str, Any]:
        try:
            asset = inventory.get_asset(self.settings.inventory_db, asset_id)
        except sqlite3.Error:
            return {
                "ok": False,
                "error": {
                    "code": "inventory_missing",
                    "message": "the inventory database is not seeded; run `ops-copilot init`",
                },
            }
        if asset is None:
            return {
                "ok": False,
                "error": {
                    "code": "asset_not_found",
                    "message": f"asset {asset_id!r} is not in the inventory",
                },
            }
        return {"ok": True, "asset": asset}

    def propose_incident(
        self,
        asset_id: str,
        title: str,
        severity: str,
        summary: str,
    ) -> dict[str, Any]:
        return actions.propose_incident(
            self.settings.actions_db,
            self.settings.inventory_db,
            asset_id=asset_id,
            title=title,
            severity=severity,
            summary=summary,
        )


def initialize(settings: Settings, embedder: Embedder, root: Path | None = None) -> dict[str, Any]:
    """Seed the demo databases and build the vector index."""
    docs_root = (root or settings.docs_dir.parent).resolve()
    assets = inventory.seed_inventory(settings.inventory_db)
    actions.seed_actions_db(settings.actions_db)
    chunks = corpus.load_corpus(settings.docs_dir, docs_root)
    vectors = embedder.embed_texts([chunk.embedding_text for chunk in chunks])
    indexed = store.build_index(
        chunks,
        vectors,
        settings.index_db,
        embedding_model=settings.embedding_model,
    )
    return {
        "assets": assets,
        "chunks": indexed,
        "dim": embedder.dim,
        "index_db": str(settings.index_db),
    }
