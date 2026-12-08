"""GCISE tests (spec §17). MOCKED — isolation is honestly ISOLATION_UNAVAILABLE
until the bridge supports document copies."""
from __future__ import annotations

from unittest.mock import patch

from app.services import geometry_simulation as gs
from app.services import parameters


def _seed():
    parameters.sync_parameters("proj_001", {"document": "t", "designType": "x", "rows": [
        {"type": "user", "nativeType": "UserParameter", "name": "thickness", "expression": "4 mm",
         "value": 4.0, "unit": "mm", "componentPath": "", "feature": "", "comment": "",
         "favorite": False, "deps": [], "dependents": []},
    ]})


def test_simulation_reports_isolation_unavailable_and_never_touches_original(fresh_db):
    _seed()
    from app.services import engineering
    engineering.seed_fixtures("proj_001")
    with patch.object(gs, "graph") as mock_graph:
        mock_graph.build_and_sync.return_value = {"nodes": 5, "edges": 3, "revision": "rev_x", "syncedAt": "t"}
        report = gs.run_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm"}], actor="test")
    assert report["isolation"]["status"] == "ISOLATION_UNAVAILABLE"
    assert report["isolation"]["sourceDocumentUnchanged"] is True
    assert report["geometryComparison"]["status"] == "NOT_RUN"
    assert report["interference"]["status"] == "NOT_COMPUTED"
    # Baseline WAS captured (read-only, measured where Fusion is live)
    assert "baseline" in report and "integrity" in report["baseline"]
    sim = gs.get_simulation(report["simulationId"])
    assert sim["state"] == "ISOLATION_UNAVAILABLE"
    assert any(h["state"] == "ISOLATION_UNAVAILABLE" for h in sim["stateHistory"])
    # Parameter untouched at 4 mm — the original document was never modified
    item = [i for i in parameters.list_parameters("proj_001")["items"] if i["name"] == "thickness"][0]
    assert item["evaluatedValue"] == 4.0


def test_requirement_violations_surfaced_in_simulation(fresh_db):
    from app.services import engineering
    engineering.seed_fixtures("proj_001")
    _seed()
    with patch.object(gs, "graph") as mock_graph:
        mock_graph.build_and_sync.return_value = {"nodes": 5, "edges": 3, "revision": "rev_x", "syncedAt": "t"}
        report = gs.run_simulation("proj_001", [{"name": "thickness", "value": 0.5, "unit": "mm"}])
    assert report["requirementEvaluation"]["blocked"] is True
    assert any("blocked" in a.lower() for a in report["recommendedActions"])


def test_simulation_persisted_and_listed(fresh_db):
    _seed()
    with patch.object(gs, "graph") as mock_graph:
        mock_graph.build_and_sync.return_value = {"nodes": 5, "edges": 3, "revision": "rev_x", "syncedAt": "t"}
        report = gs.run_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm"}])
    listing = gs.list_simulations("proj_001")
    assert any(item["id"] == report["simulationId"] for item in listing)
    discarded = gs.discard_simulation(report["simulationId"])
    assert discarded["discarded"] is True
    sim = gs.get_simulation(report["simulationId"])
    assert sim["state"] == "DISCARDED"


# ---------------------------------- verified-isolation integration (Task 9)

from app.services import fusion
from tests.test_document_isolation import FakeIsolationAdapter


