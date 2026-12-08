"""Document isolation engine tests.

MOCKED tests: snippet generation + service logic against fake adapters.
REAL_FUSION evidence is recorded separately (see evidence doc) and never
claimed by these tests (spec §15).
"""

import json
import os

import pytest

from app.services import fusion
from app.services.fusion import FusionMcpBridgeAdapter

DOCUMENT_OPS = (
    "document_inspect",
    "document_export_archive",
    "document_import_archive",
    "document_import_archive_to_folder",
    "document_save_as",
    "document_activate",
    "document_set_parameter",
    "document_close",
)


def _snippet(op: str, params: dict | None = None) -> str:
    return FusionMcpBridgeAdapter._operation_body(
        json.dumps(params or {}), op)


# ---------------------------------------------------------------- snippets

@pytest.mark.parametrize("op", DOCUMENT_OPS)
def test_document_operation_snippets_exist(op):
    snippet = _snippet(op)
    assert "Unsupported operation" not in snippet


def test_document_inspect_snippet_reports_identity_counts_and_refs():
    snippet = _snippet("document_inspect")
    for key in ("identity", "isSaved", "counts", "externalReferences", "dataFolders"):
        assert key in snippet, f"document_inspect must report {key}"
    # identity must come from the document object, never a hardcoded name
    assert "app.documents" in snippet


def test_document_export_archive_uses_export_manager():
    snippet = _snippet("document_export_archive", {"archive_path": "/tmp/x.f3d"})
    assert "ExportManager" in snippet
    assert "createFusionArchiveExportOptions" in snippet
    assert "_params[\"archive_path\"]" in snippet
    # format detection: F3Z when external references exist
    assert "F3Z" in snippet and "F3D" in snippet


def test_document_import_archive_uses_import_manager():
    snippet = _snippet("document_import_archive", {"archive_path": "/tmp/x.f3z"})
    assert "ImportManager" in snippet
    assert "createFusionArchiveImportOptions" in snippet
    assert "importToNewDocument" in snippet


def test_combined_import_keeps_object_reference_not_name():
    """The imported doc is often named 'Untitled' and duplicate doc names are
    common — the combined op must keep the Document OBJECT between import and
    saveAs, never re-resolve by name (real Fusion safety finding)."""
    snippet = _snippet("document_import_archive_to_folder",
                       {"archive_path": "/tmp/x.f3z", "folder_name": "ForgeSimulationCopies",
                        "save_name": "SIM_x"})
    assert "importToNewDocument" in snippet
    assert "saveAs" in snippet
    # one snippet, single _new_doc object threading import -> saveAs
    assert snippet.count("importToNewDocument") == 1


def test_external_reference_detection_uses_current_api_name():
    """Fusion 2706 removed Occurrence.isExternalReference; the property is
    isReferencedComponent (verified live). Detection must use it."""
    inspect = _snippet("document_inspect")
    assert "isReferencedComponent" in inspect
    export = _snippet("document_export_archive", {"archive_path": "/tmp/x.f3d"})
    assert "isReferencedComponent" in export


def test_document_save_as_uses_target_folder_and_name():
    snippet = _snippet("document_save_as",
                       {"document": "sim", "folder_name": "ForgeSimulationCopies",
                        "save_name": "SIM_x"})
    assert "saveAs" in snippet
    assert "_params[\"folder_name\"]" in snippet
    assert "_params[\"save_name\"]" in snippet
    assert "versionId" in snippet


def test_document_set_parameter_resolves_explicit_document():
    snippet = _snippet("document_set_parameter",
                       {"document": "SIM_x", "name": "p", "value": 1, "unit": "mm"})
    # identity guard: parameter change must apply to the resolved document's design
    assert "_params.get(\"document\")" in snippet
    assert "userParameters" in snippet


def test_document_close_never_saves():
    snippet = _snippet("document_close", {"document": "SIM_x"})
    assert "close(False)" in snippet
    assert ".save(" not in snippet


def test_document_activate_targets_named_document():
    snippet = _snippet("document_activate", {"document": "orig"})
    assert "_params.get(\"document\")" in snippet
    assert "activate" in snippet


def test_document_ops_are_dispatched_by_execute(bridge):
    fake, port = bridge
    fusion._MCP_PROBE_CACHE.clear()
    adapter = FusionMcpBridgeAdapter("127.0.0.1", port)
    receipt = adapter.execute({
        "command_id": "cmd_iso_1", "operation": "document_inspect",
        "expected_revision": "rev_000", "parameters": {},
    })
    assert receipt["status"] == "COMPLETED"
    assert receipt["result"]["ok"] is True
    assert any("externalReferences" in code for code in fake.received_code)


from tests.test_fusion_mcp import FakeFusionBridge  # noqa: E402


# ------------------------------------------------------------ fake adapter

