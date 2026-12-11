"""Command line entry point."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any

from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

from . import actions, agent
from .config import Settings
from .embeddings import build as build_embedder
from .server import build_server
from .toolbox import Toolbox, initialize


def _settings(args: argparse.Namespace) -> Settings:
    return Settings.from_env(Path(args.root) if args.root else None)


def _embedder(settings: Settings) -> Any:
    return build_embedder(settings.embedder, settings.embedding_model, settings.embedding_cache)


def _toolbox(settings: Settings) -> Toolbox:
    return Toolbox(settings=settings, embedder=_embedder(settings))


def cmd_init(args: argparse.Namespace) -> int:
    settings = _settings(args)
    info = initialize(settings, _embedder(settings))
    print(json.dumps(info, indent=2))
    return 0


async def _ask(args: argparse.Namespace) -> int:
    settings = _settings(args)
    settings.require_api_key()
    if args.transport == "stdio":
        client_context: Any = Client(
            StdioServerParameters(
                command=sys.executable,
                args=["-m", "ops_copilot.server"],
                env=dict(os.environ),
            )
        )
    else:
        client_context = Client(build_server(_toolbox(settings)))
    async with client_context as client:
        graph, _tools = await agent.build_agent(settings, client)
        result = await agent.run_agent(graph, args.question)
    print(result["answer"])
    if args.show_trace:
        print("\n--- trace ---", file=sys.stderr)
        print("tools:", ", ".join(result["tool_calls"]) or "(none)", file=sys.stderr)
        print("citations:", ", ".join(result["citations"]) or "(none)", file=sys.stderr)
        print("removed:", ", ".join(result["removed_citations"]) or "(none)", file=sys.stderr)
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    build_server(_toolbox(_settings(args))).run()
    return 0


def cmd_approve(args: argparse.Namespace) -> int:
    settings = _settings(args)
    result = actions.approve_proposal(settings.actions_db, settings.inventory_db, args.proposal_id)
    print(json.dumps(result, indent=2))
    return 0 if result.get("ok") else 1


def cmd_proposals(args: argparse.Namespace) -> int:
    settings = _settings(args)
    print(json.dumps(actions.list_proposals(settings.actions_db), indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ops-copilot",
        description="MCP tool server + LangGraph agent + cited RAG over a runbook",
    )
    parser.add_argument("--root", default=None, help="repository root (default: current directory)")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="seed demo data and build the vector index")
    init.set_defaults(func=cmd_init)

    ask = sub.add_parser("ask", help="ask a question against the runbook and inventory")
    ask.add_argument("question")
    ask.add_argument("--transport", choices=("in-memory", "stdio"), default="in-memory")
    ask.add_argument("--show-trace", action="store_true")
    ask.set_defaults(func=lambda args: asyncio.run(_ask(args)))

    serve = sub.add_parser("serve", help="run the MCP server over stdio")
    serve.set_defaults(func=cmd_serve)

    approve = sub.add_parser("approve", help="approve a pending incident proposal (human step)")
    approve.add_argument("proposal_id", type=int)
    approve.set_defaults(func=cmd_approve)

    proposals = sub.add_parser("proposals", help="list incident proposals")
    proposals.set_defaults(func=cmd_proposals)
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    try:
        code = int(args.func(args))
    except (RuntimeError, FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        code = 1
    raise SystemExit(code)
