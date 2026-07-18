import asyncio
import logging
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from auth.dependencies import get_dispatcher_verifier
from dense_retriever import load_local_index
from observability import install_secret_log_filter, log_event
from persistence import PersistenceUnavailableError
from voice.router import router as voice_router
from voice.router import (
    agent_voice_gateway,
    registry,
    run_retention_loop,
    runtime_config,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    load_local_index()
    retention_task = asyncio.create_task(
        run_retention_loop(), name="phase4-incident-retention"
    )
    try:
        yield
    finally:
        retention_task.cancel()
        await asyncio.gather(retention_task, return_exceptions=True)
        await agent_voice_gateway.shutdown()
        await registry.close()


app = FastAPI(
    title="MERS-AI RAG Backend",
    description="AI emergency dispatcher SOP retrieval and response generation API",
    version="0.1.0",
    lifespan=lifespan,
)


@app.exception_handler(PersistenceUnavailableError)
async def persistence_unavailable_handler(
    _: Request, exc: PersistenceUnavailableError
) -> JSONResponse:
    log_event("persistence_unavailable", error_type=type(exc).__name__)
    return JSONResponse(
        status_code=503,
        content={"detail": "Incident persistence is unavailable."},
    )

logging.basicConfig(level=logging.INFO, format="%(message)s")
install_secret_log_filter()

frontend_origins = [
    origin.strip()
    for origin in os.getenv(
        "FRONTEND_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=frontend_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(voice_router)


@app.get("/")
def root():
    return {
        "message": "MERS-AI RAG Backend is running.",
        "status": "ok",
    }


@app.get("/health")
def health_check():
    voice = agent_voice_gateway.readiness()
    return {
        "status": "healthy",
        "service": "mers-ai-rag-backend",
        "persistence": runtime_config.persistence,
        "archive_persistence_configured": bool(runtime_config.archive_database_url),
        "retrieval_index": "local",
        "dispatcher_auth_configured": get_dispatcher_verifier() is not None,
        "voice_providers_configured": voice.ready,
        "worker_count": runtime_config.worker_count,
    }