class FakeIsolationAdapter:
    """MOCKED adapter: canned receipts keyed by operation, records envelopes."""

    mode = "FAKE_ISOLATION"

    def __init__(self, *, live=True, document="BracketAssembly_v3", is_saved=True,
                 counts=None, external_refs=None, data_folders=None,
                 parameter="BracketThickness", parameter_before="4 mm",
                 fail_operations=(), mutate_original_on_set=False,
                 drift_after_ops=None, drift_delta=None, copy_counts_override=None,
                 reread_mismatch=False, bodies_detail=None, scoped_override=None,
                 simulated_bodies_override=None, simulated_scoped_override=None,
                 assembly_bodies_source=None, simulated_assembly_override=None,
                 interference_baseline=None, interference_simulated=None,
                 clearance_values=None, handle_matches=1):
        self.live = live
        self.envelopes: list[dict] = []
        self.document = document
        self.saved = is_saved
        self.counts = counts or {"components": 3, "occurrences": 4, "bodies": 2,
                                 "sketches": 5, "features": 6, "userParameters": 2,
                                 "joints": 1, "timelineItems": 8}
        self.external_refs = external_refs or []
        self.data_folders = data_folders or [{"name": "ForgeSimulationCopies", "projectId": "p1"}]
        self.parameter = parameter
        self.parameter_before = parameter_before
        self.fail_operations = set(fail_operations)
        self.mutate_original_on_set = mutate_original_on_set
        self.drift_after_ops = drift_after_ops
        self.drift_delta = drift_delta
        self.copy_counts_override = copy_counts_override
        self.closed: list[str] = []
        self.activated: list[str] = []
        self.archives_written: list[str] = []
        self.saved_as: list[dict] = []
        self.document_param_after: str | None = None
        self.copy_parameters: dict[str, str] = {}
        self.reread_mismatch = reread_mismatch
        self.bodies_detail = bodies_detail
        self.scoped_override = scoped_override
        self.simulated_bodies_override = simulated_bodies_override
        self.simulated_scoped_override = simulated_scoped_override
        self.assembly_bodies_source = assembly_bodies_source
        self.simulated_assembly_override = simulated_assembly_override
        self.interference_baseline = interference_baseline
        self.interference_simulated = interference_simulated
        self.clearance_values = list(clearance_values) if clearance_values else []
        self.handle_matches = handle_matches

    def status(self):
        return {"mode": self.mode, "state": "CONNECTED" if self.live else "OFFLINE",
                "liveFusion": self.live}

    def _receipt(self, envelope, result, *, failed=False, errors=()):
        return {
            "schema_version": "1.0", "receipt_id": f"rcpt_{envelope['command_id']}",
            "command_id": envelope["command_id"],
            "status": "FAILED" if failed else "COMPLETED",
            "executionMode": self.mode,
            "started_at": "2026-12-08T00:00:00Z", "finished_at": "2026-12-08T00:00:01Z",
            "document_revision_before": "rev_000", "document_revision_after": "rev_000",
            "created_entities": [], "modified_entities": [],
            "feature_health": [], "warnings": [], "errors": list(errors),
            "recovery_required": failed, "liveFusion": True, "result": result,
        }

    def execute(self, envelope):
        self.envelopes.append(envelope)
        op = envelope.get("operation")
        params = envelope.get("parameters", {})
        if op in self.fail_operations:
            return self._receipt(envelope, None, failed=True,
                                 errors=[f"simulated failure: {op}"])
        if op == "document_inspect":
            counts = self.counts
            if params.get("document") and self.copy_counts_override:
                counts = self.copy_counts_override
            elif (self.drift_after_ops is not None
                  and len(self.envelopes) >= self.drift_after_ops
                  and self.drift_delta):
                counts = {**self.counts, **self.drift_delta}
            elif (getattr(self, "drift_after_writes", False)
                  and getattr(self, "_write_happened", False)
                  and self.drift_delta
                  and not params.get("document")):
                counts = {**self.counts, **self.drift_delta}
            return self._receipt(envelope, {
                "document": params.get("document") or self.document,
                "identity": {"name": self.document, "versionId": "vf.fake1", "dataFileName": self.document},
                "isSaved": self.saved,
                "counts": counts,
                "externalReferences": self.external_refs,
                "dataFolders": self.data_folders,
                "warnings": [],
            })
        if op == "document_resolve_handle":
            n = int(self.handle_matches)
            found = n >= 1
            return self._receipt(envelope, {"found": found, "valid": found,
                                            "handle": params.get("handle"),
                                            "document": self.document if found else None,
                                            "documentIndex": 0 if found else None,
                                            "matches": n, "ambiguous": n > 1})
        if op == "document_export_archive":
            self.archives_written.append(params["archive_path"])
            import os
            fmt = "F3Z" if self.external_refs else "F3D"
            return self._receipt(envelope, {"archive_path": params["archive_path"],
                                            "format": fmt, "bytes": 12345,
                                            "externalReferenceCount": len(self.external_refs)})
        if op == "document_import_archive":
            return self._receipt(envelope, {"document": f"{self.document} (Imported)",
                                            "isSaved": False})
        if op == "document_import_archive_to_folder":
            return self._receipt(envelope, {"document": params["save_name"],
                                            "openName": f"{self.document} (Imported)",
                                            "renamed": True, "saved": True,
                                            "isSaved": False, "versionId": None,
                                            "folder": params["folder_name"],
                                            "project": "proj"})
        if op == "document_save_as":
            self.saved_as.append(dict(params))
            return self._receipt(envelope, {"document": params["save_name"],
                                            "dataFile": params["save_name"],
                                            "versionId": "vf.sim1", "folder": params["folder_name"],
                                            "project": "proj"})
        if op == "document_activate":
            self.activated.append(params["document"])
            return self._receipt(envelope, {"activated": params["document"]})
        if op == "document_set_parameter":
            target = params["document"]
            after = f"{params['value']['value']} {params['value']['unit']}"
            if self.reread_mismatch and target.startswith("SIM_") and not target.endswith("_MUTTEST"):
                after = "9 mm"  # write receipt ok, but actual re-read disagrees
            if target.startswith("SIM_"):
                self.copy_parameters[params["name"]] = after
                if not target.endswith("_MUTTEST"):
                    self._write_happened = True
            if self.mutate_original_on_set and target == self.document:
                self.document_param_after = after
            return self._receipt(envelope, {"parameter": params["name"],
                                            "before": self.parameter_before,
                                            "after": after,
                                            "document": target, "created": False})
        if op == "document_close":
            self.closed.append(params["document"])
            return self._receipt(envelope, {"closed": params["document"], "saved": False})
        if op == "mass_properties_scoped":
            scoped = self.scoped_override or {"bodies": [{"label": "root/Body1", "mass_kg": 1.0}],
                                              "assembly": {"occurrenceCount": 4}}
            # the write DID happen on the copy (copy_parameters records it) even
            # when the re-read tool disagrees — geometry really changed
            if self.copy_parameters and self.simulated_scoped_override is not None:
                scoped = self.simulated_scoped_override
            return self._receipt(envelope, scoped)
        if op == "document_inspect_assembly_bodies":
            target = params.get("document") or ""
            bodies = self.assembly_bodies_source or []
            if (target.startswith("SIM_") and not target.endswith("_MUTTEST")
                    and self.simulated_assembly_override is not None):
                bodies = self.simulated_assembly_override
            return self._receipt(envelope, {"bodies": bodies, "warnings": [],
                                            "coverage": {"occurrencesDiscovered": len({b["occurrencePath"] for b in bodies}),
                                                         "bodiesExtracted": len(bodies),
                                                         "failures": 0, "complete": True,
                                                         "rootContextProxies": True}})
        if op == "document_analyze_interference":
            pairs = self.interference_baseline or []
            if (params.get("document") or "").startswith("SIM_"):
                pairs = self.interference_simulated or []
            return self._receipt(envelope, {"status": "MEASURED", "pairs": pairs,
                                            "pairsAnalyzed": 2,
                                            "areCoincidentFacesIncluded": False,
                                            "interferenceCount": len(pairs),
                                            "coverage": {"scope": "all", "complete": True}})
        if op == "document_measure_clearance":
            d = self.clearance_values.pop(0) if self.clearance_values else 2.0
            return self._receipt(envelope, {"status": "MEASURED", "distance_mm": d,
                                            "unit": "mm", "positionOne_cm": None,
                                            "positionTwo_cm": None,
                                            "coordinateFrame": "ROOT_ASSEMBLY_CONTEXT",
                                            "bodyOne": "Body1", "bodyTwo": "Cover"})
        if op == "document_inspect_occurrence_transforms":
            return self._receipt(envelope, {"occurrences": [], "count": 0})
        if op == "document_inspect_features":
            return self._receipt(envelope, {
                "features": [{"name": "Extrude1", "featureType": "ExtrudeFeature",
                              "health": "PASSED", "errors": [], "warnings": [],
                              "timelineIndex": 1}],
                "healthCounts": {"PASSED": 1, "FAILED": 0, "WARNING": 0, "UNKNOWN": 0},
                "counts": {"features": 1}})
        if op == "document_inspect_bodies":
            target = params.get("document") or ""
            default_bodies = [{"name": "Body1", "nativeId": "tok1", "volume_cm3": 100.0,
                               "area_cm2": 50.0, "bbox_mm": [250.0, 120.0, 8.0],
                               "faceCount": 6, "edgeCount": 12, "isSolid": True,
                               "material": "Steel"}]
            bodies = self.bodies_detail if self.bodies_detail is not None else default_bodies
            if (target.startswith("SIM_") and not target.endswith("_MUTTEST")
                    and self.simulated_bodies_override is not None):
                bodies = self.simulated_bodies_override
            return self._receipt(envelope, {"bodies": bodies,
                                            "counts": {"bodies": len(bodies)}, "warnings": []})
        if op == "document_list_parameters":
            target = params.get("document") or ""
            if target.startswith("SIM_") and not target.endswith("_MUTTEST") and self.copy_parameters:
                plist = [{"name": name, "expression": expr, "value": None, "unit": "mm",
                          "isUserParameter": True, "editable": True}
                         for name, expr in self.copy_parameters.items()]
            else:
                plist = [{"name": self.parameter, "expression": self.parameter_before,
                          "value": 4.0, "unit": "mm", "isUserParameter": True, "editable": True}]
            return self._receipt(envelope, {"parameters": plist, "count": len(plist)})
        return self._receipt(envelope, None, failed=True, errors=[f"unsupported op {op}"])


