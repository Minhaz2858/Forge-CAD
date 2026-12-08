# PRD 04 --- Project Knowledge, Resource Ingestion and RAG

## 1. Objective

Use project documents and historical engineering work as evidence during
design discussions and CAD planning.

## 2. Supported resource types

-   CAD: F3D, STEP/STP.
-   Documents: PDF, DOCX, TXT, Markdown.
-   Tables: XLSX, CSV.
-   Drawings: DWG and PDF where extraction is supported.
-   Images: PNG, JPG, WEBP.

## 3. Ingestion pipeline

1.  Upload and validate file.
2.  Store original immutable file.
3.  Extract metadata and checksum.
4.  Dispatch type-specific parser.
5.  Extract text, tables, page/sheet structure and drawing metadata
    where supported.
6.  Create structure-aware chunks.
7.  Attach provenance.
8.  Generate embeddings.
9.  Index in vector and keyword search.
10. Mark complete or report failure.

Do not mark a resource searchable until processing and indexing
complete.

## 4. Provenance

Every chunk retains resource ID, project ID, original filename,
checksum, revision, page/sheet/table/section, chunk index, extractor
version, ingestion timestamp and permission metadata.

Agent claims must cite the source and exact page/section/sheet where
available.

## 5. Retrieval

Use hybrid retrieval: - Keyword/BM25 for exact part numbers, standards,
material grades and identifiers. - Vector search for semantic
questions. - Metadata filters for project, type, revision, date and
permissions. - Reranking/relevance evaluation for final evidence.

Agentic RAG can select sources and perform multiple retrieval steps for
complex questions. Start with deterministic retrieval and add agentic
routing/corrective retrieval only where evaluation proves value.

## 6. CAD data is not ordinary RAG content

Do not embed entire CAD files or replace CAD inspection with vector
search.

Maintain separate structured representations: - CAD assembly graph. -
Component/occurrence metadata. - Feature and parameter data. -
Joint/interface relationships. - Revision records. - Document retrieval
index.

CAD API is authoritative for current geometry. Documents provide
requirements, rationale, tests and historical context.

## 7. Chunking

Preserve headings, requirements, IDs, tables, units, page/sheet
references and drawing metadata. Avoid separating requirement statements
from acceptance criteria. Use semantic/agentic chunking selectively, not
for every file by default.

## 8. Evidence behavior

Agent must show citations, distinguish facts from interpretation, state
missing/contradictory evidence, prefer current approved revisions and
avoid treating retrieval similarity as engineering proof.

If evidence is insufficient, ask or label assumption explicitly.

## 9. Permissions

Every query is scoped by organization, project membership, user
permission, resource visibility and revision visibility. Cross-project
retrieval is blocked by default.

## 10. Acceptance criteria

-   Uploads stored with checksums/metadata.
-   PDF page and spreadsheet sheet provenance preserved.
-   Search is project-scoped.
-   User can open source from citation.
-   Revisions filterable.
-   Failed ingestion visible/retryable.
-   Retrieval respects permissions.
-   Agent can answer "what evidence supports this requirement?" with
    citations.
-   Missing evidence is reported, not fabricated.
