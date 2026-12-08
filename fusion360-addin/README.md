# ForgeBridge — Fusion 360 add-in for Forge CAD

Connects your **live Autodesk Fusion 360 session** to the Forge CAD backend.
When it runs, the connector reports `liveFusion: true` and every approved
command batch executes as **real Fusion geometry**, with real receipts.

## How the chain works

```
UI (5173) → FastAPI backend (8000) → FORGE_FUSION_IPC_URL → connector (8787)
                                                                ↕  poll/result
                                                    Fusion 360 (ForgeBridge add-in)
```

1. The backend's `HttpFusionAdapter` posts typed command envelopes to the connector.
2. The connector queues them for the add-in and waits for the real receipt (up to 15 s).
3. The add-in executes each command through the Fusion API (mm → cm internally), saves a checkpoint, and posts the receipt.
4. If the add-in is offline, the connector **stays simulated and honest**: receipts say so explicitly. A timeout is reported `FAILED` with `recovery_required: true` — never silently claimed as success.

## Install (macOS)

1. Copy the add-in folder:

```bash
cp -r "fusion360-addin/ForgeBridge" \
  "$HOME/Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns/"
```

(Windows: `%APPDATA%\Autodesk\Autodesk Fusion 360\API\AddIns\`)

2. Start the stack with the live Fusion flag (see `start-stack.sh` in the
   workspace root, which sets this automatically):

```bash
export FORGE_FUSION_IPC_URL=http://127.0.0.1:8787
# then start backend, connector and UI
```

3. In Fusion 360: **Utilities → Add-Ins → Scripts and Add-Ins → Add-Ins tab →
   ForgeBridge → Run**. Stop it the same way.

4. The UI status bar flips from `Fusion: Disconnected` to live, and
   `GET :8787/ipc/v1/status` returns `mode: FUSION_ADDIN_LIVE`, `liveFusion: true`.

## Supported typed operations

| Operation | Fusion API behavior |
|---|---|
| `create_sketch` | Rectangle sketch on XY/XZ/YZ plane (mm → cm) |
| `create_extrusion` | Extrude the Forge sketch profile, join or cut |
| `create_hole_pattern` | Grid of circles + cut-extrude through the body |
| `create_fillet` | Constant-radius fillet on the last body's edges (fails honestly if geometry rejects it) |
| `update_parameter` | Create/update a named user parameter with explicit unit |
| `inspect_geometry` | Document name, body/sketch/feature/parameter counts |
| `mass_properties` | Mass (kg), volume (cm³), bounding box (mm) |
| `measure_geometry` | Typed measurement from the live bounding box |

Every receipt records `executionMode: FUSION_ADDIN_LIVE`, revision
before/after, created/modified entities and honest errors. Verify results in
the **Verification** screen — a live receipt is evidence of execution, not of
correctness; CAE remains `NOT_SUPPORTED`.