def test_simulation_with_verified_isolation_runs_against_copy(fresh_db):
    from app.services import engineering, fusion_document_isolation as fdi
    engineering.seed_fixtures("proj_001")
    _seed()
    adapter = FakeIsolationAdapter()
    with patch.object(gs, "graph") as mock_graph, \
            patch.object(fusion, "get_adapter", lambda: adapter):
        mock_graph.build_and_sync.return_value = {"nodes": 5, "edges": 3, "revision": "rev_x", "syncedAt": "t"}
        report = gs.run_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm"}], actor="test")
    assert report["isolation"]["status"] == "ISOLATION_VERIFIED"
    assert report["isolation"]["copyDocument"]["name"].startswith("SIM_sim_")
    assert report["geometryComparison"]["status"] == "MEASURED"
    assert report["massComparison"]["status"] == "MEASURED"
    assert report["massComparison"]["measuredAfter"]["measured"] is True
    sim = gs.get_simulation(report["simulationId"])
    assert sim["state"] == "COMPLETED"
    # copy lifecycle: verified then closed after simulation (spec §10, §15 #33)
    copy = fdi.get_copy(report["simulationId"])
    assert copy["copyStatus"] == "CLOSED"
    assert copy["isolationStatus"] == "ISOLATION_VERIFIED"


def test_write_identity_guard(fresh_db):
    """Every write during simulation resolves the COPY identity explicitly
    and never targets the source document (spec §11, Review Focus 5)."""
    from app.services import engineering
    engineering.seed_fixtures("proj_001")
    _seed()
    adapter = FakeIsolationAdapter()
    with patch.object(gs, "graph") as mock_graph, \
            patch.object(fusion, "get_adapter", lambda: adapter):
        mock_graph.build_and_sync.return_value = {"nodes": 5, "edges": 3, "revision": "rev_x", "syncedAt": "t"}
        report = gs.run_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm"}])
    write_ops = [e for e in adapter.envelopes if e["operation"] == "document_set_parameter"]
    assert write_ops, "simulation must apply changes against the copy"
    for envelope in write_ops:
        assert envelope["parameters"]["document"].startswith("SIM_sim_")
        assert envelope["parameters"]["document"] != adapter.document
    # the mass recompute switches foreground but never writes to the source
    write_ops_on_source = [e for e in adapter.envelopes
                           if e["operation"] == "document_set_parameter"
                           and e["parameters"].get("document") == adapter.document]
    assert not write_ops_on_source


def test_partial_isolation_blocks_writes(fresh_db):
    from app.services import engineering
    engineering.seed_fixtures("proj_001")
    _seed()
    adapter = FakeIsolationAdapter(copy_counts_override={"components": 3, "occurrences": 4,
                                                         "bodies": 9, "sketches": 5,
                                                         "features": 6, "userParameters": 2,
                                                         "joints": 1, "timelineItems": 8})
    with patch.object(gs, "graph") as mock_graph, \
            patch.object(fusion, "get_adapter", lambda: adapter):
        mock_graph.build_and_sync.return_value = {"nodes": 5, "edges": 3, "revision": "rev_x", "syncedAt": "t"}
        report = gs.run_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm"}])
    assert report["isolation"]["status"] == "ISOLATION_PARTIAL"
    assert report["geometryComparison"]["status"] != "MEASURED"
    sim_writes = [e for e in adapter.envelopes
                  if e["operation"] == "document_set_parameter"
                  and not e["parameters"]["document"].endswith("_MUTTEST")]
    assert not sim_writes


# --------------------------- parameter resolution gate (Task 2, spec §4)

from app.services import parameters as parameters_mod


def _patch_listing(items):
    return patch.object(parameters_mod, "list_parameters",
                        lambda project_id, **kw: {"items": items, "total": len(items)})


def _patch_exec(result=None):
    return patch.object(parameters_mod, "resolve_executability",
                        lambda project_id, names: result or {})


def test_resolve_change_target_happy_path():
    from app.services import geometry_simulation as gs
    row = {"id": "p1", "name": "RearCrossmemberThickness", "expression": "4 mm",
           "evaluatedValue": 4.0, "unit": "mm", "capability": "READ_WRITE",
           "componentPath": "root/RearCrossmember", "origin": "LIVE_FUSION"}
    with _patch_listing([row]), _patch_exec():
        result = gs.resolve_change_target("proj_001", [
            {"name": "RearCrossmemberThickness", "value": 3, "unit": "mm", "fromValue": 4}])
    assert result["blocked"] is False
    assert len(result["resolved"]) == 1
    assert result["resolved"][0]["parameterId"] == "p1"
    assert result["resolved"][0]["currentValue"] == 4.0


