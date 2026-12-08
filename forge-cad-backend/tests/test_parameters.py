"""Parameter management system tests (spec §10 — automatable subset).

Live-Fusion acceptance items (§10 items 1-8, 11-13) require a connected
FusionMCP bridge; they are covered by inspect_parameters extraction and the
honest disconnected behavior asserted here against adapters.
"""
from __future__ import annotations

import pytest

from app.services import engineering, parameters


def _extraction(rows: list[dict], design_type: str = "ParametricDesign", truncated: bool = False) -> dict:
    return {"document": "testDoc", "designType": design_type, "rows": rows, "truncated": truncated}


def _user_row(name: str, expr: str, value: float, unit: str = "mm", deps=None, dependents=None) -> dict:
    return {
        "type": "user", "nativeType": "UserParameter", "name": name, "expression": expr,
        "value": value, "unit": unit, "componentPath": "", "feature": "", "comment": "",
        "favorite": False, "deps": deps or [], "dependents": dependents or [],
    }


def test_extraction_normalization_preserves_ownership_and_deps(fresh_db):
    rows, deduped = parameters.normalize_extraction(_extraction([
        _user_row("thickness", "3.5 mm", 3.5, deps=["wallStd"], dependents=["Extrude1.distance"]),
        {"type": "model", "nativeType": "ModelParameter", "name": "sketch1_d2", "expression": "thickness / 2",
         "value": 1.75, "unit": "mm", "componentPath": "Crossmember:1", "feature": "Extrude1",
         "comment": "", "favorite": False, "deps": ["thickness"], "dependents": []},
    ]))
    assert deduped == 0
    assert len(rows) == 2
    assert rows[0]["parameter_type"] == "user" and rows[0]["editable"] is True
    assert rows[0]["deps"] == ["wallStd"]
    assert rows[1]["component_path"] == "Crossmember:1"
    assert rows[1]["editable"] is False


def test_extraction_deduplicates_same_native_parameter(fresh_db):
    """Two identical rows = one native parameter → collapsed; different
    component paths = genuinely different entities → both preserved."""
    rows, deduped = parameters.normalize_extraction(_extraction([
        _user_row("thickness", "4 mm", 4.0),
        _user_row("thickness", "4 mm", 4.0),
        {"type": "model", "nativeType": "ModelParameter", "name": "sk_d1", "expression": "2 mm",
         "value": 2.0, "unit": "mm", "componentPath": "Bracket:1", "feature": "E1",
         "comment": "", "favorite": False, "deps": [], "dependents": []},
        {"type": "model", "nativeType": "ModelParameter", "name": "sk_d1", "expression": "2 mm",
         "value": 2.0, "unit": "mm", "componentPath": "Bracket:2", "feature": "E1",
         "comment": "", "favorite": False, "deps": [], "dependents": []},
    ]))
    assert deduped == 1
    assert len(rows) == 3
    paths = sorted(r["component_path"] for r in rows if r["name"] == "sk_d1")
    assert paths == ["Bracket:1", "Bracket:2"]


def test_sync_creates_updates_and_records_external_changes(fresh_db):
    first = parameters.sync_parameters("proj_001", _extraction([
        _user_row("thickness", "5 mm", 5.0, dependents=["Extrude1.distance"]),
    ]))
    assert first["created"] == 1 and first["externalChanges"] == 0

    # Same values → unchanged
    second = parameters.sync_parameters("proj_001", _extraction([
        _user_row("thickness", "5 mm", 5.0, dependents=["Extrude1.distance"]),
    ]))
    assert second["created"] == 0 and second["unchanged"] == 1

    # Fusion-side change → updated + external history (never silently overwritten)
    third = parameters.sync_parameters("proj_001", _extraction([
        _user_row("thickness", "4 mm", 4.0, dependents=["Extrude1.distance"]),
    ]))
    assert third["updated"] == 1 and third["externalChanges"] == 1

    listing = parameters.list_parameters("proj_001")
    item = listing["items"][0]
    assert item["syncStatus"] == "MODIFIED_EXTERNALLY"
    assert item["evaluatedValue"] == 4.0
    history = parameters.parameter_history(item["id"])
    assert len(history) == 1
    assert history[0]["changedBy"] == "fusion_external"
    assert history[0]["previousExpression"] == "5 mm"
    assert history[0]["newExpression"] == "4 mm"