@pytest.fixture()
def isolation_adapter():
    adapter = FakeIsolationAdapter()
    from app.services import fusion
    original = fusion.get_adapter
    fusion.get_adapter = lambda: adapter
    yield adapter
    fusion.get_adapter = original


@pytest.fixture()
def bridge():
    fake = FakeFusionBridge()
    port = fake.start()
    yield fake, port


# ------------------------------------------- capabilities + source inspect

from app.services import fusion_document_isolation as iso


def test_capabilities_copy_capable_when_live(isolation_adapter):
    report = iso.inspect_copy_capabilities("proj_001")
    assert report["verdict"] == "COPY_CAPABLE"
    assert report["live"] is True
    assert report["document"]["name"] == "BracketAssembly_v3"
    assert report["operations"]["document_export_archive"] is True


def test_capabilities_unavailable_without_live_session(isolation_adapter):
    isolation_adapter.live = False
    report = iso.inspect_copy_capabilities("proj_001")
    assert report["verdict"] == "COPY_UNAVAILABLE"
    assert report["live"] is False


def test_capabilities_flag_unsaved_source(isolation_adapter):
    isolation_adapter.saved = False
    report = iso.inspect_copy_capabilities("proj_001")
    assert report["verdict"] == "COPY_CAPABLE"
    assert report["sourceSafe"] is False
    assert "save" in report["reason"].lower()