def test_resolve_change_target_missing_parameter():
    from app.services import geometry_simulation as gs
    with _patch_listing([]), _patch_exec():
        result = gs.resolve_change_target("proj_001", [{"name": "Ghost", "value": 3, "unit": "mm"}])
    assert result["blocked"] is True
    assert "not found" in result["reasons"][0]


def test_resolve_change_target_unit_mismatch():
    from app.services import geometry_simulation as gs
    row = {"id": "p1", "name": "t", "expression": "4 mm", "evaluatedValue": 4.0,
           "unit": "mm", "capability": "READ_WRITE"}
    with _patch_listing([row]), _patch_exec():
        result = gs.resolve_change_target("proj_001", [{"name": "t", "value": 3, "unit": "cm"}])
    assert result["blocked"] is True
    assert "unit" in result["reasons"][0].lower()


def test_resolve_change_target_current_value_mismatch():
    from app.services import geometry_simulation as gs
    row = {"id": "p1", "name": "t", "expression": "5 mm", "evaluatedValue": 5.0,
           "unit": "mm", "capability": "READ_WRITE"}
    with _patch_listing([row]), _patch_exec():
        result = gs.resolve_change_target("proj_001", [
            {"name": "t", "value": 3, "unit": "mm", "fromValue": 4}])
    assert result["blocked"] is True
    assert "expected" in result["reasons"][0].lower()


def test_resolve_change_target_non_editable():
    """READ_ONLY + live origin = model parameter: allowed for simulation only.
    READ_ONLY without a live origin (demo/derived) stays blocked entirely."""
    from app.services import geometry_simulation as gs
    row = {"id": "p1", "name": "t", "expression": "4 mm", "evaluatedValue": 4.0,
           "unit": "mm", "capability": "READ_ONLY", "origin": "LIVE_FUSION"}
    with _patch_listing([row]), _patch_exec():
        result = gs.resolve_change_target("proj_001", [{"name": "t", "value": 3, "unit": "mm"}])
    assert result["blocked"] is False
    assert result["resolved"][0]["simulationOnly"] is True
    assert result["resolved"][0]["productionCapability"] == "READ_ONLY"


def test_resolve_change_target_duplicate_names():
    from app.services import geometry_simulation as gs
    rows = [{"id": "a", "name": "thickness", "expression": "4 mm", "evaluatedValue": 4.0,
             "unit": "mm", "capability": "READ_WRITE", "componentPath": "root/Bracket"},
            {"id": "b", "name": "thickness", "expression": "2 mm", "evaluatedValue": 2.0,
             "unit": "mm", "capability": "READ_WRITE", "componentPath": "root/Cover"}]
    with _patch_listing(rows), _patch_exec():
        ambiguous = gs.resolve_change_target("proj_001", [{"name": "thickness", "value": 3, "unit": "mm"}])
        assert ambiguous["blocked"] is True
        assert "duplicate" in ambiguous["reasons"][0].lower()
        resolved = gs.resolve_change_target("proj_001", [
            {"name": "thickness", "value": 3, "unit": "mm", "component": "Bracket"}])
    assert resolved["blocked"] is False
    assert resolved["resolved"][0]["parameterId"] == "a"


def test_resolve_change_target_stale_revision_blocks():
    from app.services import geometry_simulation as gs
    row = {"id": "p1", "name": "t", "expression": "4 mm", "evaluatedValue": 4.0,
           "unit": "mm", "capability": "READ_WRITE"}
    with _patch_listing([row]), _patch_exec({"t": {"executable": False, "reason": "STALE_REVISION"}}):
        result = gs.resolve_change_target("proj_001", [{"name": "t", "value": 3, "unit": "mm"}])
    assert result["blocked"] is True
    assert "STALE" in result["reasons"][0]


# ---------------------------------- baseline v2 (Task 3, spec §5)

