import os
from pathlib import Path

import pytest


@pytest.fixture()
def fresh_db(tmp_path: Path):
    db_path = tmp_path / "forge_test.db"
    os.environ["FORGE_DB_PATH"] = str(db_path)
    os.environ.pop("FORGE_FUSION_IPC_URL", None)
    # A live FusionMCP bridge may be running on this machine (127.0.0.1:9876).
    # Tests must stay deterministic: point MCP auto-detect at a dead port.
    os.environ["FORGE_FUSION_MCP_URL"] = "http://127.0.0.1:1"
    from app.services import fusion
    fusion._MCP_PROBE_CACHE.clear()

    from app import db
    from app import seed

    db.initialize()
    seed.seed_database()
    yield db_path

    os.environ.pop("FORGE_DB_PATH", None)
    os.environ.pop("FORGE_FUSION_MCP_URL", None)
    fusion._MCP_PROBE_CACHE.clear()
