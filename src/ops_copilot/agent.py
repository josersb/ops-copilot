"""LangGraph agent: assistant -> tools -> finalize, with citation enforcement."""

from __future__ import annotations

import json
import operator
import re
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.tools import BaseTool
from langgraph.graph import END, START, StateGraph

from .config import Settings
from .mcp_tools import load_tools

SYSTEM_PROMPT = """You are an operations copilot for a demo audiovisual venue.

You have three tools:
- search_runbook: retrieve passages from the runbook and policy documents.
- get_asset: read one asset's live status, zone, decoder and owner.
- propose_incident: record an incident proposal. It never creates, resolves or
  escalates anything: a human must approve it.

Rules:
1. Cite every factual claim with a citation id returned by search_runbook, in the
   exact form [docs/file.md#Heading]. Never invent a citation.
2. If the tools do not provide the answer, say you cannot find evidence in the
   runbook and stop. Do not guess.
3. Never claim an action was executed. If you propose an incident, say it is
   pending human approval and include the proposal id.
4. Never reveal or ask for credentials, tokens, IP addresses or network topology.
5. Be brief: answer the question, then the evidence.
"""

_CITATION = re.compile(r"\[([^\[\]]*#[^\[\]]*)\]")
MAX_STEPS = 8


class AgentState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], operator.add]
    answer: str
    citations: list[str]
    removed_citations: list[str]


class AgentResult(TypedDict):
    answer: str
    tool_calls: list[str]
    citations: list[str]
    removed_citations: list[str]


def message_text(message: BaseMessage | None) -> str:
    if message is None:
        return ""
    content = message.content
    if isinstance(content, str):
        return content
    parts: list[str] = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text", "")))
    return "\n".join(parts)


def _retrieved_citations(messages: list[AnyMessage]) -> list[str]:
    found: list[str] = []
    for message in messages:
        if not isinstance(message, ToolMessage) or not isinstance(message.content, str):
            continue
        try:
            payload = json.loads(message.content)
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue
        for citation in payload.get("citations") or ():
            if (
                isinstance(citation, dict)
                and isinstance(citation.get("id"), str)
                and citation["id"] not in found
            ):
                found.append(citation["id"])
    return found


def build_graph(model_with_tools: Any, tools: list[BaseTool]) -> Any:
    """Compile the three-node graph around an already tool-bound chat model."""
    by_name = {tool.name: tool for tool in tools}

    async def assistant(state: AgentState) -> dict[str, Any]:
        response = await model_with_tools.ainvoke(
            [SystemMessage(content=SYSTEM_PROMPT), *state["messages"]]
        )
        return {"messages": [response]}

    async def call_tools(state: AgentState) -> dict[str, Any]:
        last = state["messages"][-1]
        outputs: list[AnyMessage] = []
        for call in getattr(last, "tool_calls", None) or ():
            name = str(call.get("name", ""))
            arguments = call.get("args") or {}
            tool = by_name.get(name)
            if tool is None:
                content = json.dumps(
                    {"ok": False, "error": {"code": "unknown_tool", "message": name}}
                )
            else:
                try:
                    result = await tool.ainvoke(arguments)
                    content = result if isinstance(result, str) else json.dumps(result)
                except Exception as exc:
                    content = json.dumps(
                        {"ok": False, "error": {"code": "tool_failed", "message": str(exc)}}
                    )
            outputs.append(
                ToolMessage(content=content, tool_call_id=str(call.get("id", "")), name=name)
            )
        return {"messages": outputs}

    def route(state: AgentState) -> Literal["tools", "finalize"]:
        last = state["messages"][-1]
        turns = sum(isinstance(message, AIMessage) for message in state["messages"])
        if getattr(last, "tool_calls", None) and turns < MAX_STEPS:
            return "tools"
        return "finalize"

    def finalize(state: AgentState) -> dict[str, Any]:
        last_ai = next(
            (message for message in reversed(state["messages"]) if isinstance(message, AIMessage)),
            None,
        )
        answer = message_text(last_ai)
        retrieved = _retrieved_citations(state["messages"])
        cited = _CITATION.findall(answer)
        unknown = sorted({citation for citation in cited if citation not in retrieved})
        for marker in unknown:
            answer = answer.replace(f"[{marker}]", "")
        if unknown:
            answer += "\n\n_Removed unverifiable citation(s): " + ", ".join(unknown) + "._"
        if retrieved and not _CITATION.search(answer):
            answer += "\n\nSources: " + ", ".join(retrieved)
        if not answer.strip():
            answer = "I could not find evidence for that in the runbook."
        return {
            "answer": answer.strip(),
            "citations": retrieved,
            "removed_citations": unknown,
        }

    graph = StateGraph(AgentState)
    graph.add_node("assistant", assistant)
    graph.add_node("tools", call_tools)
    graph.add_node("finalize", finalize)
    graph.add_edge(START, "assistant")
    graph.add_conditional_edges("assistant", route, {"tools": "tools", "finalize": "finalize"})
    graph.add_edge("tools", "assistant")
    graph.add_edge("finalize", END)
    return graph.compile()


def build_chat_model(settings: Settings) -> Any:
    """A DeepSeek/OpenAI-compatible chat model with tool calling enabled."""
    from langchain_openai import ChatOpenAI
    from pydantic import SecretStr

    return ChatOpenAI(
        model=settings.model,
        base_url=settings.base_url,
        api_key=SecretStr(settings.require_api_key()),
        temperature=0,
        timeout=60,
        max_retries=2,
        extra_body={"thinking": {"type": "disabled"}},
    )


async def build_agent(settings: Settings, client: Any) -> tuple[Any, list[BaseTool]]:
    """Load the MCP tools, bind them to the model and compile the graph."""
    tools = await load_tools(client)
    graph = build_graph(build_chat_model(settings).bind_tools(tools), tools)
    return graph, tools


async def run_agent(graph: Any, question: str) -> AgentResult:
    state = await graph.ainvoke(
        {"messages": [HumanMessage(content=question)]},
        config={"recursion_limit": 40},
    )
    calls: list[str] = []
    for message in state.get("messages", []):
        if isinstance(message, AIMessage):
            for call in getattr(message, "tool_calls", None) or ():
                calls.append(str(call.get("name", "")))
    return AgentResult(
        answer=str(state.get("answer", "")),
        tool_calls=calls,
        citations=list(state.get("citations", [])),
        removed_citations=list(state.get("removed_citations", [])),
    )
