from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from ops_copilot import actions, inventory


@pytest.fixture
def dbs(tmp_path: Path) -> tuple[Path, Path]:
    inventory_db = tmp_path / "inventory.db"
    actions_db = tmp_path / "actions.db"
    inventory.seed_inventory(inventory_db)
    actions.seed_actions_db(actions_db)
    return actions_db, inventory_db


def _propose(actions_db: Path, inventory_db: Path, **overrides: str) -> dict[str, object]:
    payload = {
        "asset_id": "TV-14",
        "title": "TV-14 black during service",
        "severity": "high",
        "summary": "TV-14 is black since 21:00 and DTV4 may be down.",
    }
    payload.update(overrides)
    return actions.propose_incident(actions_db, inventory_db, **payload)


def test_proposal_is_stored_without_touching_the_inventory(dbs: tuple[Path, Path]) -> None:
    actions_db, inventory_db = dbs
    result = _propose(actions_db, inventory_db)

    assert result["ok"] is True
    assert result["status"] == "pending_approval"
    assert result["requires_human_approval"] is True
    assert result["proposal_id"] == 1

    db = sqlite3.connect(inventory_db)
    try:
        assert db.execute("select count(*) from incidents").fetchone()[0] == 0
    finally:
        db.close()


def test_invalid_severity_is_refused_with_the_allowed_values(dbs: tuple[Path, Path]) -> None:
    actions_db, inventory_db = dbs
    result = _propose(actions_db, inventory_db, severity="critical")

    assert result["ok"] is False
    error = result["error"]
    assert isinstance(error, dict)
    assert error["code"] == "invalid_severity"
    assert error["allowed"] == ["low", "medium", "high"]


def test_unknown_asset_is_refused(dbs: tuple[Path, Path]) -> None:
    actions_db, inventory_db = dbs
    result = _propose(actions_db, inventory_db, asset_id="TV-99")
    error = result["error"]
    assert isinstance(error, dict)
    assert error["code"] == "asset_not_found"


def test_short_title_is_refused(dbs: tuple[Path, Path]) -> None:
    actions_db, inventory_db = dbs
    result = _propose(actions_db, inventory_db, title="bad")
    error = result["error"]
    assert isinstance(error, dict)
    assert error["code"] == "invalid_title"


def test_duplicate_pending_proposal_is_refused(dbs: tuple[Path, Path]) -> None:
    actions_db, inventory_db = dbs
    assert _propose(actions_db, inventory_db)["ok"] is True
    second = _propose(actions_db, inventory_db)
    error = second["error"]
    assert isinstance(error, dict)
    assert error["code"] == "duplicate_proposal"
    assert error["proposal_id"] == 1


def test_approval_writes_the_incident_exactly_once(dbs: tuple[Path, Path]) -> None:
    actions_db, inventory_db = dbs
    proposal = _propose(actions_db, inventory_db)
    proposal_id = proposal["proposal_id"]
    assert isinstance(proposal_id, int)

    approved = actions.approve_proposal(actions_db, inventory_db, proposal_id)
    assert approved["ok"] is True
    assert approved["status"] == "approved"

    db = sqlite3.connect(inventory_db)
    try:
        rows = db.execute("select asset_id, severity from incidents").fetchall()
    finally:
        db.close()
    assert rows == [("TV-14", "high")]

    again = actions.approve_proposal(actions_db, inventory_db, proposal_id)
    error = again["error"]
    assert isinstance(error, dict)
    assert error["code"] == "already_decided"


def test_approving_a_missing_proposal_is_refused(dbs: tuple[Path, Path]) -> None:
    actions_db, inventory_db = dbs
    result = actions.approve_proposal(actions_db, inventory_db, 42)
    error = result["error"]
    assert isinstance(error, dict)
    assert error["code"] == "proposal_not_found"