def test_source_document_classification_self_contained(isolation_adapter):
    source = iso.inspect_source_document("proj_001")
    assert source["document"] == "BracketAssembly_v3"
    assert source["dependencyPolicy"] == "ALLOW"
    assert source["dependencies"]["classification"] == ["SELF_CONTAINED"]


def test_source_document_classification_external_refs(isolation_adapter):
    isolation_adapter.external_refs = [{"occurrence": "Nut", "isExternal": True,
                                        "sourceDocument": "nut_v1.f3d"}]
    source = iso.inspect_source_document("proj_001")
    assert "EXTERNAL_REFERENCE" in source["dependencies"]["classification"]
    assert source["dependencyPolicy"] == "RESTRICTED"


def test_safe_archive_path_stays_inside_approved_dir(isolation_adapter):
    path = iso.safe_archive_path("sim_x")
    assert path.startswith(iso.COPY_DIR)
    assert path.endswith(".f3d")
    evil = iso.safe_archive_path("../escape")
    assert ".." not in evil


def test_unsupported_operation_reported_honestly(isolation_adapter):
    isolation_adapter.fail_operations.add("document_inspect")
    report = iso.inspect_copy_capabilities("proj_001")
    assert report["verdict"] == "COPY_UNAVAILABLE"


# ---------------------------------------------------- copy pipeline (Task 3)

def _ops_sequence(adapter):
    return [e["operation"] for e in adapter.envelopes]


def test_create_isolated_copy_happy_path(isolation_adapter):
    result = iso.create_isolated_copy("sim_t3a", "proj_001")
    assert result["status"] == "COPY_CREATED"
    assert result["copyDocument"]["name"] == "SIM_sim_t3a"
    assert result["copyDocument"]["renamed"] is True
    assert result["strategy"] == "F3D_ARCHIVE_ROUNDTRIP"
    assert result["structural"]["status"] == "PASS"
    assert result["lifecycle"][-1]["state"] == "COPY_CREATED"
    ops = _ops_sequence(isolation_adapter)
    assert ops[0] == "document_inspect"                      # source safety first
    assert "document_export_archive" in ops
    assert "document_import_archive_to_folder" in ops        # combined import+save
    assert ops[-1] == "document_activate"                    # source re-activated last
    assert isolation_adapter.activated[-1] == "BracketAssembly_v3"
    combined = [e for e in isolation_adapter.envelopes
                if e["operation"] == "document_import_archive_to_folder"][0]
    assert combined["parameters"]["folder_name"] == "ForgeSimulationCopies"
    assert combined["parameters"]["save_name"] == "SIM_sim_t3a"
    assert isolation_adapter.archives_written[0].startswith(iso.COPY_DIR)


def test_create_isolated_copy_f3z_for_external_refs(isolation_adapter):
    isolation_adapter.external_refs = [{"occurrence": "Nut", "isExternal": True,
                                        "sourceDocument": "nut_v1.f3d"}]
    result = iso.create_isolated_copy("sim_t3b", "proj_001")
    assert result["strategy"] == "F3Z_ARCHIVE_ROUNDTRIP"
    assert isolation_adapter.archives_written[0].endswith(".f3z")


def test_create_isolated_copy_refuses_unsaved_source(isolation_adapter):
    isolation_adapter.saved = False
    result = iso.create_isolated_copy("sim_t3c", "proj_001")
    assert result["status"] == "COPY_CREATION_FAILED"
    assert "unsaved" in result["reason"].lower()
    assert _ops_sequence(isolation_adapter) == ["document_inspect"]  # nothing written


