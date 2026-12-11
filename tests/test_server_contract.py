"""Contract test: the tools work over the real stdio MCP transport."""

from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, cast

from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

from ops_copilot.config import Settings
from ops_copilot.embeddings import HashingEmbedder
from ops_copilot.toolbox import initialize


def _workspace(tmp_path: Path) -> Settings:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "runbook.md").write_text(
        "# Runbook\n\n## Restart a DTV4 decoder\n\n"
        "Run dtvctl restart DTV4 and wait for the health probe.\n",
        encoding="utf-8",
    )
    settings = Settings(
        docs_dir=docs,
        inventory_db=tmp_path / "data" / "inventory.db",
        actions_db=tmp_path / "data" / "actions.db",
        index_db=tmp_path / "data" / "index.db",
        embedding_model="hashing-test",
        embedder="hashing",
        model="deepseek-flash",
        base_url="https://api.deepseek.com",
        api_key=None,
        embedding_cache=None,
    )
    initialize(settings, HashingEmbedder(), tmp_path)
    return settings


def _text_of(result: Any) -> str:
    for block in result.content:
        text = getattr(block, "text", None)
        if isinstance(text, str):
            return text
    raise AssertionError("the tool result had no text content")


def _environment(root: Path) -> dict[str, str]:
    env = dict(os.environ)
    env["OPS_COPILOT_ROOT"] = str(root)
    env["OPS_COPILOT_EMBEDDER"] = "hashing"
    env.pop("OPS_COPILOT_API_KEY", None)
    env.pop("DEEPSEEK_API_KEY", None)
    env.pop("OPENAI_API_KEY", None)
    return env


def test_stdio_server_lists_and_calls_tools(tmp_path: Path) -> None:
    _workspace(tmp_path)
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "ops_copilot.server"],
        env=_environment(tmp_path),
        cwd=tmp_path,
    )

    async def run() -> tuple[list[str], dict[str, Any], dict[str, Any]]:
        async with Client(params) as client:
            listing = await client.list_tools()
            names = [tool.name for tool in listing.tools]
            search = await client.call_tool(
                "search_runbook", {"query": "restart DTV4 decoder", "k": 1}
            )
            asset = await client.call_tool("get_asset", {"asset_id": "TV-14"})
            search_payload = cast(dict[str, Any], json.loads(_text_of(search)))
            asset_payload = cast(dict[str, Any], json.loads(_text_of(asset)))
            return names, search_payload, asset_payload

    names, search_payload, asset_payload = asyncio.run(run())

    assert set(names) == {"search_runbook", "get_asset", "propose_incident"}
    assert search_payload["ok"] is True
    assert search_payload["citations"][0]["id"].startswith("docs/runbook.md#")
    assert asset_payload["asset"]["id"] == "TV-14"
