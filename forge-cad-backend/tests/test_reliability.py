"""Execution reliability + scoped mass properties tests (spec §12).
All MOCKED — live Fusion execution was verified separately."""
from __future__ import annotations

from app.services import parameters, reconciliation


def _seed(project_id="proj_001"):
    parameters.sync_parameters(project_id, {"document": "t", "designType": "x", "rows": [
        {"type": "user", "nativeType": "UserParameter", "name": "thickness", "expression": "4 mm",
         "value": 4.0, "unit": "mm", "componentPath": "", "feature": "", "comment": "",
         "favorite": False, "deps": [], "dependents": []},
    ]})


def test_state_transitions_persisted(fresh_db):
    reconciliation.transition("exec_t1", "EXECUTING", batch_id="b1", note="start")
    reconciliation.transition("exec_t1", "APPLIED_UNVERIFIED", batch_id="b1", note="receipt lost")
    reconciliation.transition("exec_t1", "VERIFIED", batch_id="b1", note="reconciled")
    history = reconciliation.state_history("exec_t1")
    assert [h["to"] for h in history] == ["EXECUTING", "APPLIED_UNVERIFIED", "VERIFIED"]
    assert reconciliation.current_state("exec_t1") == "VERIFIED"


def test_reconcile_classifies_landed_changes(fresh_db):
    """Receipt FAILED but the write landed → VERIFIED (never 'nothing changed')."""
    _seed()
    changes = [{"name": "thickness", "value": 3.5, "unit": "mm"}]
    receipt = {"status": "FAILED", "errors": ["helper crashed"]}
    # Simulate the actual document: expression already 3.5 mm
    from unittest.mock import patch
    with patch("app.services.reconciliation.fusion") as mock_fusion:
        adapter = mock_fusion.get_adapter.return_value
        adapter.status.return_value = {"liveFusion": True}
        adapter.execute.return_value = {"status": "COMPLETED", "result": {"rows": [
            {"type": "user", "name": "thickness", "expression": "3.5 mm", "value": 3.5}]}}
        outcome = reconciliation.reconcile("proj_001", "exec_x", "b_x", changes, receipt)
    assert outcome["state"] == "VERIFIED"
    assert outcome["changes"][0]["status"] == "APPLIED"
    assert outcome["changes"][0]["previous"] == "4 mm"


def test_reconcile_classifies_no_change(fresh_db):
    _seed()
    changes = [{"name": "thickness", "value": 3.5, "unit": "mm"}]
    from unittest.mock import patch
    with patch("app.services.reconciliation.fusion") as mock_fusion:
        adapter = mock_fusion.get_adapter.return_value
        adapter.status.return_value = {"liveFusion": True}
        adapter.execute.return_value = {"status": "COMPLETED", "result": {"rows": [
            {"type": "user", "name": "thickness", "expression": "4 mm", "value": 4.0}]}}
        outcome = reconciliation.reconcile("proj_001", "exec_y", "b_y", changes, {})
    assert outcome["state"] == "FAILED_NO_CHANGE"
    assert outcome["changes"][0]["status"] == "NOT_APPLIED"


def test_reconcile_classifies_divergence_and_disconnect(fresh_db):
    _seed()
    # Document diverged: neither intended nor before-state
    from unittest.mock import patch
    with patch("app.services.reconciliation.fusion") as mock_fusion:
        adapter = mock_fusion.get_adapter.return_value
        adapter.status.return_value = {"liveFusion": True}
        adapter.execute.return_value = {"status": "COMPLETED", "result": {"rows": [
            {"type": "user", "name": "thickness", "expression": "9 mm", "value": 9.0}]}}
        outcome = reconciliation.reconcile("proj_001", "exec_z", "b_z",
                                           [{"name": "thickness", "value": 3.5, "unit": "mm"}], {})
    assert outcome["state"] == "VERIFIED"  # document DID change vs before
    assert outcome["changes"][0]["status"] == "DIVERGED"
    # Connector dead → RECONCILIATION_REQUIRED, never assumed unchanged
    with patch("app.services.reconciliation.fusion") as mock_fusion:
        adapter = mock_fusion.get_adapter.return_value
        adapter.status.return_value = {"liveFusion": False}
        outcome = reconciliation.reconcile("proj_001", "exec_w", "b_w",
                                           [{"name": "thickness", "value": 3.5, "unit": "mm"}], {})
    assert outcome["state"] == "RECONCILIATION_REQUIRED"