def test_models_and_revisions_never_mix(fresh_db):
    parameters.sync_parameters("proj_001", _extraction([_user_row("thickness", "5 mm", 5.0)]), model_id="modelA")
    parameters.sync_parameters("proj_001", _extraction([_user_row("thickness", "9 mm", 9.0)]), model_id="modelB")
    a = parameters.list_parameters("proj_001", status="SYNCED")  # both synced; filter by component below
    listing = parameters.list_parameters("proj_001", page_size=500)
    models = {item["modelId"]: item["evaluatedValue"] for item in listing["items"] if item["name"] == "thickness"}
    assert models == {"modelA": 5.0, "modelB": 9.0}


def test_listing_filters_pagination_and_facets(fresh_db):
    parameters.sync_parameters("proj_001", _extraction([
        _user_row("thickness", "5 mm", 5.0),
        _user_row("holeDia", "8 mm", 8.0),
        {"type": "model", "nativeType": "ModelParameter", "name": "sk1_d1", "expression": "2 mm",
         "value": 2.0, "unit": "mm", "componentPath": "Bracket:1", "feature": "E1",
         "comment": "", "favorite": False, "deps": [], "dependents": []},
    ]))
    only_user = parameters.list_parameters("proj_001", parameter_type="user")
    assert only_user["total"] == 2 and all(i["parameterType"] == "user" for i in only_user["items"])
    by_query = parameters.list_parameters("proj_001", query="hole")
    assert by_query["total"] == 1 and by_query["items"][0]["name"] == "holeDia"
    paged = parameters.list_parameters("proj_001", page_size=2, page=1)
    assert paged["total"] == 3 and len(paged["items"]) == 2
    assert "user" in paged["facets"]["types"]
    grouped = parameters.list_parameters("proj_001", group_by="type")
    assert set(grouped["groups"].keys()) == {"user", "model"}


def test_constraint_check_detects_violations_and_no_link(fresh_db):
    engineering.seed_fixtures("proj_001")
    check = parameters.check_constraints("proj_001", [
        {"name": "thickness", "value": 0.5, "unit": "mm"},
        {"name": "unknownParam", "value": 10, "unit": "mm"},
    ])
    assert check["blocked"] is True
    statuses = {f["parameter"]: f["status"] for f in check["findings"]}
    assert statuses["unknownParam"] == "NO_LINKED_REQUIREMENT"


def test_commit_executed_changes_writes_agent_history(fresh_db):
    parameters.sync_parameters("proj_001", _extraction([_user_row("thickness", "5 mm", 5.0)]))
    item = parameters.list_parameters("proj_001")["items"][0]
    parameters.mark_execution_state(["thickness"], "proj_001", "EXECUTING")
    updated = parameters.commit_executed_changes(
        "proj_001", [{"name": "thickness", "value": 3.5, "unit": "mm",
                      "newExpression": "3.5 mm", "newValue": 3.5}],
        execution_id="cmd_test", receipt={"receipt_id": "r1"}, verification="re-read ok",
    )
    assert updated == [item["id"]]
    detail = parameters.parameter_detail(item["id"])
    assert detail["syncStatus"] == "SYNCED"
    assert detail["history"][0]["changedBy"] == "agent"
    assert detail["history"][0]["executionId"] == "cmd_test"
    assert detail["history"][0]["verification"] == "re-read ok"


def test_calculated_metrics_roundtrip(fresh_db):
    parameters.sync_calculated_metrics("proj_001", [
        {"name": "mass", "value": 0.42, "unit": "kg", "source": "FUSION_PHYSICAL_PROPERTIES"},
    ], model_id="modelA")
    parameters.sync_calculated_metrics("proj_001", [
        {"name": "mass", "value": 0.38, "unit": "kg", "source": "FUSION_PHYSICAL_PROPERTIES"},
    ], model_id="modelA")
    metrics = parameters.list_metrics("proj_001")
    assert len(metrics) == 1 and metrics[0]["value"] == 0.38
    assert metrics[0]["source"] == "FUSION_PHYSICAL_PROPERTIES"


