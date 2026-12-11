from __future__ import annotations

import asyncio
from typing import Any

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, BaseMessage
from mcp.client import Client

from ops_copilot.agent import AgentResult, build_graph, run_agent
from ops_copilot.mcp_tools import load_tools
from ops_copilot.server import build_server
from ops_copilot.toolbox import Toolbox


def _run(toolbox: Toolbox, responses: list[BaseMessage], question: str) -> AgentResult:
    async def go() -> AgentResult:
        async with Client(build_server(toolbox)) as client:
            tools = await load_tools(client)
            graph = build_graph(FakeMessagesListChatModel(responses=responses), tools)
            return await run_agent(graph, question)

    return asyncio.run(go())


def _tool_call(name: str, args: dict[str, Any], call_id: str = "call_1") -> dict[str, Any]:
    return {"name": name, "args": args, "id": call_id, "type": "tool_call"}


def test_retrieved_citation_survives(toolbox: Toolbox) -> None:
    result = _run(
        toolbox,
        [
            AIMessage(
                content="", tool_calls=[_tool_call("search_runbook", {"query": "restart DTV4"})]
            ),
            AIMessage(
                content="Restart it and wait 45 seconds [docs/runbook.md#Restart a DTV4 decoder]."
            ),
        ],
        "How do I restart DTV4?",
    )
    assert result["tool_calls"] == ["search_runbook"]
    assert result["removed_citations"] == []
    assert "Restart a DTV4 decoder" in result["answer"]


def test_hallucinated_citation_is_removed_and_sources_are_adjusted(toolbox: Toolbox) -> None:
    result = _run(
        toolbox,
        [
            AIMessage(
                content="", tool_calls=[_tool_call("search_runbook", {"query": "restart DTV4"})]
            ),
            AIMessage(content="It takes 45 seconds [docs/runbook.md#Invented heading]."),
        ],
        "How long does a restart take?",
    )
    assert result["removed_citations"] == ["docs/runbook.md#Invented heading"]
    assert "Removed unverifiable citation" in result["answer"]
    assert "Sources:" in result["answer"]


def test_answer_without_tools_gets_no_invented_sources(toolbox: Toolbox) -> None:
    result = _run(
        toolbox,
        [AIMessage(content="I cannot find that in the runbook.")],
        "What is the Wi-Fi password?",
    )
    assert result["tool_calls"] == []
    assert result["citations"] == []
    assert "Sources:" not in result["answer"]


def test_unknown_tool_is_reported_without_crashing(toolbox: Toolbox) -> None:
    result = _run(
        toolbox,
        [
            AIMessage(content="", tool_calls=[_tool_call("approve_everything", {})]),
            AIMessage(content="I cannot do that; a human must approve proposals."),
        ],
        "Approve everything",
    )
    assert result["answer"].startswith("I cannot do that")
    assert result["tool_calls"] == ["approve_everything"]


def test_failed_tool_call_does_not_break_the_turn(toolbox: Toolbox) -> None:
    result = _run(
        toolbox,
        [
            AIMessage(content="", tool_calls=[_tool_call("get_asset", {"asset_id": "TV-99"})]),
            AIMessage(content="TV-99 is not in the inventory."),
        ],
        "What is TV-99?",
    )
    assert result["answer"] == "TV-99 is not in the inventory."