def test_rollback_restores_and_verifies(fresh_db):
    _seed()
    from unittest.mock import patch
    changes = [{"name": "thickness", "value": 3.5, "unit": "mm"}]
    with patch("app.services.reconciliation.fusion") as mock_fusion:
        adapter = mock_fusion.get_adapter.return_value
        adapter.status.return_value = {"liveFusion": True}
        adapter.execute.return_value = {"status": "COMPLETED", "document_revision_after": "rev_002",
                                        "result": {"after": {"thickness": {
                                            "expression": "4.0 mm", "value": 4.0,
                                            "rawValue": 0.4, "rawUnit": "cm"}}, "rows": [
                                            {"type": "user", "name": "thickness", "expression": "4.0 mm", "value": 4.0}]}}
        result = reconciliation.rollback("proj_001", "exec_r", changes, batch_id="b_r")
    assert result["rolledBack"] is True and result["state"] == "ROLLED_BACK"
    item = [i for i in parameters.list_parameters("proj_001")["items"] if i["name"] == "thickness"][0]
    assert item["evaluatedValue"] == 4.0  # restored + verified
    history = parameters.parameter_history(item["id"])
    assert history[0]["changedBy"] == "rollback"


def test_rollback_without_before_state_requires_engineer(fresh_db):
    result = reconciliation.rollback("proj_001", "exec_missing",
                                     [{"name": "neverSynced", "value": 1, "unit": "mm"}])
    assert result["rolledBack"] is False
    assert result["state"] == "RECONCILIATION_REQUIRED"
    assert "intervention" in result["reason"].lower()


def test_scoped_mass_recompute_stores_multiplicity_correct_totals(fresh_db):
    """MOCKED: component used twice → occurrence bodies counted individually;
    assembly total = sum over occurrence bodies (not summed definitions)."""
    from unittest.mock import patch
    with patch("app.services.parameters.fusion") as mock_fusion:
        adapter = mock_fusion.get_adapter.return_value
        adapter.status.return_value = {"liveFusion": True}
        adapter.execute.return_value = {"status": "COMPLETED", "document_revision_after": "rev_005",
                                        "result": {"bodies": [
                                            {"label": "root/Plate", "componentPath": "root", "bodyName": "Plate",
                                             "mass_kg": 0.5, "volume_cm3": 60.0},
                                            {"label": "Bracket:1/Body1", "componentPath": "Bracket:1", "bodyName": "Body1",
                                             "mass_kg": 0.1, "volume_cm3": 12.0},
                                            {"label": "Bracket:2/Body1", "componentPath": "Bracket:2", "bodyName": "Body1",
                                             "mass_kg": 0.1, "volume_cm3": 12.0},
                                        ], "componentDefinitions": [
                                            {"component": "Bracket", "mass_kg": 0.1, "volume_cm3": 12.0,
                                             "occurrencesInAssembly": 2},
                                        ], "warnings": []}}
        result = parameters.recompute_metrics("proj_001")
    assert result["recomputed"] is True and result["bodiesMeasured"] == 3
    metrics = {m["name"]: m for m in parameters.list_metrics("proj_001")}
    assembly = metrics["mass::assembly"]
    assert assembly["value"] == 0.7  # 0.5 + 0.1 + 0.1 — multiplicity-correct
    assert assembly["scope"] == "assembly" and assembly["revisionId"] == "rev_005"
    assert metrics["mass::root/Plate"]["scope"].startswith("body:")
    assert metrics["mass::root/Plate"]["status"] == "COMPUTED"


def test_registry_has_scoped_mass_operation(fresh_db):
    from app.services import registry
    registry.validate_operation("mass_properties_scoped", "1.0", {}, [])
    from app.services.fusion import FusionMcpBridgeAdapter
    compile(FusionMcpBridgeAdapter._operation_body("{}", "mass_properties_scoped"), "x", "exec")
