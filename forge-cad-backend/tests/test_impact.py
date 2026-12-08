"""ECIE acceptance tests (spec §10). Mocked/simulated data — no live Fusion:
live simulation capability is honestly reported NOT_RUN (no document-copy support)."""
from __future__ import annotations

from app.services import engineering, impact, parameters


def _row(name, deps=None, dependents=None, ptype="user", component="", feature=None):
    return {
        "type": ptype, "nativeType": "Test", "name": name, "expression": "1 mm",
        "value": 1.0, "unit": "mm", "componentPath": component, "feature": feature,
        "comment": "", "favorite": False, "deps": deps or [], "dependents": dependents or [],
    }


def _seed_chain(project_id="proj_001"):
    """master → mid → leaf (leaf lives in another component)."""
    parameters.sync_parameters(project_id, {"document": "t", "designType": "ParametricDesign", "rows": [
        _row("master", dependents=["mid"]),
        _row("mid", deps=["master"], dependents=["leaf"]),
        _row("leaf", deps=["mid"], ptype="sketch", component="Bracket:1", feature="S1"),
    ]})


def test_direct_and_multilevel_dependencies_propagate(fresh_db):
    _seed_chain()
    graph = impact.build_graph("proj_001")
    master = [n for n in graph["nodes"].values() if n["name"] == "master"][0]
    propagation = impact.propagate(graph, [master["id"]], "downstream")
    reached_names = {n["name"] for n in sum(propagation["reached"].values(), [])}
    assert reached_names == {"mid", "leaf"}  # multi-level: 2 hops through the graph
    assert all(p["verification"] == "VERIFIED" for p in propagation["paths"])


def test_circular_dependency_detection(fresh_db):
    parameters.sync_parameters("proj_001", {"document": "t", "designType": "x", "rows": [
        _row("a", deps=["b"], dependents=["b"]),
        _row("b", deps=["a"], dependents=["a"]),
    ]})
    graph = impact.build_graph("proj_001")
    a = [n for n in graph["nodes"].values() if n["name"] == "a"][0]
    propagation = impact.propagate(graph, [a["id"]], "downstream")
    assert len(propagation["cycles"]) >= 1  # detected, traversal terminates (no infinite loop)
    assert propagation["direction"] == "downstream"


def test_cross_component_shared_parameters(fresh_db):
    """One user parameter driving two components' model params = shared/consumed."""
    parameters.sync_parameters("proj_001", {"document": "t", "designType": "x", "rows": [
        _row("gauge", dependents=["sk_a", "sk_b"]),
        _row("sk_a", deps=["gauge"], ptype="model", component="LeftRail:1"),
        _row("sk_b", deps=["gauge"], ptype="model", component="RightRail:1"),
    ]})
    graph = impact.build_graph("proj_001")
    gauge = [n for n in graph["nodes"].values() if n["name"] == "gauge"][0]
    propagation = impact.propagate(graph, [gauge["id"]], "downstream")
    components = {n.get("component") for n in sum(propagation["reached"].values(), [])}
    assert {"LeftRail:1", "RightRail:1"} <= components
    cross = [p for p in propagation["paths"] if p["crossComponent"]]
    assert len(cross) >= 1


def test_unresolved_dependency_flagged_not_fabricated(fresh_db):
    """Fusion reports a dependent name with no synced record → UNSUPPORTED edge,
    an 'unresolved' node — never an invented parameter."""
    parameters.sync_parameters("proj_001", {"document": "t", "designType": "x", "rows": [
        _row("only", dependents=["ghost_param"]),
    ]})
    graph = impact.build_graph("proj_001")
    unresolved = [n for n in graph["nodes"].values() if n["type"] == "unresolved"]
    assert len(unresolved) == 1 and unresolved[0]["name"] == "ghost_param"
    assert any(e["verification"] == "UNSUPPORTED" for e in graph["edges"])


def test_names_are_not_identities(fresh_db):
    """Same parameter name in two components = two distinct nodes with own identity."""
    parameters.sync_parameters("proj_001", {"document": "t", "designType": "x", "rows": [
        _row("sk_d1", ptype="model", component="A:1"),
        _row("sk_d1", ptype="model", component="B:1"),
    ]})
    graph = impact.build_graph("proj_001")
    nodes = [n for n in graph["nodes"].values() if n["name"] == "sk_d1"]
    assert len(nodes) == 2
    assert len({n["id"] for n in nodes}) == 2
    assert {n["identity"] for n in nodes} == {"A:1::sk_d1", "B:1::sk_d1"}


def test_requirement_evaluation_statuses(fresh_db):
    engineering.seed_fixtures("proj_001")
    result = impact.evaluate_requirements("proj_001", [{"name": "thickness", "value": 0.5, "unit": "mm"}])
    assert result["blocked"] is True
    assert result["findings"][0]["evaluationStatus"] == "FAIL"
    # structural analysis never claimed
    assert result["findings"][0]["structuralAnalysis"]["status"] == "NOT_RUN"
    unknown = impact.evaluate_requirements("proj_001", [{"name": "noMatch", "value": 1, "unit": "mm"}])
    assert unknown["findings"][0]["evaluationStatus"] == "UNKNOWN"


def test_full_impact_report_persisted_and_retrievable(fresh_db):
    _seed_chain()
    engineering.seed_fixtures("proj_001")
    report = impact.analyze_impact("proj_001", [{"name": "master", "value": 2.0, "unit": "mm"}],
                                   chat_session_id=None, actor="test")
    assert report["analysisId"]
    assert report["summary"]["affectedParameters"] == 2  # mid + leaf
    assert report["requirementEvaluation"]["blocked"] is False
    assert report["simulation"]["isolatedCopy"]["status"] == "NOT_RUN"  # honest capability
    assert "never modify" in report["simulation"]["isolatedCopy"]["reason"].lower() or \
           "never modified" in report["simulation"]["isolatedCopy"]["reason"].lower()
    stored = impact.get_analysis(report["analysisId"])
    assert stored is not None and stored["graph"]["nodes"] and stored["report"]["summary"]["affectedParameters"] == 2
    assert stored["changeRequestId"]
    listing = impact.list_analyses("proj_001")
    assert any(item["id"] == report["analysisId"] for item in listing)


def test_impact_unresolvable_target_listed(fresh_db):
    report = impact.analyze_impact("proj_001", [{"name": "neverSynced", "value": 1, "unit": "mm"}])
    assert report["targetResolution"][0]["resolved"] is False
    assert report["summary"].get("blocked") is True


def test_graph_declares_missing_entity_types(fresh_db):
    graph = impact.build_graph("proj_001")
    assert "joints" in graph["limits"]["missing"] and "bom" in graph["limits"]["missing"]