def test_registry_operations_registered_and_allowlisted(fresh_db):
    from app.services import registry
    registry.validate_operation("update_parameters_batch", "1.0", {"changes": [{"name": "x", "value": 3.5, "unit": "mm"}]}, [])
    registry.validate_operation("inspect_parameters", "1.0", {}, [])
    assert "update_parameters_batch" in registry.AUTO_ALLOWLIST
    with pytest.raises(ValueError):
        registry.validate_operation("update_parameters_batch", "1.0", {}, [])  # changes required


def test_fusion_snippets_compile(fresh_db):
    """The generated Fusion-side snippet bodies must be valid Python."""
    from app.services.fusion import FusionMcpBridgeAdapter
    for op in ("inspect_parameters", "update_parameters_batch"):
        body = FusionMcpBridgeAdapter._operation_body("{}", op)
        compile(body, op, "exec")


def test_disconnected_fusion_never_shows_stale_as_live(fresh_db):
    """Without a bridge, the sync endpoint reports disconnected, writes nothing."""
    from app.routers import api
    identity = identity_rw()
    result = api.sync_parameters("proj_001", identity)
    assert result["synced"] is False and result["liveFusion"] is False
    assert parameters.list_parameters("proj_001")["total"] == 0


def identity_rw():
    from app.auth import identity_for_user
    return identity_for_user("usr_admin")


# ---- §8 acceptance tests (quality pass) ----

def test_internal_to_display_unit_conversion(fresh_db):
    from app.services import units
    # Fusion internal cm -> declared mm
    assert units.to_display(1.2, "mm") == (pytest.approx(12.0), "mm")
    assert units.to_display(2.54, "in") == pytest.approx((1.0, "in"))
    # angle: internal rad -> declared deg
    assert units.to_display(0.017453292519943295, "deg") == pytest.approx((1.0, "deg"))
    assert units.to_display(0.785398, "rad") == pytest.approx((0.785398, "rad"))
    # mass: internal kg -> declared g
    assert units.to_display(0.42, "g") == pytest.approx((420.0, "g"))
    # area/volume
    assert units.to_display(1.0, "mm2") == pytest.approx((100.0, "mm2"))
    assert units.to_display(1.0, "mm3") == pytest.approx((1000.0, "mm3"))
    # aliases
    assert units.to_display(2.54, "inches") == pytest.approx((1.0, "in"))


def test_display_to_internal_conversion_roundtrip(fresh_db):
    from app.services import units
    internal, raw_unit = units.to_internal(12.0, "mm")
    assert raw_unit == "cm" and internal == pytest.approx(1.2)
    back, declared = units.to_display(internal, "mm")
    assert declared == "mm" and back == pytest.approx(12.0)
    internal, _ = units.to_internal(30.0, "deg")
    assert internal == pytest.approx(0.5235987755982988)
    # expression builder is unit-correct
    assert units.expression_for(3.5, "mm") == "3.5 mm"
    assert units.expression_for(15.0, "deg") == "15.0 deg"


def test_unit_mismatch_is_surfaced_not_hidden(fresh_db):
    from app.services import units
    warning = units.validate_expression_units("10 deg", "mm")
    assert warning is not None and "deg" in warning and "mm" in warning
    assert units.validate_expression_units("10 mm", "mm") is None


def test_demo_unsupported_and_readonly_cannot_execute(fresh_db):
    engineering.seed_fixtures("proj_001")
    parameters.seed_demo_parameters("proj_001")
    gate = parameters.resolve_executability("proj_001", ["crossmember_thickness", "boreDiameter", "HexNutProfile.d1"])
    # All demo records: none executable
    assert gate["crossmember_thickness"]["executable"] is False
    assert gate["crossmember_thickness"]["reason"] == "DEMO_RECORD"
    assert gate["boreDiameter"]["executable"] is False
    # sketch dimension isn't a user parameter at all
    assert gate["HexNutProfile.d1"]["reason"] == "NOT_SYNCED"
    # commit_executed_changes refuses demo records even if called directly
    updated = parameters.commit_executed_changes(
        "proj_001", [{"name": "crossmember_thickness", "value": 9.9, "unit": "mm"}],
        execution_id="cmd_x", receipt={}, verification="attempted")
    assert updated == []
    row = [i for i in parameters.list_parameters("proj_001")["items"] if i["name"] == "crossmember_thickness"][0]
    assert row["evaluatedValue"] == 4.0 and row["capability"] == "UNSUPPORTED"