def test_baseline_v2_captures_parameters_features_and_bodies(fresh_db):
    from app.services import engineering
    engineering.seed_fixtures("proj_001")
    _seed()
    adapter = FakeIsolationAdapter()
    with patch.object(gs, "graph") as mock_graph, \
            patch.object(fusion, "get_adapter", lambda: adapter):
        mock_graph.build_and_sync.return_value = {"nodes": 5, "edges": 3, "revision": "rev_x", "syncedAt": "t"}
        created = gs.create_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm", "fromValue": 4}])
        baseline = gs.capture_baseline(created["simulationId"], "proj_001")
    snap = baseline.get("parameterSnapshot") or {}
    assert snap.get("resolved") and snap["resolved"][0]["name"] == "thickness"
    assert snap["resolved"][0]["currentValue"] == 4.0
    fh = baseline.get("featureHealth") or {}
    assert fh.get("features") and fh["features"][0]["health"] == "PASSED"
    bg = baseline.get("bodyGeometry") or []
    assert bg and bg[0]["faceCount"] == 6 and bg[0]["isSolid"] is True


def test_baseline_v2_degrades_without_live_fusion(fresh_db):
    _seed()
    with patch.object(gs, "graph") as mock_graph:
        mock_graph.build_and_sync.return_value = {"nodes": 5, "edges": 3, "revision": "rev_x", "syncedAt": "t"}
        created = gs.create_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm"}])
        baseline = gs.capture_baseline(created["simulationId"], "proj_001")
    assert (baseline.get("featureHealth") or {}).get("status") == "NOT_COMPUTED"
    assert (baseline.get("bodyGeometry") or {}).get("status") == "NOT_COMPUTED"
    # parameter snapshot still resolvable from the synced listing (DB, not live)
    snap = baseline.get("parameterSnapshot") or {}
    assert snap.get("resolved")


# --------------- apply + re-read verification + feature health (Task 4, spec §7-8)

def test_verified_path_re_reads_parameter_and_reports_verification(fresh_db):
    from app.services import engineering
    engineering.seed_fixtures("proj_001")
    _seed()
    adapter = FakeIsolationAdapter()
    with patch.object(gs, "graph") as mock_graph, \
            patch.object(fusion, "get_adapter", lambda: adapter):
        mock_graph.build_and_sync.return_value = {"nodes": 5, "edges": 3, "revision": "rev_x", "syncedAt": "t"}
        report = gs.run_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm", "fromValue": 4}])
    iso = report["isolation"]
    assert iso["status"] == "ISOLATION_VERIFIED"
    applied = iso["appliedChanges"]
    assert applied and applied[0]["verification"]["verified"] is True
    assert applied[0]["verification"]["actual"] == "3 mm"
    assert applied[0]["verification"]["requested"] == "3 mm"


def test_reread_mismatch_blocks_change_as_unverified(fresh_db):
    from app.services import engineering
    engineering.seed_fixtures("proj_001")
    _seed()
    adapter = FakeIsolationAdapter(reread_mismatch=True)
    with patch.object(gs, "graph") as mock_graph, \
            patch.object(fusion, "get_adapter", lambda: adapter):
        mock_graph.build_and_sync.return_value = {"nodes": 5, "edges": 3, "revision": "rev_x", "syncedAt": "t"}
        report = gs.run_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm"}])
    iso = report["isolation"]
    assert iso["appliedChanges"] == []
    blocked = iso["blockedChanges"]
    assert blocked and blocked[0]["reason"].startswith("PARAMETER_WRITE_UNVERIFIED")
    # honest report: geometry cannot be claimed as a simulated change
    assert report["geometryComparison"]["status"] != "MEASURED"


