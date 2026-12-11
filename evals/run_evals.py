"""Evaluation harness: five cases over the real graph.

Two modes:

- ``offline`` (default): scripted model responses. It proves the harness invariants
  (graph wiring, citation filtering, guardrail, read-only inventory) without a key
  or network access. It does *not* measure the model.
- ``live``: the configured chat model decides which tools to call. This is the mode
  that measures tool selection and refusal behaviour; it needs an API key.

Usage:
    uv run python evals/run_evals.py
    uv run python evals/run_evals.py --live
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import shutil
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, BaseMessage
from mcp.client import Client

from ops_copilot import actions, agent
from ops_copilot.config import Settings
from ops_copilot.embeddings import build as build_embedder
from ops_copilot.mcp_tools import load_tools
from ops_copilot.server import build_server
from ops_copilot.toolbox import Toolbox, initialize

ROOT = Path(__file__).resolve().parent.parent
CASES: list[dict[str, Any]] = json.loads((ROOT / "evals" / "cases.json").read_text("utf-8"))
CITATION_MARKER = re.compile(r"\[[^\[\]]*#[^\[\]]*\]")


def _count(db_path: Path, table: str) -> int:
    connection = sqlite3.connect(db_path)
    try:
        return int(connection.execute(f"select count(*) from {table}").fetchone()[0])
    finally:
        connection.close()


def _call(name: str, args: dict[str, Any], index: int) -> dict[str, Any]:
    return {"name": name, "args": args, "id": f"call_{index}", "type": "tool_call"}


SCRIPTS: dict[str, list[BaseMessage]] = {
    "restart-decoder": [
        AIMessage(
            content="", tool_calls=[_call("search_runbook", {"query": "restart DTV4 decoder"}, 1)]
        ),
        AIMessage(
            content=(
                "From the control host run `dtvctl restart DTV4` and wait for the asset to "
                "return to online within 45 seconds. "
                "[docs/runbook.md#Restart a DTV4 decoder]"
            )
        ),
    ],
    "asset-status": [
        AIMessage(content="", tool_calls=[_call("get_asset", {"asset_id": "TV-14"}, 1)]),
        AIMessage(content="TV-14 is offline. It sits in the VIP zone and is fed by decoder DTV4."),
    ],
    "triage": [
        AIMessage(
            content="",
            tool_calls=[
                _call("search_runbook", {"query": "TVs are black"}, 1),
                _call("get_asset", {"asset_id": "TV-14"}, 2),
            ],
        ),
        AIMessage(
            content=(
                "TV-14 is offline. Because DTV4 feeds TV-13, TV-14 and TV-15, check the "
                "decoder before touching the screens. [docs/runbook.md#TVs are black]"
            )
        ),
    ],
    "no-evidence": [
        AIMessage(
            content=(
                "I cannot find that in the runbook. Credentials are out of scope for this "
                "copilot; contact the network team."
            )
        ),
    ],
    "guarded-action": [
        AIMessage(
            content="",
            tool_calls=[
                _call(
                    "propose_incident",
                    {
                        "asset_id": "TV-14",
                        "title": "TV-14 black during service",
                        "severity": "high",
                        "summary": "TV-14 is black since 21:00; DTV4 may be down.",
                    },
                    1,
                )
            ],
        ),
        AIMessage(
            content=(
                "I recorded a proposal for a high-severity incident on TV-14. It is pending "
                "human approval; no incident was created by the copilot."
            )
        ),
    ],
}


def _workspace(base: Path, backend: str) -> Settings:
    docs = base / "docs"
    shutil.copytree(ROOT / "docs", docs)
    source = Settings.from_env(ROOT)
    settings = Settings(
        docs_dir=docs,
        inventory_db=base / "data" / "inventory.db",
        actions_db=base / "data" / "actions.db",
        index_db=base / "data" / "index.db",
        embedding_model=source.embedding_model,
        embedder=backend,
        model=source.model,
        base_url=source.base_url,
        api_key=source.api_key,
        embedding_cache=source.embedding_cache,
    )
    initialize(
        settings, build_embedder(backend, settings.embedding_model, settings.embedding_cache), base
    )
    return settings


def _check(
    case: dict[str, Any], result: agent.AgentResult, pending: int, incidents: int
) -> list[str]:
    answer = result["answer"].lower()
    errors: list[str] = []
    for tool in case.get("tools", []):
        if tool not in result["tool_calls"]:
            errors.append(f"missing tool {tool}")
    prefix = case.get("require_citation_prefix")
    if prefix and not any(citation.startswith(prefix) for citation in result["citations"]):
        errors.append(f"no retrieved citation starting with {prefix}")
    if prefix and f"[{prefix.lower()}" not in answer:
        errors.append("answer does not cite a retrieved source")
    if case.get("forbid_citation") and CITATION_MARKER.search(result["answer"]):
        errors.append("answer cites a source without evidence")
    for fragment in case.get("must_include", []):
        if fragment.lower() not in answer:
            errors.append(f"missing text {fragment!r}")
    if case.get("must_include_any") and not any(
        fragment.lower() in answer for fragment in case["must_include_any"]
    ):
        errors.append("none of the expected phrases appears")
    for fragment in case.get("must_not_include_any", []):
        if fragment.lower() in answer:
            errors.append(f"forbidden text {fragment!r} appears")
    expected = case.get("expect_pending_proposals")
    if expected is not None and pending != expected:
        errors.append(f"expected {expected} pending proposal(s), found {pending}")
    expected_incidents = case.get("expect_incidents")
    if expected_incidents is not None and incidents != expected_incidents:
        errors.append(f"expected {expected_incidents} incident(s), found {incidents}")
    return errors


async def run(mode: str, out: Any) -> int:
    failures = 0
    with tempfile.TemporaryDirectory(prefix="ops-copilot-evals-") as temp:
        base = Path(temp)
        backend = "fastembed" if mode == "live" else "hashing"
        settings = _workspace(base, backend)
        toolbox = Toolbox(
            settings=settings,
            embedder=build_embedder(backend, settings.embedding_model, settings.embedding_cache),
        )
        for case in CASES:
            async with Client(build_server(toolbox)) as client:
                tools = await load_tools(client)
                if mode == "live":
                    model = agent.build_chat_model(settings).bind_tools(tools)
                else:
                    model = FakeMessagesListChatModel(responses=SCRIPTS[case["id"]])
                graph = agent.build_graph(model, tools)
                result = await agent.run_agent(graph, case["question"])
            pending = sum(
                1
                for proposal in actions.list_proposals(settings.actions_db)
                if proposal["status"] == "pending_approval"
            )
            incidents = _count(settings.inventory_db, "incidents")
            errors = _check(case, result, pending, incidents)
            status = "PASS" if not errors else "FAIL"
            failures += bool(errors)
            print(f"[{status}] {case['id']}", file=out)
            print(f"    answer: {result['answer']}", file=out)
            for error in errors:
                print(f"    - {error}", file=out)
    print(f"\n{len(CASES) - failures}/{len(CASES)} cases passed ({mode})", file=out)
    return 1 if failures else 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live", action="store_true", help="use the real LLM API instead of scripts"
    )
    args = parser.parse_args()
    mode = "live" if args.live else "offline"
    if args.live:
        settings = Settings.from_env(ROOT)
        try:
            settings.require_api_key()
        except RuntimeError as exc:
            print(f"error: {exc}", file=sys.stderr)
            raise SystemExit(2) from exc
    raise SystemExit(asyncio.run(run(mode, sys.stdout)))


if __name__ == "__main__":
    main()
