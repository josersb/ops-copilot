"""MCP stdio server exposing the three operations tools."""

from __future__ import annotations

from typing import Any

from mcp.server import MCPServer

from .config import Settings
from .embeddings import build as build_embedder
from .toolbox import Toolbox

INSTRUCTIONS = (
    "Operations copilot for a demo AV venue. Use search_runbook for procedures and "
    "policy, get_asset for live inventory state, and propose_incident to suggest an "
    "incident. propose_incident only records a proposal: a human must approve it."
)


def build_server(toolbox: Toolbox) -> MCPServer:
    """Register the tools on a fresh MCP server instance."""
    server = MCPServer(name="ops-copilot", version="0.1.0", instructions=INSTRUCTIONS)

    @server.tool(
        description=(
            "Search the operations runbook and policy documents. Returns citations of "
            "the form 'docs/file.md#Heading' with a snippet and a relevance score."
        )
    )
    def search_runbook(query: str, k: int = 4) -> dict[str, Any]:
        """Retrieve the runbook passages most relevant to a question."""
        return toolbox.search_runbook(query, k)

    @server.tool(
        description=(
            "Read the current state of one asset from the inventory database, for "
            "example 'TV-14'. The inventory is read-only."
        )
    )
    def get_asset(asset_id: str) -> dict[str, Any]:
        """Look up an asset's status, zone, decoder and owner."""
        return toolbox.get_asset(asset_id)

    @server.tool(
        description=(
            "Propose an incident for an asset. This never creates or resolves an "
            "incident: it stores a proposal that requires explicit human approval."
        )
    )
    def propose_incident(asset_id: str, title: str, severity: str, summary: str) -> dict[str, Any]:
        """Record an incident proposal behind the approval guardrail."""
        return toolbox.propose_incident(asset_id, title, severity, summary)

    return server


def main() -> None:
    settings = Settings.from_env()
    toolbox = Toolbox(
        settings=settings,
        embedder=build_embedder(
            settings.embedder,
            settings.embedding_model,
            settings.embedding_cache,
        ),
    )
    build_server(toolbox).run()


if __name__ == "__main__":
    main()