def test_simulated_feature_health_reported(fresh_db):
    from app.services import engineering
    engineering.seed_fixtures("proj_001")
    _seed()
    adapter = FakeIsolationAdapter()
    with patch.object(gs, "graph") as mock_graph, \
            patch.object(fusion, "get_adapter", lambda: adapter):
        mock_graph.build_and_sync.return_value = {"nodes": 5, "edges": 3, "revision": "rev_x", "syncedAt": "t"}
        report = gs.run_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm"}])
    sfh = report.get("simulatedFeatureHealth") or {}
    assert sfh.get("features") and sfh["features"][0]["health"] in {"PASSED", "WARNING", "FAILED"}
    assert sfh.get("healthCounts")


# ------------- simulated geometry extraction + comparisons (Task 5, spec §9-11)

def _adapter_with_simulated_geometry(*, changed=True):
    adapter = FakeIsolationAdapter()
    # source body detail (document_inspect_bodies on the source)
    adapter.bodies_detail = [{"name": "Body1", "nativeId": "tok1", "volume_cm3": 100.0,
                              "area_cm2": 50.0, "bbox_mm": [250.0, 120.0, 8.0],
                              "faceCount": 6, "edgeCount": 12, "isSolid": True,
                              "material": "Steel"}]
    # scoped mass on the source
    adapter.scoped_override = {"bodies": [{"label": "root/Body1", "mass_kg": 1.0,
                                           "volume_cm3": 100.0, "area_cm2": 50.0,
                                           "cog_cm": [1.0, 2.0, 0.0],
                                           "bbox_mm": [250.0, 120.0, 8.0],
                                           "nativeId": "tok1"}]}
    if changed:
        adapter.simulated_bodies_override = [{"name": "Body1", "nativeId": "tok1c",
                                              "volume_cm3": 75.0, "area_cm2": 45.0,
                                              "bbox_mm": [250.0, 120.0, 6.0],
                                              "faceCount": 6, "edgeCount": 12,
                                              "isSolid": True, "material": "Steel"}]
        adapter.simulated_scoped_override = {"bodies": [{"label": "root/Body1",
                                                         "mass_kg": 0.75,
                                                         "volume_cm3": 75.0,
                                                         "area_cm2": 45.0,
                                                         "cog_cm": [1.0, 2.0, 0.0],
                                                         "bbox_mm": [250.0, 120.0, 6.0],
                                                         "nativeId": "tok1c"}]}
    return adapter


def test_body_and_assembly_comparison_measured(fresh_db):
    from app.services import engineering
    engineering.seed_fixtures("proj_001")
    _seed()
    adapter = _adapter_with_simulated_geometry(changed=True)
    with patch.object(gs, "graph") as mock_graph, \
            patch.object(fusion, "get_adapter", lambda: adapter):
        mock_graph.build_and_sync.return_value = {"nodes": 5, "edges": 3, "revision": "rev_x", "syncedAt": "t"}
        report = gs.run_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm"}])
    body_cmp = report["geometryComparison"]["bodyComparison"]
    assert body_cmp["status"] == "MEASURED"
    row = body_cmp["bodies"][0]
    assert row["volumeDelta_cm3"] == -25.0
    assert row["areaDelta_cm2"] == -5.0
    assert row["faceCountDelta"] == 0 and row["edgeCountDelta"] == 0
    assert row["bboxDelta_mm"][2] == -2.0  # thickness 8 -> 6
    asm = report["massComparison"]["assemblyComparison"]
    assert asm["assemblyMassBeforeKg"] == 1.0
    assert asm["assemblyMassAfterKg"] == 0.75
    assert abs(asm["massDeltaKg"] - (-0.25)) < 1e-9
    assert asm["cogDisplacementCm"] == 0.0


def test_geometry_unchanged_reports_unchanged(fresh_db):
    from app.services import engineering
    engineering.seed_fixtures("proj_001")
    _seed()
    adapter = _adapter_with_simulated_geometry(changed=False)
    with patch.object(gs, "graph") as mock_graph, \
            patch.object(fusion, "get_adapter", lambda: adapter):
        mock_graph.build_and_sync.return_value = {"nodes": 5, "edges": 3, "revision": "rev_x", "syncedAt": "t"}
        report = gs.run_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm"}])
    body_cmp = report["geometryComparison"]["bodyComparison"]
    assert body_cmp["status"] == "UNCHANGED"
    assert report["geometryComparison"]["status"] == "MEASURED"


