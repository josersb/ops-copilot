"""Read-only access to the demo asset inventory."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

ASSET_ID = re.compile(r"^[A-Z]{2,4}-\d{1,3}$")

ASSETS: tuple[dict[str, str], ...] = (
    {
        "id": "TV-10",
        "kind": "screen",
        "decoder": "DTV1",
        "zone": "Bar",
        "status": "online",
        "owner": "AV operations",
    },
    {
        "id": "TV-11",
        "kind": "screen",
        "decoder": "DTV1",
        "zone": "Bar",
        "status": "online",
        "owner": "AV operations",
    },
    {
        "id": "TV-12",
        "kind": "screen",
        "decoder": "DTV2",
        "zone": "Terrace",
        "status": "degraded",
        "owner": "AV operations",
    },
    {
        "id": "TV-13",
        "kind": "screen",
        "decoder": "DTV4",
        "zone": "VIP",
        "status": "offline",
        "owner": "AV operations",
    },
    {
        "id": "TV-14",
        "kind": "screen",
        "decoder": "DTV4",
        "zone": "VIP",
        "status": "offline",
        "owner": "AV operations",
    },
    {
        "id": "TV-15",
        "kind": "screen",
        "decoder": "DTV4",
        "zone": "VIP",
        "status": "maintenance",
        "owner": "AV operations",
    },
    {
        "id": "TV-16",
        "kind": "screen",
        "decoder": "DTV3",
        "zone": "Terrace",
        "status": "online",
        "owner": "AV operations",
    },
    {
        "id": "TV-17",
        "kind": "screen",
        "decoder": "DTV3",
        "zone": "Terrace",
        "status": "online",
        "owner": "AV operations",
    },
)


def seed_inventory(path: Path) -> int:
    """Create the demo inventory if it does not exist. Returns the asset count."""
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    try:
        db.executescript(
            """
            create table if not exists assets(
                id text primary key,
                kind text not null,
                decoder text not null,
                zone text not null,
                status text not null,
                owner text not null
            );
            create table if not exists incidents(
                id integer primary key autoincrement,
                asset_id text not null references assets(id),
                severity text not null,
                title text not null,
                summary text not null,
                created_at text not null
            );
            """
        )
        existing = db.execute("select count(*) from assets").fetchone()[0]
        if existing == 0:
            db.executemany(
                "insert into assets(id, kind, decoder, zone, status, owner) "
                "values (:id, :kind, :decoder, :zone, :status, :owner)",
                ASSETS,
            )
        db.commit()
        return int(db.execute("select count(*) from assets").fetchone()[0])
    finally:
        db.close()


def connect_readonly(path: Path) -> sqlite3.Connection:
    """Open the inventory so that an accidental write fails at the engine level."""
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    db.execute("pragma query_only = on")
    return db


def get_asset(path: Path, asset_id: str) -> dict[str, str] | None:
    """Look up one asset by id. Returns ``None`` when the id is not in the inventory."""
    normalized = asset_id.strip().upper()
    if not ASSET_ID.match(normalized):
        return None
    db = connect_readonly(path)
    try:
        row = db.execute(
            "select id, kind, decoder, zone, status, owner from assets where id = ?",
            (normalized,),
        ).fetchone()
    finally:
        db.close()
    if row is None:
        return None
    keys = ("id", "kind", "decoder", "zone", "status", "owner")
    return dict(zip(keys, row, strict=True))
