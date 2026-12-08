from fastapi.testclient import TestClient


def _client(user: str = "usr_owner") -> TestClient:
    from app.main import app

    return TestClient(app, headers={"X-Forge-User": user})


def test_http_state_and_critical_path(fresh_db):
    client = _client()
    payload = client.get("/api/v1/state")
    assert payload.status_code == 200
    assert "proj_001" in payload.json()["resources"]

    run = client.post(
        "/api/v1/projects/proj_001/agent-runs",
        json={"message": "Create a 250 mm by 120 mm bracket, 8 mm thick, with four 10 mm holes at 20 mm offset"},
    )
    assert run.status_code in {200, 201}
    plan = run.json()["plan"]
    assert plan and plan["approvalState"] == "PENDING"

    approval = client.post(f"/api/v1/plans/{plan['id']}/approve", json={})
    assert approval.status_code == 200
    assert approval.json()["receipts"]

    state = client.get("/api/v1/state").json()
    assert all(check["status"] in {"PASSED", "FAILED", "WARNING", "NOT_RUN", "NOT_SUPPORTED", "BLOCKED", "INCONCLUSIVE"} for check in state["checks"]["proj_001"])


def test_http_read_only_user_cannot_create_plan(fresh_db):
    client = _client("usr_readonly")
    response = client.post(
        "/api/v1/projects/proj_001/agent-runs",
        json={"message": "Create a 250 mm by 120 mm bracket, 8 mm thick, with four 10 mm holes"},
    )
    assert response.status_code == 403


# -------------------------------------------- isolation endpoints (Task 10)

def _isolation_client(adapter):
    from unittest.mock import patch
    from app.services import fusion
    return patch.object(fusion, "get_adapter", lambda: adapter)


def test_isolation_capabilities_endpoint(fresh_db):
    from tests.test_document_isolation import FakeIsolationAdapter
    client = _client()
    with _isolation_client(FakeIsolationAdapter()):
        response = client.get("/api/v1/projects/proj_001/isolation/capabilities")
    assert response.status_code == 200
    body = response.json()
    assert body["verdict"] == "COPY_CAPABLE"
    assert body["sourceSafe"] is True


def test_isolate_endpoint_runs_pipeline_and_verification(fresh_db):
    from tests.test_document_isolation import FakeIsolationAdapter
    from app.services import geometry_simulation as gs
    sim = gs.create_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm"}])
    sim_id = sim["simulationId"]
    client = _client()
    with _isolation_client(FakeIsolationAdapter()):
        response = client.post(f"/api/v1/projects/proj_001/simulations/{sim_id}/isolate", json={})
    assert response.status_code == 200
    body = response.json()
    assert body["pipeline"]["status"] == "COPY_CREATED"
    assert body["verification"]["status"] == "ISOLATION_VERIFIED"
    assert body["copy"]["isolationStatus"] == "ISOLATION_VERIFIED"

    report = client.get(f"/api/v1/projects/proj_001/simulations/{sim_id}/isolation")
    assert report.status_code == 200
    assert report.json()["copy"]["copyStatus"] == "AVAILABLE_FOR_SIMULATION"

    discarded = client.post(f"/api/v1/projects/proj_001/simulations/{sim_id}/discard-copy", json={})
    assert discarded.status_code == 200
    assert discarded.json()["status"] == "DISCARDED"


def test_isolate_endpoint_404_for_unknown_simulation(fresh_db):
    client = _client()
    response = client.post("/api/v1/projects/proj_001/simulations/sim_missing/isolate", json={})
    assert response.status_code == 404


def test_close_copy_endpoint(fresh_db):
    from tests.test_document_isolation import FakeIsolationAdapter
    from app.services import geometry_simulation as gs
    sim = gs.create_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm"}])
    sim_id = sim["simulationId"]
    client = _client()
    with _isolation_client(FakeIsolationAdapter()):
        client.post(f"/api/v1/projects/proj_001/simulations/{sim_id}/isolate", json={})
        closed = client.post(f"/api/v1/projects/proj_001/simulations/{sim_id}/close-copy", json={})
    assert closed.status_code == 200
    assert closed.json()["status"] == "CLOSED"


# --------------------- AGSIE protected interfaces + spatial APIs (Task 4)