def test_create_isolated_copy_unavailable_without_capabilities(isolation_adapter):
    isolation_adapter.live = False
    result = iso.create_isolated_copy("sim_t3d", "proj_001")
    assert result["status"] == "ISOLATION_UNAVAILABLE"


def test_create_isolated_copy_cleans_up_on_import_failure(isolation_adapter):
    isolation_adapter.fail_operations.add("document_import_archive_to_folder")
    result = iso.create_isolated_copy("sim_t3e", "proj_001")
    assert result["status"] == "COPY_CREATION_FAILED"
    assert isolation_adapter.activated[-1] == "BracketAssembly_v3"  # source restored
    assert not os.path.exists(result.get("archivePath") or "/nonexistent")


# --------------------------------------------- isolation verification (Task 4)

def test_verify_isolation_verified(isolation_adapter):
    copy = iso.create_isolated_copy("sim_t4a", "proj_001")
    result = iso.verify_isolation("sim_t4a", "proj_001", copy)
    assert result["status"] == "ISOLATION_VERIFIED"
    assert result["verification"]["identity"] == "PASS"
    assert result["verification"]["structural"] == "PASS"
    assert result["verification"]["mutationTest"] == "PASS"
    assert result["verification"]["sourceIntegrity"]["unchanged"] is True
    # disposable mutation-test copy is closed (never saved) and source is foreground
    assert any("MUTTEST" in name for name in isolation_adapter.closed)
    assert isolation_adapter.activated[-1] == "BracketAssembly_v3"
    assert result["report"]["finalStatus"] == "ISOLATION_VERIFIED"


def test_verify_isolation_detects_original_mutation(isolation_adapter):
    copy = iso.create_isolated_copy("sim_t4b", "proj_001")
    # simulate the original drifting AFTER verify's pre-test capture but
    # DURING the mutation test (create consumed 6 ops; source_before is op 7)
    isolation_adapter.drift_after_ops = 10
    isolation_adapter.drift_delta = {"userParameters": 99}
    result = iso.verify_isolation("sim_t4b", "proj_001", copy)
    assert result["status"] == "ISOLATION_VERIFICATION_FAILED"
    assert result["verification"]["mutationTest"] == "FAIL"


def test_verify_isolation_partial_on_structural_mismatch(isolation_adapter):
    copy = iso.create_isolated_copy("sim_t4c", "proj_001")
    isolation_adapter.copy_counts_override = {**isolation_adapter.counts,
                                              "bodies": 5, "joints": 0}
    result = iso.verify_isolation("sim_t4c", "proj_001", copy)
    assert result["status"] == "ISOLATION_PARTIAL"
    assert result["verification"]["structural"] == "FAIL"


def test_verify_isolation_report_has_spec_sections(isolation_adapter):
    copy = iso.create_isolated_copy("sim_t4d", "proj_001")
    result = iso.verify_isolation("sim_t4d", "proj_001", copy)
    report = result["report"]
    for section in ("sourceDocument", "copyInformation", "structuralPreservation",
                    "externalReferences", "verification", "finalStatus"):
        assert section in report, f"copy quality report missing {section} (spec §8)"


# -------------------------------------------- persistence + lifecycle (Task 5)

def test_register_and_get_copy_persists(isolation_adapter, fresh_db):
    copy = iso.create_isolated_copy("sim_t5a", "proj_001")
    registered = iso.register_copy("sim_t5a", "proj_001", copy)
    assert registered["copyId"]
    assert registered["reused"] is False
    row = iso.get_copy("sim_t5a")
    assert row["simulationDocumentId"] == "SIM_sim_t5a"
    assert row["copyStrategy"] == "F3D_ARCHIVE_ROUNDTRIP"
    assert row["copyStatus"] == "COPY_CREATED"
    assert row["projectId"] == "proj_001"
    assert row["copyLocation"].startswith(iso.COPY_DIR)


def test_duplicate_create_reuses_existing_copy(isolation_adapter, fresh_db):
    copy = iso.create_isolated_copy("sim_t5b", "proj_001")
    first = iso.register_copy("sim_t5b", "proj_001", copy)
    second = iso.register_copy("sim_t5b", "proj_001", copy)
    assert second["copyId"] == first["copyId"]
    assert second["reused"] is True


def test_discard_never_touches_source(isolation_adapter, fresh_db):
    copy = iso.create_isolated_copy("sim_t5c", "proj_001")
    iso.register_copy("sim_t5c", "proj_001", copy)
    ops_before = len(isolation_adapter.envelopes)
    result = iso.discard_isolated_copy("sim_t5c")
    assert result["status"] == "DISCARDED"
    row = iso.get_copy("sim_t5c")
    assert row["copyStatus"] == "DISCARDED"
    assert row["copyClosedAt"] is not None
    # no post-discard envelope may target the source document (spec §10)
    for envelope in isolation_adapter.envelopes[ops_before:]:
        assert envelope["parameters"].get("document") != "BracketAssembly_v3"
    assert "BracketAssembly_v3" not in isolation_adapter.closed


