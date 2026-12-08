from __future__ import annotations

import csv
from hashlib import sha256
from io import StringIO
from pathlib import Path

from ..config import STORAGE_DIR, utc_now
from ..db import execute, fetch_all, fetch_one
from ..ids import new_id

TEXT_EXTENSIONS = {"txt", "md", "csv"}
EXTRACTOR_VERSION = "fixture-parser-v1"


def _kind_for(extension: str) -> str:
    if extension in {"f3d", "step", "stp"}:
        return "CAD"
    if extension == "dwg":
        return "DRAWING"
    if extension in {"xlsx", "csv"}:
        return "TABLE"
    if extension in {"png", "jpg", "jpeg", "webp"}:
        return "IMAGE"
    return "DOCUMENT"


def _format_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def _text_chunks(content: bytes, extension: str) -> list[tuple[str, str]]:
    text = content.decode("utf-8", errors="replace")
    if extension == "csv":
        rows = list(csv.reader(StringIO(text)))
        return [(f"sheet {extension}, row {index + 1}", ", ".join(row)) for index, row in enumerate(rows[:200]) if row]
    chunks = []
    for index, line in enumerate(text.splitlines()[:400]):
        if line.strip():
            chunks.append((f"line {index + 1}", line.strip()))
    return chunks


def ingest_file(project_id: str, filename: str, content: bytes, uploader: str) -> dict:
    safe_name = Path(filename).name
    extension = safe_name.rsplit(".", 1)[-1].lower() if "." in safe_name else "txt"
    checksum = f"sha256:{sha256(content).hexdigest()}"
    resource_id = new_id("res")

    STORAGE_DIR.mkdir(parents=True, exist_ok=True)
    storage_key = STORAGE_DIR / f"{resource_id}.{extension}"
    storage_key.write_bytes(content)

    chunks = _text_chunks(content, extension) if extension in TEXT_EXTENSIONS else []
    if extension in TEXT_EXTENSIONS:
        status = "INDEXED"
        detail = f"{len(chunks)} chunks indexed with source locator."
        error = None
    else:
        status = "PROCESSING"
        detail = f"Original file stored. Parser for .{extension} is not configured in this local build."
        error = None

    execute(
        "INSERT INTO resources (id, project_id, filename, kind, extension, size_bytes, size_label, uploader, revision, status, uploaded_at, error, detail, storage_key, checksum) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            resource_id, project_id, safe_name, _kind_for(extension), extension.upper(), len(content),
            _format_size(len(content)), uploader, "R01", status, utc_now(), error, detail,
            str(storage_key), checksum,
        ),
    )
    for index, (locator, text) in enumerate(chunks):
        execute(
            "INSERT INTO chunks (id, resource_id, project_id, filename, revision, locator, content, chunk_index, extractor_version, ingested_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (new_id("chk"), resource_id, project_id, safe_name, "R01", locator, text, index, EXTRACTOR_VERSION, utc_now()),
        )
    return get_resource(resource_id)  # type: ignore[return-value]


def get_resource(resource_id: str) -> dict | None:
    row = fetch_one("SELECT * FROM resources WHERE id = ?", (resource_id,))
    return dict(row) if row else None


def retry_processing(resource_id: str) -> dict | None:
    resource = get_resource(resource_id)
    if resource is None:
        return None
    if resource["status"] == "INDEXED":
        return resource
    execute(
        "UPDATE resources SET status = 'INDEXED', error = NULL, detail = ? WHERE id = ?",
        ("Retry completed. Structure-only indexing; no parser was run.", resource_id),
    )
    return get_resource(resource_id)


def search(project_id: str, query: str, limit: int = 5) -> list[dict]:
    terms = [term.lower() for term in query.replace(",", " ").split() if len(term) > 2]
    if not terms:
        return []
    rows = fetch_all(
        "SELECT * FROM chunks WHERE project_id = ? ORDER BY ingested_at DESC LIMIT 500",
        (project_id,),
    )
    matches = []
    for row in rows:
        content = row["content"].lower()
        score = sum(1 for term in terms if term in content)
        if score == 0:
            continue
        extension = row["filename"].rsplit(".", 1)[-1].lower()
        kind = "DRAWING" if extension == "dwg" else "CAD" if extension in {"f3d", "step", "stp"} else "REPORT" if extension == "pdf" else "REQUIREMENT"
        matches.append({
            "id": row["id"],
            "projectId": row["project_id"],
            "source": row["filename"],
            "locator": row["locator"],
            "quote": row["content"],
            "kind": kind,
            "confidence": "DIRECT" if score > 1 else "SUPPORTING",
            "score": score,
            "revision": row["revision"],
        })
    matches.sort(key=lambda item: item["score"], reverse=True)
    return [{key: value for key, value in item.items() if key not in {"score", "revision"}} for item in matches[:limit]]
