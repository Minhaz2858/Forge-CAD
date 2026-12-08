"""Tests for the final completion increment: SSE run events (PRD 07),
organization memory scope (PRD 01 §13) and the bounded LLM planner hook
(PRD 01 §2).
"""

import json

import pytest

from app.auth import Identity, identity_for_user
from app.services import agent, approval


OWNER = identity_for_user("usr_owner")
OTHER_ORG = Identity(
    user_id="usr_outside", name="Outside engineer", role="engineer", organization_id="org_other",
)


@pytest.fixture()
def api_client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as client:
        yield client


def _start_run(message="Create a 250 mm by 120 mm bracket, 8 mm thick, with four 10 mm holes at 20 mm offset"):
    return agent.start_run("proj_001", message, OWNER)


def test_sse_stream_reports_snapshot_and_terminal_state(fresh_db, api_client):
    run = _start_run()
    approval.approve_plan(run["plan"]["id"], OWNER)

    with api_client.stream("GET", f"/api/v1/agent-runs/{run['id']}/stream") as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        payloads = []
        for line in response.iter_lines():
            if line.startswith("data: "):
                payloads.append(json.loads(line[len("data: "):]))
            if any(item.get("terminal") for item in payloads):
                break

    states = [item["state"] for item in payloads]
    assert "COMPLETED" in states
    assert any(item.get("terminal") for item in payloads)


def test_org_standard_isolated_by_organization(fresh_db):
    from app.services import org

    org.add_standard("org_forge", "Hole edge offset", "Approved standard: edge offset must be at least 1.5x hole diameter.")
    org.add_standard("org_other", "Other org offset rule", "Other org content that must never leak into forge searches.")

    forge_hits = org.search_standards("org_forge", "edge offset hole")
    other_hits = org.search_standards("org_other", "offset rule content")

    assert forge_hits and all(item["orgId"] == "org_forge" for item in forge_hits)
    assert other_hits and all(item["orgId"] == "org_other" for item in other_hits)
    assert all("never leak" not in item["content"] for item in forge_hits)
    assert all("1.5x hole" not in item["content"] for item in other_hits)


def test_org_standards_flow_into_run_evidence(fresh_db):
    from app.services import org

    org.add_standard("org_forge", "Bracket standard", "bracket holes edge offset approved template")
    run = _start_run()

    evidence = agent.get_run(run["id"])
    # Evidence is attached in the state payload; assert via the agent state builder.
    from app.services import state as state_service
    agent_state = state_service._agent("proj_001")
    sources = {item["source"] for item in agent_state["evidence"]}
    assert any("Organization standards" in source for source in sources)


def test_llm_planner_used_when_configured_and_valid(fresh_db, monkeypatch):
    from app.services import planner as planner_module

    fake_response = {
        "choices": [{
            "message": {
                "content": json.dumps({
                    "requirements": [
                        {"type": "length", "value": 250, "unit": "mm"},
                        {"type": "width", "value": 120, "unit": "mm"},
                        {"type": "thickness", "value": 8, "unit": "mm"},
                        {"type": "hole_count", "value": 4, "unit": "count"},
                        {"type": "hole_diameter", "value": 10, "unit": "mm"},
                        {"type": "fabricated_nonsense", "value": 99, "unit": "mm"},
                    ],
                }),
            },
        }],
    }

    class FakeClient:
        def __init__(self, *args, **kwargs): ...
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def post(self, *args, **kwargs):
            return FakeResponse()

    class FakeResponse:
        status_code = 200
        def raise_for_status(self): ...
        def json(self): return fake_response

    monkeypatch.setattr(planner_module, "_llm_configured", lambda: {"base_url": "http://fake-llm", "api_key": "test", "model": "test-model"})
    monkeypatch.setattr(planner_module.httpx, "Client", FakeClient)

    requirements = planner_module.extract_requirements_llm("Make me a bracket")
    assert requirements is not None
    types = {item["type"] for item in requirements}
    assert "fabricated_nonsense" not in types
    assert {"length", "width", "thickness", "hole_count", "hole_diameter"} <= types


def test_llm_planner_falls_back_on_error(fresh_db, monkeypatch):
    from app.services import planner as planner_module

    monkeypatch.setattr(planner_module, "_llm_configured", lambda: True)

    class BrokenClient:
        def __init__(self, *args, **kwargs): raise RuntimeError("LLM unreachable")

    monkeypatch.setattr(planner_module.httpx, "Client", BrokenClient)

    requirements = planner_module.extract_requirements_llm("Make a 12 mm thick plate")
    assert requirements is None  # caller falls back to the deterministic planner


def test_agent_meta_reports_llm_planner_honestly(fresh_db, monkeypatch):
    monkeypatch.delenv("FORGE_LLM_BASE_URL", raising=False)
    run = _start_run()
    assert run["agentMeta"]["llmPlanner"] is False