def test_cleanup_expires_abandoned_copies(isolation_adapter, fresh_db):
    from app import db
    copy = iso.create_isolated_copy("sim_t5d", "proj_001")
    iso.register_copy("sim_t5d", "proj_001", copy)
    db.execute("UPDATE simulation_copies SET copy_created_at = ? WHERE simulation_id = ?",
               ("2026-12-07T00:00:00Z", "sim_t5d"))
    cleaned = iso.cleanup_abandoned_copies("proj_001", ttl_minutes=60)
    assert any(c["simulationId"] == "sim_t5d" for c in cleaned)
    assert iso.get_copy("sim_t5d")["copyStatus"] == "EXPIRED"


def test_close_copy_marks_closed(isolation_adapter, fresh_db):
    copy = iso.create_isolated_copy("sim_t5e", "proj_001")
    iso.register_copy("sim_t5e", "proj_001", copy)
    result = iso.close_copy("sim_t5e")
    assert result["status"] == "CLOSED"
    assert iso.get_copy("sim_t5e")["copyStatus"] == "CLOSED"
    assert "SIM_sim_t5e" in isolation_adapter.closed


# ---------------------------------------------- source integrity guard (Task 6)

def test_source_integrity_intact(isolation_adapter, fresh_db):
    copy = iso.create_isolated_copy("sim_t6a", "proj_001")
    iso.register_copy("sim_t6a", "proj_001", copy)
    result = iso.check_source_integrity("sim_t6a")
    assert result["status"] == "INTACT"
    assert result["unchanged"] is True


def test_stale_source_fails_verification(isolation_adapter, fresh_db):
    copy = iso.create_isolated_copy("sim_t6b", "proj_001")
    registered = iso.register_copy("sim_t6b", "proj_001", copy)
    # the original gained a body after the copy was captured (external edit)
    isolation_adapter.drift_after_ops = len(isolation_adapter.envelopes)
    isolation_adapter.drift_delta = {"bodies": 3}
    result = iso.check_source_integrity("sim_t6b")
    assert result["status"] == "SOURCE_REVISION_STALE"
    assert result["unchanged"] is False
    assert result["before"]["counts"]["bodies"] == 2
    assert result["after"]["counts"]["bodies"] == 3
    # verification must abort on a stale source
    verdict = iso.verify_isolation("sim_t6b", "proj_001", copy)
    assert verdict["status"] == "SOURCE_REVISION_STALE"


# --------------------------------------------- dependency policy (Task 7)

def test_linked_reference_policy(isolation_adapter):
    isolation_adapter.external_refs = [{"occurrence": "Nut", "isExternal": True,
                                        "sourceDocument": "nut_v1.f3d"}]
    source = iso.inspect_source_document("proj_001")
    assert source["dependencyPolicy"] == "RESTRICTED"
    assert "EXTERNAL_REFERENCE" in source["dependencies"]["classification"]
    assert iso.write_allowed("Nut", source["dependencies"]) is False
    assert iso.write_allowed("Nut/Body1", source["dependencies"]) is False
    assert iso.write_allowed("root/Body1", source["dependencies"]) is True
    with pytest.raises(iso.IsolationPolicyError):
        iso.assert_write_allowed("Nut", source["dependencies"])


def test_unresolved_reference_blocks_copy(isolation_adapter):
    isolation_adapter.external_refs = [{"occurrence": "GhostPart", "isExternal": True,
                                        "sourceDocument": None}]
    source = iso.inspect_source_document("proj_001")
    assert "UNRESOLVED" in source["dependencies"]["classification"]
    assert source["dependencyPolicy"] == "BLOCK"
    result = iso.create_isolated_copy("sim_t7a", "proj_001")
    assert result["status"] == "COPY_CREATION_FAILED"
    assert "unresolved" in result["reason"].lower()


# --------------------------------- interrupted-copy recovery (Task 8, Review Focus 4)

def test_interrupted_copy_cleanup(isolation_adapter, fresh_db):
    """A copy registered but never verified (pipeline died mid-way) expires."""
    from app import db
    copy = iso.create_isolated_copy("sim_t8a", "proj_001")
    registered = iso.register_copy("sim_t8a", "proj_001", copy)
    # simulate the interruption: registered COPY_CREATED, no verification report
    db.execute("UPDATE simulation_copies SET copy_created_at = ?, verification_report_json = NULL"
               " WHERE simulation_id = ?", ("2026-12-06T08:00:00Z", "sim_t8a"))
    cleaned = iso.cleanup_abandoned_copies("proj_001", ttl_minutes=30)
    assert {"copyId": registered["copyId"], "simulationId": "sim_t8a",
            "status": "EXPIRED"} in cleaned
    assert iso.get_copy("sim_t8a")["copyStatus"] == "EXPIRED"


# --------------------------------- rename guard (self-review finding)

