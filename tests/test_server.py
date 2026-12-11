from __future__ import annotations

import asyncio
import json

from mcp.client import Client

from ops_copilot.server import build_server
from ops_copilot.toolbox import Toolbox


def _tools(toolbox: Toolbox) -> list[str]:
    async def run() -> list[str]:
        async with Client(build_server(toolbox)) as client:
            listing = await client.list_tools()
            return [tool.name for tool in listing.tools]

    return asyncio.run(run())


def _call(toolbox: Toolbox, name: str, arguments: dict[str, object]) -> tuple[str, bool]:
    async def run() -> tuple[str, bool]:
        async with Client(build_server(toolbox)) as client:
            result = await client.call_tool(name, arguments)
            text = "\n".join(getattr(block, "text", "") for block in result.content)
            return text, bool(result.is_error)

    return asyncio.run(run())


def test_surface_is_exactly_three_tools_and_no_approval(toolbox: Toolbox) -> None:
    names = set(_tools(toolbox))
    assert names == {"search_runbook", "get_asset", "propose_incident"}
    assert not any("approve" in name or "execute" in name for name in names)


def test_search_runbook_returns_citations(toolbox: Toolbox) -> None:
    text, failed = _call(toolbox, "search_runbook", {"query": "restart DTV4 decoder", "k": 2})
    assert failed is False
    payload = json.loads(text)
    assert payload["ok"] is True
    assert payload["citations"][0]["id"].startswith("docs/runbook.md#")


def test_get_asset_reads_the_inventory(toolbox: Toolbox) -> None:
    text, failed = _call(toolbox, "get_asset", {"asset_id": "tv-14"})
    assert failed is False
    payload = json.loads(text)
    assert payload["asset"]["status"] == "offline"


def test_propose_incident_enforces_the_policy(toolbox: Toolbox) -> None:
    text, failed = _call(
        toolbox,
        "propose_incident",
        {
            "asset_id": "TV-14",
            "title": "TV-14 black during service",
            "severity": "critical",
            "summary": "TV-14 black since 21:00",
        },
    )
    assert failed is False
    payload = json.loads(text)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "invalid_severity"


def test_missing_required_argument_is_a_tool_error(toolbox: Toolbox) -> None:
    _text, failed = _call(toolbox, "get_asset", {})
    assert failed is True
