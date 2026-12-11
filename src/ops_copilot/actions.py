"""Incident proposals behind a guardrail: the agent proposes, a human approves."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from . import inventory

ALLOWED_SEVERITIES = ("low", "medium", "high")
TITLE_MIN_CHARS = 5
TITLE_MAX_CHARS = 80


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def seed_actions_db(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    try:
        db.execute(
            """
            create table if not exists pending_actions(
                id integer primary key autoincrement,
                asset_id text not null,
                title text not null,
                severity text not null,
                summary text not null,
                status text not null,
                created_at text not null,
                approved_at text
            )
            """
        )
        db.commit()
    finally:
        db.close()


def _error(code: str, message: str, **extra: object) -> dict[str, object]:
    return {"ok": False, "error": {"code": code, "message": message, **extra}}


def propose_incident(
    actions_db: Path,
    inventory_db: Path,
    *,
    asset_id: str,
    title: str,
    severity: str,
    summary: str,
) -> dict[str, object]:
    """Validate and store a proposal. Never writes to the inventory."""
    title = title.strip()
    severity = severity.strip().lower()
    summary = summary.strip()

    if severity not in ALLOWED_SEVERITIES:
        return _error(
            "invalid_severity",
            f"severity must be one of {', '.join(ALLOWED_SEVERITIES)}",
            allowed=list(ALLOWED_SEVERITIES),
        )
    if not TITLE_MIN_CHARS <= len(title) <= TITLE_MAX_CHARS:
        return _error(
            "invalid_title",
            f"title must be between {TITLE_MIN_CHARS} and {TITLE_MAX_CHARS} characters",
        )
    if len(summary) < 10:
        return _error("invalid_summary", "summary must be at least 10 characters")

    asset = inventory.get_asset(inventory_db, asset_id)
    if asset is None:
        return _error("asset_not_found", f"asset {asset_id!r} is not in the inventory")

    db = sqlite3.connect(actions_db)
    try:
        duplicate = db.execute(
            "select id from pending_actions where asset_id = ? and title = ? and status = ?",
            (asset["id"], title, "pending_approval"),
        ).fetchone()
        if duplicate is not None:
            return _error(
                "duplicate_proposal",
                f"a pending proposal for {asset['id']} with this title already exists",
                proposal_id=duplicate[0],
            )
        cursor = db.execute(
            "insert into pending_actions(asset_id, title, severity, summary, status, created_at) "
            "values (?, ?, ?, ?, ?, ?)",
            (asset["id"], title, severity, summary, "pending_approval", _now()),
        )
        db.commit()
        proposal_id = int(cursor.lastrowid or 0)
    finally:
        db.close()

    return {
        "ok": True,
        "status": "pending_approval",
        "requires_human_approval": True,
        "proposal_id": proposal_id,
        "asset": asset,
        "severity": severity,
        "title": title,
        "note": (
            "The incident was NOT created. A human must approve the proposal with "
            "`ops-copilot approve <proposal-id>`."
        ),
    }


def list_proposals(actions_db: Path) -> list[dict[str, object]]:
    db = sqlite3.connect(actions_db)
    try:
        rows = db.execute(
            "select id, asset_id, title, severity, summary, status, created_at, approved_at "
            "from pending_actions order by id"
        ).fetchall()
    finally:
        db.close()
    keys = ("id", "asset_id", "title", "severity", "summary", "status", "created_at", "approved_at")
    return [dict(zip(keys, row, strict=True)) for row in rows]


def approve_proposal(actions_db: Path, inventory_db: Path, proposal_id: int) -> dict[str, object]:
    """The human step: write the incident and mark the proposal approved."""
    db = sqlite3.connect(actions_db)
    try:
        row = db.execute(
            "select id, asset_id, title, severity, summary, status "
            "from pending_actions where id = ?",
            (proposal_id,),
        ).fetchone()
        if row is None:
            return _error("proposal_not_found", f"proposal {proposal_id} does not exist")
        if row[5] != "pending_approval":
            return _error("already_decided", f"proposal {proposal_id} is {row[5]}")
        incident_db = sqlite3.connect(inventory_db)
        try:
            cursor = incident_db.execute(
                "insert into incidents(asset_id, severity, title, summary, created_at) "
                "values (?, ?, ?, ?, ?)",
                (row[1], row[3], row[2], row[4], _now()),
            )
            incident_db.commit()
            incident_id = int(cursor.lastrowid or 0)
        except sqlite3.DatabaseError:
            incident_db.rollback()
            raise
        finally:
            incident_db.close()
        db.execute(
            "update pending_actions set status = ?, approved_at = ? where id = ?",
            ("approved", _now(), proposal_id),
        )
        db.commit()
    finally:
        db.close()
    return {
        "ok": True,
        "proposal_id": proposal_id,
        "incident_id": incident_id,
        "status": "approved",
    }
