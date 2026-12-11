# ops-copilot

An MCP tool server, a LangGraph agent and a cited RAG pipeline over a small
operations runbook. The agent answers procedure questions, reads asset state from
a read-only SQLite inventory, and can *propose* an incident — never execute one.

This is a demo, not a product: the venue, the assets and the runbook are
synthetic, the corpus is five short documents, and the evaluation set has five
cases. It exists to show the pieces working together and to be honest about their
limits.

## What it demonstrates

| Piece | Implementation |
|---|---|
| MCP server | `mcp` Python SDK 2.x, three tools over stdio |
| Agent | LangGraph: `assistant → tools → assistant`, then `finalize` |
| Tool calling | DeepSeek (OpenAI-compatible) via `langchain-openai` |
| RAG | heading-aware chunks, `fastembed` embeddings, `sqlite-vec` cosine index |
| Citations | every factual claim carries `[docs/file.md#Heading]`, validated in code |
| Guardrail | the agent writes proposals; a human command is the only write path |
| Read-only data | the inventory is opened `mode=ro` + `PRAGMA query_only` |
| Evals | 5 cases, offline harness mode and live model mode |
| Tests | 39 tests, no network, no model download |

## Architecture

```mermaid
flowchart LR
    Q[Question] --> A[assistant node]
    A -->|tool_calls| T[tools node]
    T -->|ToolMessage JSON| A
    A -->|no tool calls| F[finalize: citation check]
    F --> R[Answer with sources]
    subgraph mcp[MCP server over stdio]
        S1[search_runbook] --> IDX[(sqlite-vec index)]
        S2[get_asset] --> INV[(inventory.db, read-only)]
        S3[propose_incident] --> ACT[(actions.db, pending approval)]
    end
    T --> S1 & S2 & S3
```

The agent does not import the tool functions. It lists the tools over the MCP
protocol and calls them through an MCP client, so the same surface works from the
CLI and from any MCP host. The production path can use stdio (`--transport stdio`)
or an in-process client; a contract test exercises the real stdio transport.

## Quickstart

Requires Python 3.13 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp env.example .env          # set OPS_COPILOT_API_KEY (DeepSeek or any OpenAI-compatible key)
set -a; . ./.env; set +a

uv run ops-copilot init      # seed the demo databases + build the index
uv run ops-copilot ask "How do I restart the DTV4 decoder?" --show-trace
```

`init` downloads the embedding model (`BAAI/bge-small-en-v1.5`, ~90 MB) the first
time. The index, inventory and proposals live under `data/` and are gitignored.

Ask through the real stdio transport instead of in-process:

```bash
uv run ops-copilot ask "What is the status of TV-14?" --transport stdio --show-trace
```

### Approval is a human step

```bash
uv run ops-copilot proposals           # list proposals and their status
uv run ops-copilot approve 1           # writes the incident, marks it approved
```

The agent has no tool that can approve, create or resolve an incident.

### Use it as an MCP server

The server speaks MCP over stdio, so any MCP host can launch it. Example
configuration for hosts that read an `mcpServers` block:

```json
{
  "mcpServers": {
    "ops-copilot": {
      "command": "uv",
      "args": ["run", "--frozen", "ops-copilot", "serve"],
      "env": { "OPS_COPILOT_ROOT": "/absolute/path/to/ops-copilot" }
    }
  }
}
```

Check your host's documentation for the exact file location and schema.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `OPS_COPILOT_API_KEY` | — (falls back to `DEEPSEEK_API_KEY`, `OPENAI_API_KEY`) | LLM key |
| `OPS_COPILOT_BASE_URL` | `https://api.deepseek.com` | OpenAI-compatible endpoint |
| `OPS_COPILOT_MODEL` | `deepseek-flash` | chat model with tool support |
| `OPS_COPILOT_EMBEDDER` | `fastembed` | `fastembed` or `hashing` (offline) |
| `OPS_COPILOT_EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | fastembed model |
| `OPS_COPILOT_ROOT` | current directory | base for the paths below |
| `OPS_COPILOT_DOCS_DIR` | `<root>/docs` | corpus |
| `OPS_COPILOT_INDEX_DB` | `<root>/data/index.db` | vector index |
| `OPS_COPILOT_INVENTORY_DB` | `<root>/data/inventory.db` | read-only inventory |
| `OPS_COPILOT_ACTIONS_DB` | `<root>/data/actions.db` | proposals and approvals |

The `thinking` flag is sent as `extra_body` with `deepseek-flash`; change
`build_chat_model()` if your endpoint rejects it.

## Evaluation

```bash
uv run python evals/run_evals.py          # offline: scripted model, no key, no network
uv run python evals/run_evals.py --live   # live: the real model decides the tools
```

Measured on 2026-12-07 with `deepseek-flash`:

| Mode | Result | What it proves |
|---|---|---|
| offline | 5/5 | graph wiring, citation filtering, guardrail, read-only inventory |
| live | 5/5 | tool selection (`search_runbook`, `get_asset`, `propose_incident`), refusal without evidence, proposal instead of execution |

The offline mode uses a deterministic scripted model. It proves the harness, not
the model. The live mode measures the model, but five cases are a smoke test, not
a benchmark: no statistical claim should be made from them.

The five cases: restart procedure, asset status, combined triage, an
unanswerable credential question, and a guarded incident proposal.

## Tests and checks

```bash
uv run pytest          # 39 tests, no network, no model download
uv run ruff check
uv run mypy .
./scripts/privacy-audit.sh   # anti-leak gate; run it before publishing
```

The test suite uses a deterministic hashing embedder (`OPS_COPILOT_EMBEDDER=hashing`)
so it never downloads a model, and a scripted chat model so it never calls an API.
One test spawns the real MCP server over stdio and calls its tools.

## What it does not do

- No authentication, multi-tenancy or rate limiting on the MCP server.
- The corpus is five synthetic documents; retrieval is a single dense pass with no
  reranker and no hybrid search.
- The hashing embedder used offline is lexical, not semantic; it is a test fixture.
- The eval set is five cases. It is not a benchmark and has no statistical power.
- The model can still paraphrase a passage too strongly; citations are validated,
  the prose around them is not.
- No memory, no summarisation, no streaming UI.
- No deploy was verified. The Dockerfile is written but was not built in this
  environment because Docker is not installed; treat it as unverified.
- Incident approval has no notifications, audit trail beyond SQLite rows, or
  concurrency guarantees for two operators approving at once.

## Repository layout

```
src/ops_copilot/
  agent.py        LangGraph nodes, citation enforcement
  mcp_tools.py    MCP tool definitions -> LangChain tools
  server.py       MCP server (stdio)
  toolbox.py      the three tool implementations
  corpus.py       heading-aware chunking
  embeddings.py   fastembed + deterministic hashing
  store.py        sqlite-vec index
  inventory.py    read-only inventory
  actions.py      proposals and the human approval path
  cli.py          init / ask / serve / approve / proposals
docs/             the synthetic runbook, asset guide and escalation policy
evals/            5 cases + runner (offline and live)
tests/            39 offline tests
```

## License

MIT. See [LICENSE](LICENSE).
