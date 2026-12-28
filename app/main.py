import asyncio
import logging
import time
import uuid
from contextlib import asynccontextmanager

import pymysql
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.cleanup import run_cleanup_loop
from app.config import get_settings
from app.database import check_db_connection, close_pool, init_pool
from app.routers import auth, complaints
from app.schemas import HealthResponse

settings = get_settings()

logging.basicConfig(
    level=settings.log_level.upper(),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("hostel_api")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    try:
        init_pool()
    except Exception:
        logger.exception(
            "Database pool initialization failed on startup; API will retry on requests"
        )

    stop_event = asyncio.Event()
    cleanup_task = None
    if settings.auto_delete_enabled:
        cleanup_task = asyncio.create_task(
            run_cleanup_loop(
                stop_event=stop_event,
                retention_days=settings.complaint_retention_days,
                interval_minutes=settings.cleanup_interval_minutes,
                only_resolved=settings.auto_delete_only_resolved,
            )
        )

    try:
        yield
    finally:
        stop_event.set()
        if cleanup_task is not None:
            try:
                await cleanup_task
            except Exception:
                logger.exception("Error while stopping auto-cleanup task")
        close_pool()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "Production-ready REST API for the Hostel Complaint Management System "
        "Student Portal Android app. Shares the hosted TiDB Cloud database with "
        "the existing Tkinter application."
    ),
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# CORS middleware (allow_credentials must stay False when origins includes "*")
origins = settings.allowed_origins_list
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False if "*" in origins else True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_request_metadata(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    start = time.perf_counter()
    response = await call_next(request)
    duration_ms = (time.perf_counter() - start) * 1000

    response.headers["X-Request-ID"] = request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"

    logger.info(
        "%s %s -> %s (%.1fms) [req_id=%s]",
        request.method,
        request.url.path,
        response.status_code,
        duration_ms,
        request_id,
    )
    return response


@app.exception_handler(pymysql.MySQLError)
async def mysql_exception_handler(request: Request, exc: pymysql.MySQLError):
    logger.error("Database error on %s %s: %s", request.method, request.url.path, exc)
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content={"detail": "Database is temporarily unavailable. Please try again."},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error"},
    )


@app.get("/", tags=["System"], summary="API info")
def root():
    return {
        "service": settings.app_name,
        "version": settings.app_version,
        "docs": "/docs",
        "health": "/health",
    }


@app.get(
    "/health",
    response_model=HealthResponse,
    tags=["System"],
    summary="Health check",
)
def health_check():
    db_ok = check_db_connection()
    if not db_ok:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "degraded", "database": "unavailable"},
        )
    return HealthResponse(status="ok", database="connected")


app.include_router(auth.router, prefix="/api/v1")
app.include_router(complaints.router, prefix="/api/v1")
