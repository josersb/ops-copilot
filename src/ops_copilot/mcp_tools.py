"""Adapt MCP tool definitions to LangChain tools the graph can bind."""

from __future__ import annotations

import json
from types import GenericAlias
from typing import Any, Literal

from langchain_core.tools import BaseTool, StructuredTool
from mcp.client import Client
from pydantic import BaseModel, Field, create_model

_JSON_TYPES: dict[str, Any] = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
}


def _annotation(spec: dict[str, Any]) -> Any:
    enum = spec.get("enum")
    if isinstance(enum, list) and enum:
        return Literal[tuple(enum)]
    kind = spec.get("type")
    if isinstance(kind, str) and kind == "array":
        items = spec.get("items")
        item_type = _annotation(items if isinstance(items, dict) else {"type": "string"})
        return GenericAlias(list, item_type)
    if isinstance(kind, str) and kind in _JSON_TYPES:
        return _JSON_TYPES[kind]
    return str


def args_model(name: str, schema: dict[str, Any]) -> type[BaseModel]:
    """Build a pydantic model from an MCP input schema (objects of scalars/arrays)."""
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        return create_model(f"{name}_args")
    required = set(schema.get("required") or ())
    fields: dict[str, Any] = {}
    for field_name, raw in properties.items():
        spec = raw if isinstance(raw, dict) else {}
        annotation = _annotation(spec)
        if field_name in required:
            fields[field_name] = (annotation, Field(..., description=spec.get("description")))
        else:
            default = spec.get("default")
            optional = annotation | None if default is None else annotation
            fields[field_name] = (optional, Field(default, description=spec.get("description")))
    return create_model(f"{name}_args", **fields)


def _text(result: Any) -> str:
    parts = []
    for block in getattr(result, "content", ()) or ():
        text = getattr(block, "text", None)
        if isinstance(text, str):
            parts.append(text)
    return "\n".join(parts)


def payload(result: Any) -> str:
    """Normalize an MCP call result into a JSON string for the graph."""
    if getattr(result, "is_error", False):
        return json.dumps(
            {
                "ok": False,
                "error": {"code": "tool_error", "message": _text(result) or "tool failed"},
            }
        )
    structured = getattr(result, "structured_content", None)
    if isinstance(structured, dict):
        if set(structured) == {"result"}:
            structured = structured["result"]
        return json.dumps(structured)
    text = _text(result)
    if not text:
        return json.dumps({"ok": True})
    try:
        json.loads(text)
    except json.JSONDecodeError:
        return json.dumps({"text": text})
    return text


def _tool_from_spec(client: Client, spec: Any) -> BaseTool:
    schema = spec.input_schema if isinstance(spec.input_schema, dict) else {"type": "object"}
    model = args_model(spec.name, schema)

    async def invoke(**kwargs: Any) -> str:
        arguments = {key: value for key, value in kwargs.items() if value is not None}
        result = await client.call_tool(spec.name, arguments)
        return payload(result)

    return StructuredTool.from_function(
        coroutine=invoke,
        name=spec.name,
        description=spec.description or spec.name,
        args_schema=model,
    )


async def load_tools(client: Client) -> list[BaseTool]:
    """List the server tools and wrap each one as a LangChain tool."""
    listing = await client.list_tools()
    return [_tool_from_spec(client, spec) for spec in listing.tools]
