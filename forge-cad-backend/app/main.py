from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import db, seed
from .routers import api


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.initialize()
    seed.seed_database()
    yield


app = FastAPI(
    title="Forge CAD API",
    version="1.0.0",
    lifespan=lifespan,
    telemetry={"tracing": False, "metrics": False, "logs": False},
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173", "http://127.0.0.1:4173", "http://localhost:4173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(api.router)


@app.exception_handler(PermissionError)
async def permission_handler(_: Request, exc: PermissionError) -> JSONResponse:
    return JSONResponse(status_code=403, content={"error": "FORBIDDEN", "detail": str(exc)})


@app.exception_handler(ValueError)
async def validation_handler(_: Request, exc: ValueError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"error": "INVALID_REQUEST", "detail": str(exc)})


@app.get("/")
def root() -> dict[str, str]:
    return {"service": "Forge CAD API", "docs": "/docs", "health": "/api/v1/health"}