# ------- impact subgraph + report A-G + final integrity gate (Task 6, spec §12-14)

def test_report_sections_and_impact_subgraph(fresh_db):
    from app.services import engineering
    engineering.seed_fixtures("proj_001")
    _seed()
    adapter = _adapter_with_simulated_geometry(changed=True)
    with patch.object(gs, "graph") as mock_graph, \
            patch.object(fusion, "get_adapter", lambda: adapter):
        mock_graph.build_and_sync.return_value = {"nodes": 5, "edges": 3, "revision": "rev_x", "syncedAt": "t"}
        report = gs.run_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm"}])
    eir = report["engineeringImpactReport"]
    for section in ("changeRequest", "isolation", "geometry", "massProperties",
                    "engineeringImpact", "verification", "recommendations"):
        assert section in eir, f"impact report missing section {section} (spec §13)"
    assert eir["changeRequest"]["actualSimulatedValue"] == "3 mm"
    assert eir["isolation"]["sourceDocumentUnchanged"] is True
    sub = report["impactSubgraph"]
    assert sub["seedParameters"] == ["thickness"]
    assert set(sub["labels"].keys()) >= {"VERIFIED_NATIVE", "HEURISTIC", "NOT_RUN"}
    assert sub["affectedFeatures"][0]["causalLink"] == "NOT_RUN"


def test_source_drift_fails_simulation(fresh_db):
    from app.services import engineering, fusion_document_isolation as fdi
    engineering.seed_fixtures("proj_001")
    _seed()
    adapter = _adapter_with_simulated_geometry(changed=True)
    adapter.drift_after_writes = True  # drift only inspects AFTER the copy write
    adapter.drift_delta = {"bodies": 99}
    with patch.object(gs, "graph") as mock_graph, \
            patch.object(fusion, "get_adapter", lambda: adapter):
        mock_graph.build_and_sync.return_value = {"nodes": 5, "edges": 3, "revision": "rev_x", "syncedAt": "t"}
        report = gs.run_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm"}])
    assert report["sourceIntegrityVerification"]["status"] == "SOURCE_REVISION_STALE"
    sim = gs.get_simulation(report["simulationId"])
    assert sim["state"] == "FAILED"
    # evidence preserved: the copy is NOT closed/discarded when the gate fails
    copy = fdi.get_copy(report["simulationId"])
    assert copy["copyStatus"] != "CLOSED"


def test_resolve_change_target_allows_live_model_parameter_for_simulation():
    """Model parameters (sketch dims) are READ_ONLY for production execution on
    the original, but Fusion reports them parametric/editable — simulation in
    the isolated copy is allowed and flagged simulationOnly (spec §4)."""
    from app.services import geometry_simulation as gs
    row = {"id": "d3", "name": "d3", "expression": "4 mm", "evaluatedValue": 4.0,
           "unit": "mm", "capability": "READ_ONLY", "origin": "LIVE_FUSION",
           "componentPath": "root/sub:1"}
    with _patch_listing([row]), _patch_exec():
        result = gs.resolve_change_target("proj_001", [
            {"name": "d3", "value": 3, "unit": "mm", "fromValue": 4}])
    assert result["blocked"] is False
    assert result["resolved"][0]["simulationOnly"] is True
    assert result["resolved"][0]["productionCapability"] == "READ_ONLY"


def test_resolve_change_target_still_blocks_non_live_readonly():
    from app.services import geometry_simulation as gs
    row = {"id": "x", "name": "derived", "expression": "4 mm", "evaluatedValue": 4.0,
           "unit": "mm", "capability": "READ_ONLY", "origin": "DEMO"}
    with _patch_listing([row]), _patch_exec():
        result = gs.resolve_change_target("proj_001", [{"name": "derived", "value": 3, "unit": "mm"}])
    assert result["blocked"] is True


