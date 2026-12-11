from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from ops_copilot import inventory


def test_seed_is_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "inventory.db"
    assert inventory.seed_inventory(path) == 8
    assert inventory.seed_inventory(path) == 8


def test_get_asset_reads_the_seeded_row(tmp_path: Path) -> None:
    path = tmp_path / "inventory.db"
    inventory.seed_inventory(path)
    asset = inventory.get_asset(path, " tv-14 ")
    assert asset is not None
    assert asset["id"] == "TV-14"
    assert asset["status"] == "offline"
    assert asset["decoder"] == "DTV4"


def test_unknown_and_invalid_ids_return_none(tmp_path: Path) -> None:
    path = tmp_path / "inventory.db"
    inventory.seed_inventory(path)
    assert inventory.get_asset(path, "TV-99") is None
    assert inventory.get_asset(path, "'; drop table assets; --") is None


def test_read_only_connection_rejects_writes(tmp_path: Path) -> None:
    path = tmp_path / "inventory.db"
    inventory.seed_inventory(path)
    db = inventory.connect_readonly(path)
    try:
        with pytest.raises(sqlite3.OperationalError):
            db.execute("update assets set status = 'online' where id = 'TV-14'")
    finally:
        db.close()
