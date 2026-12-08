from contextlib import contextmanager
import json
import sqlite3
from typing import Any, Iterator

from .config import db_path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  user_id TEXT PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL, organization_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, domain TEXT NOT NULL, description TEXT NOT NULL,
  owner TEXT NOT NULL, collaborators TEXT NOT NULL, status TEXT NOT NULL, fusion_state TEXT NOT NULL,
  pending_reviews INTEGER NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS activity (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, text TEXT NOT NULL, at TEXT NOT NULL, kind TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS resources (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, filename TEXT NOT NULL, kind TEXT NOT NULL,
  extension TEXT NOT NULL, size_bytes INTEGER NOT NULL, size_label TEXT NOT NULL, uploader TEXT NOT NULL,
  revision TEXT NOT NULL, status TEXT NOT NULL, uploaded_at TEXT NOT NULL, error TEXT, detail TEXT,
  storage_key TEXT, checksum TEXT
);
CREATE INDEX IF NOT EXISTS idx_resources_project ON resources(project_id);
CREATE TABLE IF NOT EXISTS chunks (
  id TEXT PRIMARY KEY, resource_id TEXT NOT NULL, project_id TEXT NOT NULL, filename TEXT NOT NULL,
  revision TEXT NOT NULL, locator TEXT NOT NULL, content TEXT NOT NULL, chunk_index INTEGER NOT NULL,
  extractor_version TEXT NOT NULL, ingested_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunks_project ON chunks(project_id);
CREATE TABLE IF NOT EXISTS documents (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, name TEXT NOT NULL, revision TEXT NOT NULL,
  design_type TEXT NOT NULL, units TEXT NOT NULL, context_fingerprint TEXT NOT NULL, summary TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assembly_nodes (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, parent_id TEXT, position INTEGER NOT NULL, node_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_assembly_project ON assembly_nodes(project_id);
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, user_id TEXT NOT NULL, status TEXT NOT NULL,
  message TEXT NOT NULL, selected_node_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS run_events (
  id TEXT PRIMARY KEY, run_id TEXT NOT NULL, state TEXT NOT NULL, message TEXT NOT NULL, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
  id TEXT PRIMARY KEY, run_id TEXT NOT NULL, project_id TEXT NOT NULL, role TEXT NOT NULL,
  text TEXT NOT NULL, kind TEXT NOT NULL, at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_project ON messages(project_id);
CREATE TABLE IF NOT EXISTS plans (
  id TEXT PRIMARY KEY, run_id TEXT NOT NULL, project_id TEXT NOT NULL, document_id TEXT NOT NULL,
  goal TEXT NOT NULL, target TEXT NOT NULL, understanding TEXT NOT NULL, requirements TEXT NOT NULL,
  protected_refs TEXT NOT NULL, operations TEXT NOT NULL, assumptions TEXT NOT NULL,
  verification_steps TEXT NOT NULL, plan_hash TEXT NOT NULL, batch_hash TEXT NOT NULL,
  expected_revision TEXT NOT NULL, expires_at TEXT NOT NULL, risk_tier INTEGER NOT NULL,
  approval_state TEXT NOT NULL, commands TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_plans_project ON plans(project_id);
CREATE TABLE IF NOT EXISTS approvals (
  id TEXT PRIMARY KEY, plan_id TEXT NOT NULL, batch_id TEXT NOT NULL, approver_id TEXT NOT NULL,
  plan_hash TEXT NOT NULL, batch_hash TEXT NOT NULL, project_id TEXT NOT NULL, document_id TEXT NOT NULL,
  expected_revision TEXT NOT NULL, decision TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS command_batches (
  hash TEXT PRIMARY KEY, id TEXT NOT NULL, plan_id TEXT NOT NULL, project_id TEXT NOT NULL,
  status TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS commands (
  command_id TEXT PRIMARY KEY, batch_id TEXT NOT NULL, batch_hash TEXT NOT NULL,
  idempotency_key TEXT NOT NULL, operation TEXT NOT NULL, status TEXT NOT NULL, envelope_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS receipts (
  id TEXT PRIMARY KEY, command_id TEXT NOT NULL UNIQUE, batch_id TEXT NOT NULL, status TEXT NOT NULL,
  execution_mode TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT NOT NULL,
  revision_before TEXT NOT NULL, revision_after TEXT NOT NULL, created_entities TEXT NOT NULL,
  modified_entities TEXT NOT NULL, warnings TEXT NOT NULL, errors TEXT NOT NULL,
  recovery_required INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS engineering_contexts (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL UNIQUE,
  schema_version TEXT NOT NULL DEFAULT '1.0', context_version INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL, last_synced_at TEXT
);
CREATE TABLE IF NOT EXISTS chat_sessions (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, engineering_context_id TEXT NOT NULL,
  title TEXT NOT NULL, active_model_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS engineering_records (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, category TEXT NOT NULL,
  title TEXT NOT NULL, detail TEXT NOT NULL, refs_json TEXT NOT NULL DEFAULT '[]',
  source TEXT NOT NULL, provenance TEXT NOT NULL, demo INTEGER NOT NULL DEFAULT 0,
  model_scope TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_eng_records_project ON engineering_records(project_id);
CREATE TABLE IF NOT EXISTS function_calls (
  id TEXT PRIMARY KEY, run_id TEXT, command_id TEXT NOT NULL, operation TEXT NOT NULL,
  request_json TEXT NOT NULL, response_json TEXT NOT NULL, ok INTEGER NOT NULL, at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_function_calls_run ON function_calls(run_id);
CREATE TABLE IF NOT EXISTS model_parameters (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, engineering_context_id TEXT,
  model_id TEXT, revision_id TEXT,
  parameter_type TEXT NOT NULL, native_type TEXT,
  name TEXT NOT NULL, expression TEXT, evaluated_value REAL, unit TEXT,
  raw_value REAL, raw_unit TEXT,
  component_id TEXT, component_path TEXT, feature_id TEXT, native_id TEXT,
  deps_json TEXT NOT NULL DEFAULT '[]', dependents_json TEXT NOT NULL DEFAULT '[]',
  source TEXT NOT NULL DEFAULT 'FUSION', editable INTEGER NOT NULL DEFAULT 0,
  capability TEXT NOT NULL DEFAULT 'READ_ONLY',
  origin TEXT NOT NULL DEFAULT 'LIVE_FUSION',
  favorite INTEGER NOT NULL DEFAULT 0, comment TEXT,
  sync_status TEXT NOT NULL DEFAULT 'SYNCED', last_synced_at TEXT, updated_at TEXT NOT NULL,
  UNIQUE(project_id, model_id, component_path, name, parameter_type)
);
CREATE INDEX IF NOT EXISTS idx_params_project ON model_parameters(project_id);
CREATE TABLE IF NOT EXISTS parameter_links (
  id TEXT PRIMARY KEY, parameter_id TEXT NOT NULL, project_id TEXT NOT NULL,
  target_type TEXT NOT NULL, target_id TEXT NOT NULL,
  relation TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'HEURISTIC',
  created_at TEXT NOT NULL,
  UNIQUE(parameter_id, target_type, target_id, relation)
);
CREATE TABLE IF NOT EXISTS impact_analyses (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, engineering_context_id TEXT,
  chat_session_id TEXT, model_id TEXT, revision_id TEXT, change_request_id TEXT,
  changes_json TEXT NOT NULL, graph_json TEXT NOT NULL, report_json TEXT NOT NULL,
  approval TEXT, execution_receipt_json TEXT, actual_before_json TEXT, actual_after_json TEXT,
  verification_json TEXT, actor TEXT, at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_impact_project ON impact_analyses(project_id);
CREATE TABLE IF NOT EXISTS execution_states (
  id TEXT PRIMARY KEY, execution_id TEXT NOT NULL, batch_id TEXT,
  from_state TEXT, to_state TEXT NOT NULL, note TEXT, at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_exec_states ON execution_states(execution_id);
CREATE TABLE IF NOT EXISTS engineering_graph_nodes (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, engineering_context_id TEXT,
  model_id TEXT, revision_id TEXT,
  entity_type TEXT NOT NULL, name TEXT NOT NULL, display_name TEXT,
  identity TEXT NOT NULL, native_ref TEXT,
  component TEXT, metadata_json TEXT NOT NULL DEFAULT '{}',
  source TEXT NOT NULL, verification_status TEXT NOT NULL DEFAULT 'UNKNOWN',
  invalidated INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE(project_id, model_id, entity_type, identity)
);
CREATE INDEX IF NOT EXISTS idx_graph_nodes_project ON engineering_graph_nodes(project_id);
CREATE TABLE IF NOT EXISTS engineering_graph_edges (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, model_id TEXT, revision_id TEXT,
  source_node_id TEXT NOT NULL, target_node_id TEXT NOT NULL,
  relation TEXT NOT NULL, evidence TEXT, provenance TEXT,
  verification_status TEXT NOT NULL DEFAULT 'HEURISTIC',
  engineer_confirmed INTEGER NOT NULL DEFAULT 0,
  invalidated INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  UNIQUE(project_id, source_node_id, target_node_id, relation)
);
CREATE INDEX IF NOT EXISTS idx_graph_edges_project ON engineering_graph_edges(project_id);
CREATE INDEX IF NOT EXISTS idx_graph_edges_src ON engineering_graph_edges(source_node_id);
CREATE INDEX IF NOT EXISTS idx_graph_edges_dst ON engineering_graph_edges(target_node_id);
CREATE TABLE IF NOT EXISTS geometry_simulations (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, engineering_context_id TEXT,
  chat_session_id TEXT, source_revision TEXT, simulation_revision TEXT,
  changes_json TEXT NOT NULL, baseline_json TEXT, report_json TEXT,
  isolation TEXT NOT NULL DEFAULT 'UNKNOWN', state TEXT NOT NULL DEFAULT 'CREATED',
  state_history_json TEXT NOT NULL DEFAULT '[]', actor TEXT, at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sim_project ON geometry_simulations(project_id);
CREATE TABLE IF NOT EXISTS simulation_copies (
  id TEXT PRIMARY KEY, simulation_id TEXT NOT NULL UNIQUE, project_id TEXT NOT NULL,
  engineering_context_id TEXT, source_document_id TEXT, source_revision_id TEXT,
  simulation_document_id TEXT, copy_strategy TEXT, copy_status TEXT,
  isolation_status TEXT, structural_verification_status TEXT, mutation_test_status TEXT,
  external_reference_status TEXT, copy_location TEXT, copy_created_at TEXT,
  copy_closed_at TEXT, source_integrity_before TEXT, source_integrity_after TEXT,
  verification_report_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_sim_copy_project ON simulation_copies(project_id);
CREATE TABLE IF NOT EXISTS protected_interfaces (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, engineering_context_id TEXT,
  interface_type TEXT, entity_pair_json TEXT NOT NULL, min_clearance_mm REAL,
  tolerance_mm REAL, source_requirement TEXT, confirmed_by TEXT,
  status TEXT NOT NULL DEFAULT 'CONFIRMED', created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_protected_interface_project ON protected_interfaces(project_id);
CREATE TABLE IF NOT EXISTS cad_generation_sessions (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, chat_session_id TEXT,
  request_text TEXT NOT NULL, intent_json TEXT, plan_json TEXT, plan_validated INTEGER,
  state TEXT NOT NULL DEFAULT 'PLANNED', document_name TEXT, report_json TEXT,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cad_gen_project ON cad_generation_sessions(project_id);
CREATE TABLE IF NOT EXISTS cad_generation_entities (
  id TEXT PRIMARY KEY, session_id TEXT NOT NULL, logical_id TEXT NOT NULL,
  entity_type TEXT NOT NULL, native_ref_json TEXT, semantic_role TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cad_gen_entities_session ON cad_generation_entities(session_id);
CREATE TABLE IF NOT EXISTS workspace_identities (
  id TEXT PRIMARY KEY, handle TEXT NOT NULL, document TEXT NOT NULL,
  project_id TEXT NOT NULL, generation_session_id TEXT,
  fusion_session_token TEXT NOT NULL, connector_mode TEXT,
  ownership_verified INTEGER NOT NULL DEFAULT 0, rebind_of TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ws_identity_handle ON workspace_identities(handle);
CREATE INDEX IF NOT EXISTS idx_ws_identity_project ON workspace_identities(project_id);
CREATE TABLE IF NOT EXISTS cad_generation_revisions (
  id TEXT PRIMARY KEY, session_id TEXT NOT NULL, project_id TEXT NOT NULL,
  revision_index INTEGER NOT NULL, request_text TEXT,
  change_kind TEXT NOT NULL, changes_json TEXT, plan_delta_json TEXT,
  verification_json TEXT, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cad_revisions_session ON cad_generation_revisions(session_id);
CREATE TABLE IF NOT EXISTS graph_sync_runs (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, revision_id TEXT,
  mode TEXT NOT NULL, nodes_synced INTEGER NOT NULL DEFAULT 0,
  edges_synced INTEGER NOT NULL DEFAULT 0, warnings_json TEXT NOT NULL DEFAULT '[]',
  complete INTEGER NOT NULL DEFAULT 1, at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS parameter_history (
  id TEXT PRIMARY KEY, parameter_id TEXT NOT NULL, project_id TEXT NOT NULL,
  previous_expression TEXT, new_expression TEXT,
  previous_value REAL, new_value REAL,
  changed_by TEXT NOT NULL, execution_id TEXT, receipt_json TEXT,
  verification TEXT, at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_param_history_parameter ON parameter_history(parameter_id);
CREATE TABLE IF NOT EXISTS calculated_metrics (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, model_id TEXT,
  revision_id TEXT, scope TEXT,
  name TEXT NOT NULL, value TEXT, unit TEXT,
  status TEXT NOT NULL, source TEXT NOT NULL, provenance TEXT, at TEXT NOT NULL,
  UNIQUE(project_id, model_id, name)
);
CREATE TABLE IF NOT EXISTS verification_runs (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, plan_id TEXT, batch_id TEXT,
  baseline_revision TEXT NOT NULL, candidate_revision TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS checks (
  id TEXT PRIMARY KEY, run_id TEXT NOT NULL, project_id TEXT NOT NULL, check_id TEXT NOT NULL,
  category TEXT NOT NULL, name TEXT NOT NULL, status TEXT NOT NULL, measured TEXT, unit TEXT,
  tolerance TEXT, method TEXT NOT NULL, evidence_refs TEXT NOT NULL, limitations TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_checks_project ON checks(project_id);
CREATE TABLE IF NOT EXISTS revisions (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, label TEXT NOT NULL, lifecycle TEXT NOT NULL,
  author TEXT NOT NULL, timestamp TEXT NOT NULL, summary TEXT NOT NULL, changed_components TEXT NOT NULL,
  command_batch TEXT NOT NULL, verification TEXT NOT NULL, parent TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS options (
  id TEXT PRIMARY KEY, project_id TEXT NOT NULL, option_json TEXT NOT NULL, status TEXT NOT NULL,
  coverage INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS tools (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, tool_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit (
  id TEXT PRIMARY KEY, at TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
  detail TEXT NOT NULL, project_id TEXT, simulation_only INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS devices (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, connector_version TEXT NOT NULL, status TEXT NOT NULL,
  last_seen_at TEXT NOT NULL, revoked_at TEXT
);
CREATE TABLE IF NOT EXISTS fusion_sessions (
  id TEXT PRIMARY KEY, device_id TEXT NOT NULL, fusion_version TEXT NOT NULL, status TEXT NOT NULL,
  active_document_id TEXT, project_id TEXT, updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS goal_contracts (
  id TEXT PRIMARY KEY, run_id TEXT NOT NULL UNIQUE, project_id TEXT NOT NULL,
  contract_json TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS org_standards (
  id TEXT PRIMARY KEY, org_id TEXT NOT NULL, title TEXT NOT NULL, content TEXT NOT NULL,
  status TEXT NOT NULL, approved_at TEXT, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_org_standards ON org_standards(org_id);
"""

# Additive migrations for databases created before these columns existed.
COLUMN_MIGRATIONS: list[tuple[str, str, str]] = [
    ("plans", "expected_changes", "TEXT NOT NULL DEFAULT '[]'"),
    ("plans", "deliverables", "TEXT NOT NULL DEFAULT '[]'"),
    ("projects", "engineering_context_id", "TEXT"),
    ("projects", "active_model_id", "TEXT"),
    ("runs", "chat_session_id", "TEXT"),
    ("runs", "model_id", "TEXT"),
    ("engineering_records", "model_id", "TEXT"),
    ("engineering_records", "revision_id", "TEXT"),
    ("chat_sessions", "pinned", "INTEGER NOT NULL DEFAULT 0"),
    ("model_parameters", "raw_value", "REAL"),
    ("model_parameters", "raw_unit", "TEXT"),
    ("model_parameters", "native_id", "TEXT"),
    ("model_parameters", "capability", "TEXT NOT NULL DEFAULT 'READ_ONLY'"),
    ("model_parameters", "origin", "TEXT NOT NULL DEFAULT 'LIVE_FUSION'"),
    ("calculated_metrics", "revision_id", "TEXT"),
    ("calculated_metrics", "scope", "TEXT"),
    ("calculated_metrics", "provenance", "TEXT"),
]


def connect() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


@contextmanager
def transaction() -> Iterator[sqlite3.Connection]:
    connection = connect()
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize() -> None:
    with transaction() as connection:
        connection.executescript(SCHEMA)
        for table, column, declaration in COLUMN_MIGRATIONS:
            existing = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
            if column not in existing:
                connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")


def fetch_all(sql: str, params: tuple[Any, ...] = ()) -> list[sqlite3.Row]:
    with connect() as connection:
        return connection.execute(sql, params).fetchall()


def fetch_one(sql: str, params: tuple[Any, ...] = ()) -> sqlite3.Row | None:
    with connect() as connection:
        return connection.execute(sql, params).fetchone()


def execute(sql: str, params: tuple[Any, ...] = ()) -> None:
    with transaction() as connection:
        connection.execute(sql, params)


def dumps(value: Any) -> str:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def loads(value: str | None, default: Any = None) -> Any:
    if value is None:
        return default
    return json.loads(value)
