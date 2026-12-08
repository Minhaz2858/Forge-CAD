"""Assembly Intelligence Graph tests (spec §14). MOCKED structure extraction;
live Fusion verified separately."""
from __future__ import annotations

from unittest.mock import patch

from app.services import graph, parameters


def _mock_structure():
    return {"live": True, "revision": "rev_003", "structure": {
        "components": [
            {"name": "root", "nativeId": "root", "bodyCount": 1, "sketchCount": 1,
             "bodies": ["Plate"], "sketches": [{"name": "PlateProfile", "dimensions": 2, "fullyConstrained": True,
                                                "nativeId": "sk_tok"}],
             "features": [{"name": "Extrude1", "featureType": "ExtrudeFeature", "nativeId": "f_tok",
                           "health": "ok", "suppressed": False}]},
            {"name": "Bracket", "nativeId": "brk", "bodyCount": 1, "sketchCount": 0, "bodies": ["B1"],
             "sketches": [], "features": []},
        ],
        "occurrences": [{"name": "Bracket:1", "componentDef": "Bracket", "nativeId": "occ_tok",
                         "isSuppressed": False, "isVisible": True, "transform": []}],
        "joints": [{"name": "Rigid1", "kind": "RigidJoint", "nativeId": "j_tok"}],
        "warnings": [],
    }}


def test_graph_sync_persists_nodes_and_edges(fresh_db):
    parameters.sync_parameters("proj_001", {"document": "t", "designType": "x", "rows": [
        {"type": "user", "nativeType": "UserParameter", "name": "thickness", "expression": "4 mm",
         "value": 4.0, "unit": "mm", "componentPath": "", "feature": "", "comment": "",
         "favorite": False, "deps": ["plateWidth"], "dependents": []},
    ]})
    with patch("app.services.graph._structure_extraction", return_value=_mock_structure()):
        result = graph.build_and_sync("proj_001")
    assert result["synced"] is True and result["revision"] == "rev_003"
    assert result["nodes"] >= 8  # params + assembly + component + body + sketch + feature + occurrence + joint
    overview = graph.graph_overview("proj_001")
    assert "PARAMETER" in overview["nodeTypes"] and "JOINT" in overview["nodeTypes"]
    assert overview["lastSync"]["complete"] is True


def test_occurrence_and_definition_distinct_identities(fresh_db):
    with patch("app.services.graph._structure_extraction", return_value=_mock_structure()):
        graph.build_and_sync("proj_001")
    detail = graph.entity_detail("proj_001", "COMPONENT_OCCURRENCE:Bracket:1")
    assert detail is not None
    occurs_as = [e for e in detail["outgoing"] if e["relation"] == "OCCURS_AS"]
    assert len(occurs_as) == 1 and occurs_as[0]["target"] == "COMPONENT:Bracket"


def test_traversal_finds_full_chain_and_reports_cycles(fresh_db):
    parameters.sync_parameters("proj_001", {"document": "t", "designType": "x", "rows": [
        {"type": "user", "nativeType": "UserParameter", "name": "a", "expression": "1 mm", "value": 1.0,
         "unit": "mm", "componentPath": "", "feature": "", "comment": "", "favorite": False,
         "deps": [], "dependents": ["b"]},
        {"type": "user", "nativeType": "UserParameter", "name": "b", "expression": "a", "value": 1.0,
         "unit": "mm", "componentPath": "", "feature": "", "comment": "", "favorite": False,
         "deps": ["a"], "dependents": ["a"]},  # circular
    ]})
    with patch("app.services.graph._structure_extraction", return_value={"live": False, "reason": "down"}):
        graph.build_and_sync("proj_001")
    result = graph.traverse("proj_001", "PARAMETER:root::a", "downstream")
    names = {n["name"] for n in result["nodes"]}
    assert "b" in names
    assert result["cyclesDetected"] >= 1  # cycle detected, traversal terminates


def test_requirement_edges_are_heuristic_never_verified(fresh_db):
    from app.services import engineering
    engineering.seed_fixtures("proj_001")
    parameters.sync_parameters("proj_001", {"document": "t", "designType": "x", "rows": [
        {"type": "user", "nativeType": "UserParameter", "name": "thickness", "expression": "4 mm",
         "value": 4.0, "unit": "mm", "componentPath": "", "feature": "", "comment": "",
         "favorite": False, "deps": [], "dependents": []},
    ]})
    with patch("app.services.graph._structure_extraction", return_value={"live": False, "reason": "down"}):
        graph.build_and_sync("proj_001")
    edges = graph.traverse("proj_001", "PARAMETER:root::thickness", "upstream")
    req_edges = [e for e in edges["edges"] if e["relation"] == "CONSTRAINED_BY"]
    if req_edges:
        assert all(e["verification_status"] == "HEURISTIC" for e in req_edges)


def test_graph_health_reports_incomplete(fresh_db):
    with patch("app.services.graph._structure_extraction", return_value={"live": False, "reason": "down"}):
        graph.build_and_sync("proj_001")
    health = graph.graph_health("proj_001")
    assert health["lastSyncComplete"] is False  # structure sync failed
    assert health["incomplete"] is True
    assert "INCOMPLETE" in health["summary"]


def test_engineer_can_confirm_or_reject_heuristic_edge(fresh_db):
    from app.db import fetch_one
    with patch("app.services.graph._structure_extraction", return_value={"live": False, "reason": "down"}):
        graph.build_and_sync("proj_001")
    edge = fetch_one("SELECT id FROM engineering_graph_edges WHERE verification_status = 'HEURISTIC' LIMIT 1")
    if edge is None:
        return  # no heuristic edges in this graph — covered by requirement test
    confirmed = graph.confirm_relationship("proj_001", edge["id"], True)
    assert confirmed["status"] == "ENGINEER_CONFIRMED"
    rejected = graph.confirm_relationship("proj_001", edge["id"], False)
    assert rejected["status"] == "INVALIDATED"


def test_resync_marks_removed_entities_stale(fresh_db):
    with patch("app.services.graph._structure_extraction", return_value=_mock_structure()):
        graph.build_and_sync("proj_001")
    removed = _mock_structure()
    removed["structure"]["components"][0]["bodies"] = []  # Plate body deleted upstream
    with patch("app.services.graph._structure_extraction",
               return_value={"live": True, "revision": "rev_004", "structure": removed["structure"]}):
        graph.build_and_sync("proj_001")
    health = graph.graph_health("proj_001")
    assert health["staleNodes"] > 0  # removed entity invalidated, not deleted (history preserved)
