"""LLM planner settings (PRD 01 §2).

One place to configure the LLM: stored in the settings table, editable
through the governance surface, with environment variables as fallback.
The API key is never returned in full — only a masked form.
"""

from __future__ import annotations

import os

from .. import db
from ..config import utc_now

_SETTINGS_KEYS = {"llm_base_url": "baseUrl", "llm_api_key": "apiKey", "llm_model": "model"}


def _read_settings() -> dict[str, str]:
    rows = db.fetch_all("SELECT key, value FROM settings WHERE key IN ('llm_base_url', 'llm_api_key', 'llm_model')")
    return {row["key"]: row["value"] for row in rows}


def _env_config() -> dict[str, str] | None:
    base_url = os.environ.get("FORGE_LLM_BASE_URL")
    api_key = os.environ.get("FORGE_LLM_API_KEY")
    if not base_url or not api_key:
        return None
    return {
        "base_url": base_url.rstrip("/"),
        "api_key": api_key,
        "model": os.environ.get("FORGE_LLM_MODEL", "gpt-4o-mini"),
    }


def effective_config() -> dict[str, str] | None:
    stored = _read_settings()
    if stored.get("llm_base_url") and stored.get("llm_api_key"):
        return {
            "base_url": stored["llm_base_url"].rstrip("/"),
            "api_key": stored["llm_api_key"],
            "model": stored.get("llm_model", "gpt-4o-mini"),
        }
    return _env_config()


def status() -> dict:
    stored = _read_settings()
    configured_settings = bool(stored.get("llm_base_url") and stored.get("llm_api_key"))
    config = effective_config()
    if configured_settings:
        source = "settings"
    elif config:
        source = "env"
    else:
        source = "none"
    return {
        "configured": config is not None,
        "source": source,
        "baseUrl": stored.get("llm_base_url", "") or (os.environ.get("FORGE_LLM_BASE_URL", "") if source == "env" else ""),
        "model": stored.get("llm_model", "") or (os.environ.get("FORGE_LLM_MODEL", "") if source == "env" else ""),
        "apiKeyMasked": mask_key(stored.get("llm_api_key") or (os.environ.get("FORGE_LLM_API_KEY", "") if source == "env" else "")),
    }


def mask_key(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "…" * len(key)
    return f"{key[:3]}…{key[-4:]}"


def save(base_url: str, api_key: str, model: str) -> dict:
    if not base_url.startswith(("http://", "https://")):
        raise ValueError("Base URL must start with http:// or https://")
    if not api_key:
        raise ValueError("API key is required")
    with db.transaction() as connection:
        connection.execute("INSERT OR REPLACE INTO settings VALUES ('llm_base_url', ?)", (base_url.strip(),))
        connection.execute("INSERT OR REPLACE INTO settings VALUES ('llm_api_key', ?)", (api_key.strip(),))
        connection.execute("INSERT OR REPLACE INTO settings VALUES ('llm_model', ?)", (model.strip() or "gpt-4o-mini",))
    return status()


def clear() -> dict:
    with db.transaction() as connection:
        for key in _SETTINGS_KEYS:
            connection.execute("DELETE FROM settings WHERE key = ?", (key,))
    return status()


def last_updated() -> str | None:
    row = db.fetch_one("SELECT value FROM settings WHERE key = 'llm_updated_at'")
    return row["value"] if row else None


def touch() -> None:
    db.execute("INSERT OR REPLACE INTO settings VALUES ('llm_updated_at', ?)", (utc_now(),))
