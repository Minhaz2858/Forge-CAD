# Forge CAD End-to-End Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Turn the UI-only prototype into a runnable local end-to-end product: FastAPI + SQLite backend, typed CAD operation registry, approval-gated agent workflow, resource ingestion, reference Fusion connector, and UI wired to real APIs.

**Architecture:** The browser talks only to the FastAPI API through the Vite `/api` proxy. The API owns identity, projects, evidence, plans, approvals, command dispatch, receipts, verification and audit. Fusion execution is behind an adapter: a loopback reference connector when configured, otherwise an in-process simulator. No Autodesk Fusion dependency is assumed; all outputs state the execution mode.

**Tech Stack:** React 19 + TypeScript + Vite; Python 3.13 + FastAPI + Pydantic + SQLite; pytest + Vitest.

**Spec:** `forge_cad_prd_pack_v2/` (00–17, spine files, skills).

## Global Constraints

- The LLM never executes arbitrary code against Fusion; only registered typed operations.
- Writes require a current document identity, valid plan hash, batch hash and human approval.
- Verification statuses must be one of `PASSED`, `FAILED`, `WARNING`, `NOT_RUN`, `NOT_SUPPORTED`, `BLOCKED`, `INCONCLUSIVE`; CAE is `NOT_SUPPORTED` without a solver.
- Cross-project reads and writes are blocked server-side.
- Engineering quantities carry value, unit and dimension.
- Every write creates an audit record.
- All timestamps are UTC.
- Demo/simulated execution must never be presented as a real Fusion result.

## Review Focus

- Cross-project access: a resource or plan from project A must not be visible from project B.
- Approval integrity: a changed plan hash, changed batch hash or stale revision invalidates approval.
- Revision safety: duplicate dispatch must not duplicate effects.
- Ingestion provenance: uploaded text/CSV chunks must retain project, filename, locator and revision.
- Honest verification: simulated geometry checks must not claim `PASSED`.

## Tasks

1. Scaffold backend, SQLite schema, seed data, auth/roles, audit, and core tests.
2. Implement planner, operation registry, approval, execution receipts and verification.
3. Implement resource ingestion, retrieval, and the loopback reference Fusion connector.
4. Wire the UI context to backend APIs with a clearly labeled demo fallback.
5. Run backend and frontend suites plus an HTTP end-to-end smoke test.