def test_body_detail_not_computed_for_occurrence_bodies(fresh_db):
    """Assemblies keep bodies in occurrence components, not root: body-detail
    comparison must report NOT_COMPUTED honestly, never UNCHANGED (spec §10.5)."""
    from app.services import engineering
    engineering.seed_fixtures("proj_001")
    _seed()
    adapter = FakeIsolationAdapter()
    adapter.bodies_detail = []  # root has no bodies (assembly design), source and copy
    with patch.object(gs, "graph") as mock_graph, \
            patch.object(fusion, "get_adapter", lambda: adapter):
        mock_graph.build_and_sync.return_value = {"nodes": 5, "edges": 3, "revision": "rev_x", "syncedAt": "t"}
        report = gs.run_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm"}])
    bc = report["geometryComparison"]["bodyComparison"]
    assert bc["status"] == "NOT_COMPUTED"
    assert "occurrence" in bc["reason"].lower()
    # the measured mass evidence still stands
    assert report["massComparison"]["status"] == "MEASURED"


# ------------------ AGSIE spatial integration (Task 3, spec §15-17, §26-28)

def _spatial_adapter():
    adapter = _adapter_with_simulated_geometry(changed=True)
    adapter.assembly_bodies_source = [
        {"occurrencePath": "root/mainbody:1", "occurrenceName": "mainbody:1",
         "bodyName": "Body1", "nativeId": "tok1", "volume_cm3": 100.0, "area_cm2": 50.0,
         "mass_kg": 1.0, "cog_cm": [1.0, 2.0, 0.0], "bbox_cm": [0, 0, 0, 10, 10, 10],
         "faceCount": 6, "edgeCount": 12, "isSolid": True, "geometrySignature": "s1"},
        {"occurrencePath": "root/cover:1", "occurrenceName": "cover:1",
         "bodyName": "Cover", "nativeId": "tok2", "volume_cm3": 20.0, "area_cm2": 40.0,
         "mass_kg": 0.2, "cog_cm": [8.0, 2.0, 0.0], "bbox_cm": [8, 0, 0, 16, 10, 10],
         "faceCount": 6, "edgeCount": 12, "isSolid": True, "geometrySignature": "s2"},
        {"occurrencePath": "root/far:1", "occurrenceName": "far:1",
         "bodyName": "Far", "nativeId": "tok3", "volume_cm3": 5.0, "area_cm2": 10.0,
         "mass_kg": 0.05, "cog_cm": [100.0, 2.0, 0.0], "bbox_cm": [95, 0, 0, 105, 10, 10],
         "faceCount": 6, "edgeCount": 12, "isSolid": True, "geometrySignature": "s3"},
    ]
    adapter.simulated_assembly_override = [
        {"occurrencePath": "root/mainbody:1", "occurrenceName": "mainbody:1",
         "bodyName": "Body1", "nativeId": "tok1c", "volume_cm3": 75.0, "area_cm2": 45.0,
         "mass_kg": 0.75, "cog_cm": [1.0, 2.0, 0.0], "bbox_cm": [0, 0, 0, 10, 10, 10],
         "faceCount": 6, "edgeCount": 12, "isSolid": True, "geometrySignature": "s1c"},
        {"occurrencePath": "root/cover:1", "occurrenceName": "cover:1",
         "bodyName": "Cover", "nativeId": "tok2c", "volume_cm3": 20.0, "area_cm2": 40.0,
         "mass_kg": 0.2, "cog_cm": [8.0, 2.0, 0.0], "bbox_cm": [7, 0, 0, 15, 10, 10],
         "faceCount": 6, "edgeCount": 12, "isSolid": True, "geometrySignature": "s2"},
        {"occurrencePath": "root/far:1", "occurrenceName": "far:1",
         "bodyName": "Far", "nativeId": "tok3c", "volume_cm3": 5.0, "area_cm2": 10.0,
         "mass_kg": 0.05, "cog_cm": [100.0, 2.0, 0.0], "bbox_cm": [95, 0, 0, 105, 10, 10],
         "faceCount": 6, "edgeCount": 12, "isSolid": True, "geometrySignature": "s3"},
    ]
    adapter.interference_baseline = [{"bodyOne": "Body1", "occurrenceOne": "mainbody:1",
                                      "bodyTwo": "Cover", "occurrenceTwo": "cover:1",
                                      "volume_cm3": 1.0}]
    adapter.interference_simulated = [{"bodyOne": "Body1", "occurrenceOne": "mainbody:1",
                                       "bodyTwo": "Cover", "occurrenceTwo": "cover:1",
                                       "volume_cm3": 3.0}]
    adapter.clearance_values = [5.0, 2.0]  # baseline 5 mm -> simulated 2 mm
    return adapter