def test_pipeline_refuses_ambiguous_copy_identity(isolation_adapter, fresh_db):
    """If the imported copy could not be uniquely renamed, the pipeline must
    stop: name resolution is unsafe when duplicate document names are open."""
    from app.services import fusion_document_isolation as fdi_mod
    original_execute = isolation_adapter.execute

    def degraded(envelope):
        receipt = original_execute(envelope)
        if envelope["operation"] == "document_import_archive_to_folder" \
                and receipt.get("status") == "COMPLETED":
            result = dict(receipt.get("result") or {})
            result["renamed"] = False
            result["document"] = "Untitled"   # ambiguous among open docs
            receipt["result"] = result
        return receipt

    isolation_adapter.execute = degraded
    result = iso.create_isolated_copy("sim_t13", "proj_001")
    assert result["status"] == "COPY_CREATION_FAILED"
    assert "rename" in result["reason"].lower()
    # nothing may be written to any document after an ambiguous import
    assert not [e for e in isolation_adapter.envelopes
                if e["operation"] in ("document_set_parameter", "document_close")]


# --------------------- parameter simulation engine: bridge ops (Task 1)

NEW_DOC_OPS = ("document_inspect_bodies", "document_inspect_features",
               "document_list_parameters")


@pytest.mark.parametrize("op", NEW_DOC_OPS)
def test_parameter_simulation_ops_exist(op):
    assert "Unsupported operation" not in _snippet(op)


def test_inspect_bodies_reports_geometry_detail():
    snippet = _snippet("document_inspect_bodies", {"document": "SIM_x"})
    for key in ("volume", "area", "faceCount", "edgeCount", "isSolid",
                "bbox", "material", "nativeId"):
        assert key in snippet, f"document_inspect_bodies must report {key}"
    assert "_params.get(\"document\")" in snippet


def test_inspect_features_reports_health():
    snippet = _snippet("document_inspect_features", {"document": "SIM_x"})
    for key in ("health", "featureType", "timelineIndex", "errors", "healthCounts"):
        assert key in snippet, f"document_inspect_features must report {key}"


def test_list_parameters_reports_values_and_editability():
    snippet = _snippet("document_list_parameters", {"document": "SIM_x"})
    for key in ("expression", "isUserParameter", "editable", "unit", "value"):
        assert key in snippet, f"document_list_parameters must report {key}"
    # model parameters (sketch dimensions) must be included, not only user params
    assert "modelParameters" in snippet or "userParameters" in snippet


def test_set_parameter_supports_model_parameters():
    """Real thickness params are usually sketch-dimension MODEL parameters,
    not user parameters — document_set_parameter must write them too."""
    snippet = _snippet("document_set_parameter",
                       {"document": "SIM_x", "name": "d12", "value": 3, "unit": "mm"})
    assert "allParameters" in snippet
    assert "isParametric" in snippet or "modelParameters" in snippet


# ---------------------------- AGSIE spatial bridge ops (Task 1)

AGSIE_OPS = ("document_inspect_assembly_bodies", "document_inspect_occurrence_transforms",
             "document_analyze_interference", "document_measure_clearance")


@pytest.mark.parametrize("op", AGSIE_OPS)
def test_agsie_ops_exist(op):
    assert "Unsupported operation" not in _snippet(op)


def test_assembly_bodies_extraction_is_occurrence_aware():
    snippet = _snippet("document_inspect_assembly_bodies", {"document": "SIM_x"})
    for key in ("occurrencePath", "occurrences", "bRepBodies", "coverage",
                "transform2", "isReferencedComponent", "entityToken"):
        assert key in snippet, f"assembly extraction must include {key}"
    # proxy geometry is already root-context: the snippet must NOT re-transform it
    assert "transformBy" not in snippet


def test_interference_op_uses_native_api():
    snippet = _snippet("document_analyze_interference",
                       {"document": "SIM_x", "occurrence_names": ["a", "b"]})
    for key in ("createInterferenceInput", "analyzeInterference",
                "areCoincidentFacesIncluded", "interferenceBody", "volume"):
        assert key in snippet, f"interference op must use {key}"
    assert "ObjectCollection" in snippet


def test_clearance_op_uses_measure_manager():
    snippet = _snippet("document_measure_clearance",
                       {"document": "SIM_x",
                        "entity_one": {"occurrence": "o1", "body": "Body1"},
                        "entity_two": {"occurrence": "o2", "body": "Body2"}})
    assert "measureManager" in snippet
    assert "measureMinimumDistance" in snippet
    assert "positionOne" in snippet or "positionTwo" in snippet


# ---------------------------------------------- NPCGE V2.1 Task 1: duplicate handles

def test_resolve_handle_counts_all_matches():
    """MOCKED: resolve reports every matching document, not just the first."""
    snippet = _snippet("document_resolve_handle", {"handle": "hdl_x"})
    assert "_matches" in snippet or "matches" in snippet
    assert "ambiguous" in snippet


def test_resolve_handle_without_first_match_break():
    """MOCKED: the resolve loop must not stop at the first carrier (spec §4.2)."""
    snippet = _snippet("document_resolve_handle", {"handle": "hdl_x"})
    assert "break" not in snippet


