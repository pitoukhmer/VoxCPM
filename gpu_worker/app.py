"""HTTP side of the worker. Every route, health included, needs the Bearer token."""

from __future__ import annotations

import hashlib
import hmac
import logging
from contextlib import asynccontextmanager
from typing import Any, Optional

from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from . import CONTRACT_VERSION
from .config import WorkerConfig
from .engine import Engine, MockEngine, VoxCPMEngine
from .jobs import JobRunner
from .schema import JOB_ID, JobError, parse_job

logger = logging.getLogger("gpu_worker")


def build_engine(config: WorkerConfig) -> Engine:
    if config.mode == "mock":
        return MockEngine()
    return VoxCPMEngine(config.model, config.device, config.denoiser)


def _error(status: int, code: str, message: str, headers: Optional[dict] = None) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status, headers=headers)


def create_app(config: WorkerConfig, engine: Optional[Engine] = None) -> FastAPI:
    runner = JobRunner(config, engine or build_engine(config))

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        runner.start()
        yield
        await run_in_threadpool(runner.stop)
        logger.info("worker stopped")

    # No docs pages: they would describe the API to anyone who reaches the port.
    app = FastAPI(title="VoxCPM GPU worker", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.runner = runner
    expected = hashlib.sha256(config.auth_token.encode()).digest()
    max_body = int(config.max_reference_mb * 1024 * 1024 * 4 / 3) + 256 * 1024

    @app.middleware("http")
    async def check_token(request: Request, call_next: Any) -> Response:
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        given = hashlib.sha256(token.strip().encode("utf-8", "surrogateescape")).digest()
        if not hmac.compare_digest(given, expected) or scheme.lower() != "bearer":
            return _error(401, "unauthorized", "A valid token is required.", {"WWW-Authenticate": "Bearer"})
        if request.headers.get("x-contract-version", CONTRACT_VERSION) != CONTRACT_VERSION:
            return _error(400, "invalid_request", f"This worker uses contract version {CONTRACT_VERSION}.")
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(JobError)
    async def job_error(_: Request, exc: JobError) -> JSONResponse:
        return _error(exc.http_status, exc.code, exc.message)

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException) -> JSONResponse:
        return _error(exc.status_code, "not_found" if exc.status_code == 404 else "invalid_request", "Not available.")

    async def read_body(request: Request) -> bytes:
        """Stop reading as soon as the body is too large, whatever its header claims."""
        parts, size = [], 0
        async for part in request.stream():
            size += len(part)
            if size > max_body:
                raise JobError("invalid_request", "The request is too large.", 413)
            parts.append(part)
        return b"".join(parts)

    def checked_id(job_id: str) -> str:
        if not JOB_ID.fullmatch(job_id):
            raise JobError("not_found", "Unknown job.", 404)
        return job_id

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    @app.get("/ready")
    async def ready() -> JSONResponse:
        ok = runner.ready and not runner.stuck
        return JSONResponse(
            {
                "ready": ok,
                "contract_version": CONTRACT_VERSION,
                "model_version": runner.engine.model_version,
                "max_concurrency": config.max_concurrency,
            },
            200 if ok else 503,
        )

    @app.post("/v1/jobs", status_code=202)
    async def submit(request: Request) -> dict:
        body = await read_body(request)
        job_id, work = await run_in_threadpool(parse_job, body, config)
        if request.headers.get("idempotency-key", job_id) != job_id:
            raise JobError("invalid_request", "Idempotency-Key and job_id must be the same.")
        return runner.submit(job_id, work)

    @app.get("/v1/jobs/{job_id}")
    async def status(job_id: str) -> dict:
        view = runner.known(checked_id(job_id))
        if view is None:
            raise JobError("not_found", "Unknown job.", 404)
        return view

    @app.get("/v1/jobs/{job_id}/audio")
    async def audio(job_id: str) -> Response:
        data = await run_in_threadpool(runner.audio, checked_id(job_id))
        if data is None:
            raise JobError("not_found", "No audio for this job.", 404)
        return Response(data, media_type="audio/wav")

    @app.delete("/v1/jobs/{job_id}")
    async def cancel(job_id: str) -> dict:
        return runner.cancel(checked_id(job_id))

    return app
