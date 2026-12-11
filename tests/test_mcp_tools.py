from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest
from mcp.client import Client
from pydantic import ValidationError

from ops_copilot.mcp_tools import args_model, load_tools, payload
from ops_copilot.server import build_server
from ops_copilot.toolbox import Toolbox


def test_args_model_honours_required_and_defaults() -> None:
    model = args_model(
        "search_runbook",
        {
            "type": "object",
            "properties": {"query": {"type": "string"}, "k": {"type": "integer", "default": 4}},
            "required": ["query"],
        },
    )
    schema = model.model_json_schema()
    assert schema["required"] == ["query"]
    assert schema["properties"]["k"]["default"] == 4


def test_args_model_maps_enum_to_literal() -> None:
    model = args_model(
        "propose",
        {
            "type": "object",
            "properties": {"severity": {"type": "string", "enum": ["low", "high"]}},
            "required": ["severity"],
        },
    )
    assert model.model_validate({"severity": "low"}).model_dump() == {"severity": "low"}
    with pytest.raises(ValidationError):
        model(severity="critical")


def test_payload_unwraps_the_result_envelope() -> None:
    result = SimpleNamespace(
        is_error=False,
        structured_content={"result": {"ok": True}},
        content=[],
    )
    assert json.loads(payload(result)) == {"ok": True}


def test_payload_parses_text_content() -> None:
    result = SimpleNamespace(
        is_error=False,
        structured_content=None,
        content=[SimpleNamespace(text='{"ok": true}')],
    )
    assert json.loads(payload(result)) == {"ok": True}


def test_payload_keeps_plain_text() -> None:
    result = SimpleNamespace(
        is_error=False,
        structured_content=None,
        content=[SimpleNamespace(text="hello")],
    )
    assert json.loads(payload(result)) == {"text": "hello"}


def test_payload_marks_tool_errors() -> None:
    result = SimpleNamespace(
        is_error=True,
        structured_content=None,
        content=[SimpleNamespace(text="boom")],
    )
    error: dict[str, Any] = json.loads(payload(result))
    assert error["ok"] is False
    assert error["error"]["code"] == "tool_error"


def test_load_tools_builds_langchain_tools(toolbox: Toolbox) -> None:
    async def run() -> list[Any]:
        async with Client(build_server(toolbox)) as client:
            return await load_tools(client)

    tools = asyncio.run(run())
    assert {tool.name for tool in tools} == {"search_runbook", "get_asset", "propose_incident"}
    search = next(tool for tool in tools if tool.name == "search_runbook")
    schema = search.args_schema.model_json_schema()
    assert schema["required"] == ["query"]
