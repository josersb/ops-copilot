"""Shared fixtures: an isolated workspace built with the offline embedder."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from ops_copilot.config import Settings
from ops_copilot.embeddings import HashingEmbedder
from ops_copilot.toolbox import Toolbox, initialize

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    docs = tmp_path / "docs"
    shutil.copytree(ROOT / "docs", docs)
    resolved = Settings(
        docs_dir=docs,
        inventory_db=tmp_path / "data" / "inventory.db",
        actions_db=tmp_path / "data" / "actions.db",
        index_db=tmp_path / "data" / "index.db",
        embedding_model="hashing-test",
        embedder="hashing",
        model="deepseek-flash",
        base_url="https://api.deepseek.com",
        api_key="test-key",
        embedding_cache=None,
    )
    initialize(resolved, HashingEmbedder(), tmp_path)
    return resolved


@pytest.fixture
def toolbox(settings: Settings) -> Toolbox:
    return Toolbox(settings=settings, embedder=HashingEmbedder())