def test_duplicate_handle_blocks_writes():
    """MOCKED: two open documents carrying one handle block every write."""
    adapter = FakeIsolationAdapter(handle_matches=2)
    with pytest.raises(RuntimeError, match="AMBIGUOUS_DOCUMENT_HANDLE"):
        iso._execute_op(adapter, "document_set_parameter",
                        {"handle": "hdl_dup", "document": "A", "name": "PlateLength",
                         "value": {"value": 140.0, "unit": "mm", "dimension": "length"}})


def test_duplicate_handle_blocks_inspection_of_write_path():
    """MOCKED: even reads through the write path refuse an ambiguous handle."""
    adapter = FakeIsolationAdapter(handle_matches=3)
    with pytest.raises(RuntimeError, match="AMBIGUOUS_DOCUMENT_HANDLE"):
        iso._execute_op(adapter, "document_list_parameters", {"handle": "hdl_dup"})


def test_unique_handle_write_proceeds():
    """MOCKED: a uniquely matching handle executes normally (regression guard)."""
    adapter = FakeIsolationAdapter(handle_matches=1)
    result = iso._execute_op(adapter, "document_set_parameter",
                             {"handle": "hdl_ok", "document": "A", "name": "PlateLength",
                              "value": {"value": 140.0, "unit": "mm", "dimension": "length"}})
    assert result["parameter"] == "PlateLength"
    assert any(e["operation"] == "document_resolve_handle" for e in adapter.envelopes)


def test_unresolved_handle_blocks_writes():
    """MOCKED: zero matches stop execution before the op runs."""
    adapter = FakeIsolationAdapter(handle_matches=0)
    with pytest.raises(RuntimeError, match="HANDLE_UNRESOLVED"):
        iso._execute_op(adapter, "document_set_parameter",
                        {"handle": "hdl_gone", "document": "A", "name": "x",
                         "value": {"value": 1.0, "unit": "mm", "dimension": "length"}})


# ------------------------------------- NPCGE V2.1 Task 2: session-bound identity

def _fake_probe(handler=None, handle="hdl_ok", session_attr=None, matches=1):
    adapter = FakeIsolationAdapter(handle_matches=matches)

    def probe(envelope):
        params = envelope["parameters"]
        attrs = [{"group": "ForgeCAD", "name": "handle", "value": handle}]
        if session_attr is not None:
            attrs.append({"group": "ForgeCAD", "name": "session", "value": session_attr})
        return adapter._receipt(envelope, {"document": adapter.document,
                                           "attributes": attrs, "isValid": True,
                                           "products": 1, "isSaved": False})

    original = adapter.execute

    def patched(envelope):
        op = envelope.get("operation")
        params = envelope.get("parameters") or {}
        if op == "document_probe_identity":
            return probe(envelope)
        if op == "document_register_handle":
            new_handle = "hdl_rebound_0001" if params.get("force_new") else handle
            return adapter._receipt(envelope, {"handle": new_handle,
                                               "document": adapter.document})
        return original(envelope)

    adapter.execute = patched
    return adapter


def test_register_workspace_identity_binds_session(fresh_db):
    """MOCKED: a fresh workspace gets a session-bound identity record."""
    from app.services import fusion_document_isolation as fdi
    adapter = _fake_probe(handle="hdl_fresh")
    result = fdi.register_workspace_identity(
        adapter, handle="hdl_fresh", document="NPCGE_ws1", project_id="proj_1",
        session_id="cadgen_1")
    assert result["ownershipVerified"] is True
    assert result["sessionToken"] == "proj_1:cadgen_1"


def test_inherited_session_attribute_blocks_rebind(fresh_db):
    """MOCKED: a document stamped by ANOTHER session is not ours to write."""
    from app.services import fusion_document_isolation as fdi
    adapter = _fake_probe(handle="hdl_copy", session_attr="proj_9:cadgen_9")
    with pytest.raises(RuntimeError, match="IDENTITY_OWNERSHIP_UNPROVEN"):
        fdi.register_workspace_identity(
            adapter, handle="hdl_copy", document="NPCGE_copy", project_id="proj_1",
            session_id="cadgen_1")


def test_allow_rebind_issues_new_handle_not_silent_acceptance(fresh_db):
    """MOCKED: proven rebind replaces identity; it never accepts the foreign stamp."""
    from app.services import fusion_document_isolation as fdi
    adapter = _fake_probe(handle="hdl_copy", session_attr="proj_9:cadgen_9")
    result = fdi.register_workspace_identity(
        adapter, handle="hdl_copy", document="NPCGE_copy", project_id="proj_1",
        session_id="cadgen_1", allow_rebind=True)
    assert result["rebindOf"] == "hdl_copy"
    assert result["handle"] != "hdl_copy"


def test_probe_identity_snippet_reports_attributes():
    snippet = _snippet("document_probe_identity", {"handle": "hdl_x"})
    assert "attributes" in snippet
    assert "ForgeCAD" in snippet


def test_register_handle_stamps_session_attribute():
    snippet = _snippet("document_register_handle",
                       {"document": "NPCGE_ws1", "sessionToken": "proj_1:cadgen_1"})
    assert "sessionToken" in snippet
