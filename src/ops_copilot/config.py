"""Runtime configuration resolved from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_MODEL = "deepseek-flash"
DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
API_KEY_ENV_VARS = ("OPS_COPILOT_API_KEY", "DEEPSEEK_API_KEY", "OPENAI_API_KEY")


@dataclass(frozen=True)
class Settings:
    """Every path and provider setting the copilot needs, resolved once."""

    docs_dir: Path
    inventory_db: Path
    actions_db: Path
    index_db: Path
    embedding_model: str
    embedder: str
    model: str
    base_url: str
    api_key: str | None
    embedding_cache: Path | None = None

    @classmethod
    def from_env(cls, root: Path | None = None) -> Settings:
        base = Path(root or os.environ.get("OPS_COPILOT_ROOT") or Path.cwd()).resolve()

        def location(env_name: str, default: str) -> Path:
            raw = os.environ.get(env_name)
            return Path(raw).expanduser().resolve() if raw else base / default

        cache = os.environ.get("OPS_COPILOT_EMBEDDING_CACHE")
        return cls(
            docs_dir=location("OPS_COPILOT_DOCS_DIR", "docs"),
            inventory_db=location("OPS_COPILOT_INVENTORY_DB", "data/inventory.db"),
            actions_db=location("OPS_COPILOT_ACTIONS_DB", "data/actions.db"),
            index_db=location("OPS_COPILOT_INDEX_DB", "data/index.db"),
            embedding_model=os.environ.get("OPS_COPILOT_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL),
            embedder=os.environ.get("OPS_COPILOT_EMBEDDER", "fastembed").lower(),
            model=os.environ.get("OPS_COPILOT_MODEL", DEFAULT_MODEL),
            base_url=os.environ.get("OPS_COPILOT_BASE_URL", DEFAULT_BASE_URL),
            api_key=next(
                (os.environ[name] for name in API_KEY_ENV_VARS if os.environ.get(name)), None
            ),
            embedding_cache=Path(cache).expanduser() if cache else None,
        )

    def require_api_key(self) -> str:
        if not self.api_key:
            joined = " or ".join(API_KEY_ENV_VARS)
            raise RuntimeError(f"No LLM API key configured. Set {joined} (see env.example).")
        return self.api_key
