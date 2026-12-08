"""AGSIE spatial intelligence core tests — pure deterministic logic, MOCKED
(no Fusion involved; this module must stay Fusion-free for fast TDD)."""

from app.services import spatial_intelligence as si


def _body(bid, bbox_min, bbox_max, path="root", name="B", sig="s1"):
    return {"id": bid, "bbox_min": bbox_min, "bbox_max": bbox_max,
            "occurrencePath": path, "bodyName": name, "geometrySignature": sig}


# --------------------------------------------------------------- broad phase

def test_aabb_overlap_and_gap():
    a = _body("a", (0, 0, 0), (10, 10, 10))
    b = _body("b", (5, 5, 5), (15, 15, 15))
    c = _body("c", (20, 0, 0), (30, 10, 10))
    assert si.aabb_overlap(a, b) is True
    assert si.aabb_overlap(a, c) is False
    assert si.aabb_overlap(a, c, margin=11.0) is True  # margin closes the 10-unit gap


def test_sweep_and_prune_finds_overlapping_pairs_only():
    bodies = [_body("a", (0, 0, 0), (10, 10, 10)),
              _body("b", (5, 5, 5), (15, 15, 15)),
              _body("c", (50, 50, 50), (60, 60, 60)),
              _body("d", (55, 55, 55), (65, 65, 65))]
    pairs = si.sweep_and_prune(bodies)
    found = {tuple(sorted((p["idA"], p["idB"]))) for p in pairs}
    assert ("a", "b") in found and ("c", "d") in found
    assert ("a", "c") not in found and ("b", "d") not in found
    assert all(p["status"] == "POTENTIAL_INTERACTION" for p in pairs)


def test_sweep_and_prune_reports_gap_for_near_pairs():
    bodies = [_body("a", (0, 0, 0), (10, 10, 10)),
              _body("b", (12, 0, 0), (20, 10, 10))]
    pairs = si.sweep_and_prune(bodies, margin=5.0)
    assert pairs and pairs[0]["bbox_gap_mm"] == 20.0  # 2 cm gap = 20 mm


# ------------------------------------------------------- source→copy mapping

def test_mapping_confidence_levels():
    source = [{"id": "s1", "occurrencePath": "root/A", "bodyName": "Body1",
               "geometrySignature": "sigA"},
              {"id": "s2", "occurrencePath": "root/B", "bodyName": "Body1",
               "geometrySignature": "sigB"},
              {"id": "s3", "occurrencePath": "root/C", "bodyName": "BodyX",
               "geometrySignature": "sigC"}]
    copy = [{"id": "c1", "occurrencePath": "root/A", "bodyName": "Body1",
             "nativeId": "tok1", "geometrySignature": "sigA"},
            {"id": "c2", "occurrencePath": "root/B", "bodyName": "Body1",
             "nativeId": "tok2", "geometrySignature": "sigCHANGED"},
            {"id": "c9", "occurrencePath": "root/D", "bodyName": "BodyNew",
             "nativeId": "tok9", "geometrySignature": "sigNew"}]
    mapping = si.map_source_to_copy(source, copy)
    by_source = {m["sourceId"]: m for m in mapping["matches"]}
    # c1 nativeId matches nothing known → structural match by path+name
    assert by_source["s1"]["confidence"] == "VERIFIED_STRUCTURAL"
    # s2 matched only by path+name (signature changed after recompute)
    assert by_source["s2"]["confidence"] == "VERIFIED_STRUCTURAL"
    assert mapping["unmatched_source"] == ["s3"]
    assert mapping["unmatched_copy"] == ["c9"]


def test_mapping_refuses_ambiguous_matches():
    source = [{"id": "s1", "occurrencePath": "root/A", "bodyName": "Body1",
               "geometrySignature": "sig"}]
    copy = [{"id": "c1", "occurrencePath": "root/A", "bodyName": "Body1", "geometrySignature": "sig"},
            {"id": "c2", "occurrencePath": "root/A", "bodyName": "Body1", "geometrySignature": "sig"}]
    mapping = si.map_source_to_copy(source, copy)
    assert mapping["matches"] == []
    assert mapping["ambiguous"] == ["s1"]


# --------------------------------------------------- interference pairs

def test_interference_pair_classification():
    base = [{"pair": ("A", "B"), "volume_cm3": 1.0},
            {"pair": ("A", "C"), "volume_cm3": 2.0},
            {"pair": ("B", "D"), "volume_cm3": 0.5}]
    sim = [{"pair": ("A", "B"), "volume_cm3": 3.0},
           {"pair": ("A", "C"), "volume_cm3": 2.0},
           {"pair": ("C", "E"), "volume_cm3": 4.0}]
    result = si.classify_interference_pairs(base, sim)
    by_pair = {tuple(r["pair"]): r for r in result}
    assert by_pair[("A", "B")]["classification"] == "INCREASED_INTERFERENCE"
    assert by_pair[("A", "C")]["classification"] == "EXISTING_INTERFERENCE"
    assert by_pair[("B", "D")]["classification"] == "REMOVED_INTERFERENCE"
    assert by_pair[("C", "E")]["classification"] == "NEW_INTERFERENCE"


def test_interference_pair_without_volume_delta_is_classified_without_amount():
    base = [{"pair": ("A", "B"), "volume_cm3": 1.0}]
    sim = [{"pair": ("A", "B"), "volume_cm3": None}]
    result = si.classify_interference_pairs(base, sim)
    assert result[0]["classification"] == "EXISTING_INTERFERENCE"
    assert result[0]["volumeDelta_cm3"] is None


# ---------------------------------------------------------- clearance classes

def test_clearance_classification():
    assert si.classify_clearance(5.0, 4.0, required_min=3.0, tolerance=0.2) == "REDUCED_CLEARANCE"
    assert si.classify_clearance(5.0, 2.0, required_min=3.0, tolerance=0.2) == "FAILED"
    assert si.classify_clearance(5.0, 6.0, required_min=3.0, tolerance=0.2) == "IMPROVED_CLEARANCE"
    assert si.classify_clearance(5.0, 5.05, required_min=3.0, tolerance=0.2) == "UNCHANGED_WITHIN_TOLERANCE"
    assert si.classify_clearance(5.0, 4.0, required_min=5.0, tolerance=0.2) == "FAILED"
    assert si.classify_clearance(None, 4.0, required_min=3.0, tolerance=0.2) == "NOT_COMPUTED"


# ------------------------------------------------------ write outcome (§14 fix)

def test_write_outcome_classification():
    assert si.classify_write_outcome(reread_verified=True, geometry_changed=True) == "VERIFIED_CHANGE"
    assert si.classify_write_outcome(reread_verified=True, geometry_changed=False) == "VERIFIED_NO_CHANGE"
    assert si.classify_write_outcome(reread_verified=False, geometry_changed=True) == "RECONCILIATION_REQUIRED"
    assert si.classify_write_outcome(reread_verified=False, geometry_changed=False) == "APPLIED_UNVERIFIED"