def test_protected_interface_registration_and_listing(fresh_db):
    client = _client()
    created = client.post("/api/v1/projects/proj_001/protected-interfaces", json={
        "interfaceType": "clearance",
        "entityPair": {"one": {"occurrence": "motor:1", "body": "Housing"},
                       "two": {"occurrence": "bracket:1", "body": "BracketBody"}},
        "minClearanceMm": 3.0, "toleranceMm": 0.2,
        "sourceRequirement": "Motor cooling clearance", "confirmedBy": "usr_owner",
    })
    assert created.status_code in {200, 201}
    listing = client.get("/api/v1/projects/proj_001/protected-interfaces")
    assert listing.status_code == 200
    items = listing.json()["items"]
    assert any(i["minClearanceMm"] == 3.0 for i in items)
    interface_id = items[-1]["id"]
    deleted = client.delete(f"/api/v1/projects/proj_001/protected-interfaces/{interface_id}")
    assert deleted.status_code == 200
    after = client.get("/api/v1/projects/proj_001/protected-interfaces").json()["items"]
    assert not any(i["id"] == interface_id for i in after)


def test_spatial_results_endpoint(fresh_db):
    from tests.test_simulation import _spatial_adapter
    client = _client()
    from unittest.mock import patch
    from app.services import fusion
    adapter = _spatial_adapter()
    with patch.object(fusion, "get_adapter", lambda: adapter):
        # full simulation run (does everything incl. the spatial phase)
        run_sim = client.post("/api/v1/projects/proj_001/simulations",
                              json={"changes": [{"name": "thickness", "value": 3, "unit": "mm"}]})
        assert run_sim.status_code == 200
        sim_id = run_sim.json()["simulationId"]
        run = client.post(f"/api/v1/projects/proj_001/simulations/{sim_id}/spatial", json={})
    assert run.status_code == 200
    body = run.json()
    assert body["spatialIntelligence"]["coverage"]["bodiesExtracted"] == 3
    assert body["spatialIntelligence"]["writeOutcome"] == "VERIFIED_CHANGE"
    results = client.get(f"/api/v1/projects/proj_001/simulations/{sim_id}/spatial")
    assert results.status_code == 200
    assert results.json()["spatialIntelligence"]["interferencePairs"]


# ----------------------------- NPCGE generation API (Task 6)

def test_cad_generate_endpoint_full_workflow(fresh_db):
    from unittest.mock import patch
    from app.services import fusion
    import tests.test_npcge as t
    adapter = t.FakeGenerationAdapter()
    client = _client()
    with patch.object(fusion, "get_adapter", lambda: adapter):
        response = client.post("/api/v1/projects/proj_001/cad-generate", json={
            "request": t.PLATE_REQUEST, "chatSessionId": "chat_1"})
        assert response.status_code == 200
        body = response.json()
        assert body["state"] == "VERIFIED"
        assert body["verification"]["volumeCheck"]["status"] == "PASS"
        assert body["verification"]["holeCheck"]["measuredCount"] == 4

        detail = client.get(f"/api/v1/projects/proj_001/cad-generations/{body['sessionId']}")
        assert detail.status_code == 200
        assert detail.json()["plan"]["schemaVersion"] == "1.0"

        edit = client.post(
            f"/api/v1/projects/proj_001/cad-generations/{body['sessionId']}/parametric-edit",
            json={"parameter": "PlateThickness", "value": 10})
        assert edit.status_code == 200
        assert edit.json()["parameterVerification"]["verified"] is True
        assert edit.json()["dimensionChecks"]["thickness_mm"]["measured"] == 10


# ----------------- NPCGE V2.1 Task 9: cross-conversation retrieval endpoint

def test_cad_generations_endpoint_lists_project_sessions(fresh_db):
    from tests.test_npcge import FakeGenerationAdapter
    from app.services import fusion, cad_generation
    adapter = FakeGenerationAdapter()
    original = fusion.get_adapter
    fusion.get_adapter = lambda: adapter
    try:
        session = cad_generation.generate_from_request(
            "proj_001",
            "Create a mounting plate 120 mm long, 80 mm wide and 8 mm thick "
            "with four 9 mm holes on a 90 x 50 mm pattern")
        cad_generation.verify_generation(session["sessionId"])
    finally:
        fusion.get_adapter = original
    client = _client()
    response = client.get("/api/v1/projects/proj_001/cad-generations")
    assert response.status_code == 200
    body = response.json()
    assert body["count"] >= 1
    assert body["sessions"][0]["requestText"].startswith("Create a mounting plate")
    assert "planningProvenance" in body["sessions"][0]
    assert "documentOpen" in body["sessions"][0]
