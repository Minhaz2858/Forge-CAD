from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "forge_cad.db"
STORAGE_DIR = BASE_DIR / "data" / "uploads"


def db_path() -> Path:
    configured = os.environ.get("FORGE_DB_PATH")
    return Path(configured) if configured else DEFAULT_DB_PATH


def fusion_ipc_url() -> str | None:
    return os.environ.get("FORGE_FUSION_IPC_URL") or None


def llm_config() -> dict[str, str] | None:
    """Optional bounded-LLM planner configuration (PRD 01 §2).

    Returns None unless FORGE_LLM_BASE_URL and FORGE_LLM_API_KEY are set;
    the deterministic planner remains the default and the fallback.
    """
    base_url = os.environ.get("FORGE_LLM_BASE_URL")
    api_key = os.environ.get("FORGE_LLM_API_KEY")
    if not base_url or not api_key:
        return None
    return {
        "base_url": base_url.rstrip("/"),
        "api_key": api_key,
        "model": os.environ.get("FORGE_LLM_MODEL", "gpt-4o-mini"),
    }


def utc_now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
