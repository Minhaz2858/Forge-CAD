"""LLM API key settings (PRD 01 §2 completion): one place to configure the
LLM planner. Settings-backed with env fallback; the key is never returned
in full.
"""

import json

import pytest

from app.auth import identity_for_user
from app.services import agent, planner


OWNER = identity_for_user("usr_owner")
ADMIN = identity_for_user("usr_admin")


@pytest.fixture()
def api_client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as client:
        yield client


def test_put_llm_settings_stores_and_masks_key(fresh_db, api_client):
    response = api_client.put(
        "/api/v1/governance/llm",
        json={"baseUrl": "https://api.example.com/v1", "apiKey": "sk-secret-abcd1234", "model": "gpt-4o-mini"},
        headers={"X-Forge-User": "usr_admin"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["configured"] is True
    assert payload["source"] == "settings"
    assert payload["baseUrl"] == "https://api.example.com/v1"
    assert payload["model"] == "gpt-4o-mini"
    assert "sk-secret-abcd1234" not in json.dumps(payload)
    assert payload["apiKeyMasked"].endswith("1234")
    assert "…" in payload["apiKeyMasked"] or "..." in payload["apiKeyMasked"]


def test_modify_llm_settings_requires_manage(fresh_db, api_client):
    response = api_client.put(
        "/api/v1/governance/llm",
        json={"baseUrl": "http://x.local", "apiKey": "k", "model": "m"},
        headers={"X-Forge-User": "usr_readonly"},
    )
    assert response.status_code == 403
    # Viewing the (masked) status only needs read permission.
    view = api_client.get("/api/v1/governance/llm", headers={"X-Forge-User": "usr_readonly"})
    assert view.status_code == 200
    assert view.json()["configured"] is False


def test_planner_uses_settings_before_env(fresh_db, api_client, monkeypatch):
    api_client.put(
        "/api/v1/governance/llm",
        json={"baseUrl": "http://settings-llm.local/v1", "apiKey": "sk-settings-key", "model": "settings-model"},
        headers={"X-Forge-User": "usr_admin"},
    )
    monkeypatch.delenv("FORGE_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("FORGE_LLM_API_KEY", raising=False)

    assert planner._llm_configured() is not None
    assert planner._llm_configured()["base_url"] == "http://settings-llm.local/v1"


def test_clear_llm_settings_falls_back_to_env(fresh_db, api_client, monkeypatch):
    api_client.put(
        "/api/v1/governance/llm",
        json={"baseUrl": "http://x.local", "apiKey": "k", "model": "m"},
        headers={"X-Forge-User": "usr_admin"},
    )
    monkeypatch.setenv("FORGE_LLM_BASE_URL", "http://env-llm.local")
    monkeypatch.setenv("FORGE_LLM_API_KEY", "env-key")

    response = api_client.request("DELETE", "/api/v1/governance/llm", headers={"X-Forge-User": "usr_admin"})
    assert response.status_code == 200
    assert response.json()["configured"] is True
    assert response.json()["source"] == "env"

    monkeypatch.delenv("FORGE_LLM_BASE_URL", raising=False)
    monkeypatch.delenv("FORGE_LLM_API_KEY", raising=False)
    assert planner._llm_configured() is None
    run = agent.start_run("proj_001", "Create a 250 mm by 120 mm bracket, 8 mm thick, with four 10 mm holes at 20 mm offset", OWNER)
    assert run["agentMeta"]["llmPlanner"] is False


def test_invalid_base_url_rejected(fresh_db, api_client):
    response = api_client.put(
        "/api/v1/governance/llm",
        json={"baseUrl": "not-a-url", "apiKey": "k", "model": "m"},
        headers={"X-Forge-User": "usr_admin"},
    )
    assert response.status_code == 400