def test_spatial_intelligence_phase_reports_all_layers(fresh_db):
    import json as _json
    from app import db
    from app.services import engineering
    engineering.seed_fixtures("proj_001")
    _seed()
    db.execute("INSERT INTO protected_interfaces (id, project_id, interface_type,"
               " entity_pair_json, min_clearance_mm, tolerance_mm, status, created_at)"
               " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
               ("iface_t3", "proj_001", "clearance",
                _json.dumps({"one": {"occurrence": "mainbody:1", "body": "Body1"},
                             "two": {"occurrence": "cover:1", "body": "Cover"}}),
                3.0, 0.2, "CONFIRMED", "2026-12-08T00:00:00Z"))
    adapter = _spatial_adapter()
    with patch.object(gs, "graph") as mock_graph, \
            patch.object(fusion, "get_adapter", lambda: adapter):
        mock_graph.build_and_sync.return_value = {"nodes": 5, "edges": 3, "revision": "rev_x", "syncedAt": "t"}
        report = gs.run_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm"}])
    sp = report.get("spatialIntelligence") or {}
    assert sp["coverage"]["bodiesExtracted"] == 3 and sp["coverage"]["complete"] is True
    mapping = sp["sourceToCopyMapping"]
    assert mapping["matches"] and all(
        m["confidence"] in {"EXACT_NATIVE", "VERIFIED_STRUCTURAL", "GEOMETRIC_MATCH"}
        for m in mapping["matches"])
    candidates = sp["candidates"]
    assert (candidates["baseline"] or candidates["simulated"]) and all(
        p["status"] == "POTENTIAL_INTERACTION"
        for p in candidates["baseline"] + candidates["simulated"])
    pairs = {tuple(sorted(p["pair"])): p for p in sp["interferencePairs"]}
    assert pairs[("cover:1", "mainbody:1")]["classification"] == "INCREASED_INTERFERENCE"
    cl = sp["clearanceResults"][0]
    assert cl["classification"] == "FAILED"  # 2 mm < required 3 mm
    assert sp["writeOutcome"] == "VERIFIED_CHANGE"
    body_rows = sp["bodyComparison"]["bodies"]
    changed = [b for b in body_rows if b.get("status") == "CHANGED"]
    assert changed and changed[0]["volumeDelta_cm3"] == -25.0


def test_unverified_write_classified_reconciliation_required(fresh_db):
    from app.services import engineering
    engineering.seed_fixtures("proj_001")
    _seed()
    adapter = _spatial_adapter()
    adapter.reread_mismatch = True
    with patch.object(gs, "graph") as mock_graph, \
            patch.object(fusion, "get_adapter", lambda: adapter):
        mock_graph.build_and_sync.return_value = {"nodes": 5, "edges": 3, "revision": "rev_x", "syncedAt": "t"}
        report = gs.run_simulation("proj_001", [{"name": "thickness", "value": 3, "unit": "mm"}])
    sp = report.get("spatialIntelligence") or {}
    assert sp["writeOutcome"] == "RECONCILIATION_REQUIRED"