def test_calculated_metrics_go_stale_after_geometry_change(fresh_db):
    parameters.sync_calculated_metrics("proj_001", [
        {"name": "mass", "value": 0.42, "unit": "kg", "source": "FUSION_PHYSICAL_PROPERTIES",
         "revision_id": "rev_001", "scope": "last body", "provenance": "PhysicalProperties"},
    ], model_id="modelA", revision_id="rev_001")
    metrics = parameters.list_metrics("proj_001")
    assert metrics[0]["status"] == "COMPUTED" and metrics[0]["revisionId"] == "rev_001"
    stale_count = parameters.invalidate_metrics("proj_001")
    assert stale_count == 1
    assert parameters.list_metrics("proj_001")[0]["status"] == "STALE"


def test_dependency_closure_multi_level_and_cross_component(fresh_db):
    parameters.sync_parameters("proj_001", _extraction([
        _user_row("master", "10 mm", 10.0, dependents=["mid"]),
        _user_row("mid", "master / 2", 5.0, deps=["master"], dependents=["leaf"]),
        {"type": "sketch", "nativeType": "SketchDimension", "name": "leaf", "expression": "mid * 2",
         "value": 10.0, "unit": "mm", "componentPath": "Bracket:1", "feature": "S1",
         "comment": "", "favorite": False, "deps": ["mid"], "dependents": []},
    ]))
    listing = parameters.list_parameters("proj_001")
    master = [i for i in listing["items"] if i["name"] == "master"][0]
    detail = parameters.parameter_detail(master["id"])
    edges = detail["dependencyEdges"]
    downstream = [e for e in edges if e["direction"] == "downstream"]
    resolved = [e for e in downstream if e["resolved"]]
    # master -> mid -> leaf(Bracket:1) is a 2-hop cross-component path
    assert any(e["to"] == "mid" and e["resolved"] for e in resolved)
    assert any(e["to"] == "leaf" and e.get("toComponent") == "Bracket:1" for e in edges)
    # every edge is API-sourced, never LLM-invented
    assert all(e["source"] == "FUSION_API" for e in edges)


def test_requirement_links_are_persisted_and_traceable(fresh_db):
    engineering.seed_fixtures("proj_001")
    parameters.seed_demo_parameters("proj_001")
    listing = parameters.list_parameters("proj_001")
    thickness = [i for i in listing["items"] if i["name"] == "crossmember_thickness"][0]
    detail = parameters.parameter_detail(thickness["id"])
    assert isinstance(detail["linkedRequirements"], list)
    links = detail["linksPersisted"]
    # persisted link rows exist for every heuristic match
    from app.db import fetch_one
    count = fetch_one(
        "SELECT COUNT(*) AS n FROM parameter_links WHERE parameter_id = ? AND status = 'HEURISTIC'",
        (thickness["id"],),
    )["n"]
    assert count == links


def test_live_sync_retires_demo_records_no_duplicate_mixing(fresh_db):
    """Spec §3: demo records must never mix with live records as a fake model —
    the duplicated 'Extrude1.distance' failure mode."""
    parameters.seed_demo_parameters("proj_001")  # model_id='demo', includes Extrude1.distance
    live = parameters.sync_parameters("proj_001", _extraction([
        _user_row("thickness", "3.5 mm", 3.5, deps=["wallStd"], dependents=["Extrude1.distance"]),
        {"type": "feature", "nativeType": "ExtrudeFeature", "name": "Extrude1.distance", "expression": "12 mm",
         "value": 12.0, "unit": "mm", "componentPath": "root", "feature": "Extrude1",
         "comment": "", "favorite": False, "deps": [], "dependents": []},
    ]))
    assert live["demoRecordsRetired"] >= 1
    listing = parameters.list_parameters("proj_001", page_size=500)
    names = [i["name"] for i in listing["items"]]
    assert names.count("Extrude1.distance") == 1  # exactly one — no demo/live mix
    assert all(i["origin"] == "LIVE_FUSION" for i in listing["items"])
