from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError
from slowapi.errors import RateLimitExceeded

from . import database, indexes
from .ai import CHAT_MAX_REQUEST_BYTES, router as ai_router
from .auth import limiter, router as auth_router
from .availability_guards import GuardMigrationIncomplete, require_guard_migration
from .availability import router as availability_router
from .config import auth_allowed_origins, maptiler_api_key, validate_config
from .guest_bookings import router as guest_bookings_router
from .host import router as host_router
from .listings import router as listings_router
from .reviews import router as reviews_router
from .uploads import router as uploads_router

AI_MAX_REQUEST_BYTES = 16 * 1024
AI_BODY_LIMITS = {
    "/api/ai/generate-description": 32 * 1024,
    "/api/listings/ai-search": AI_MAX_REQUEST_BYTES,
    "/api/ai/chat": CHAT_MAX_REQUEST_BYTES,
}

CORS_ALLOWED_METHODS = ["GET", "POST", "PATCH", "DELETE", "OPTIONS"]
CORS_ALLOWED_HEADERS = ["Content-Type"]


async def _reject(scope, receive, send, status_code: int, detail: str) -> None:
    response = JSONResponse(status_code=status_code, content={"detail": detail})
    await response(scope, receive, send)


class RequestBodyLimitMiddleware:
    """Reject oversized request bodies before the application parses them."""

    def __init__(self, app, limits: dict[str, int]):
        self.app = app
        self.limits = limits

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        limit = self.limits.get(scope.get("path"))
        if limit is None:
            await self.app(scope, receive, send)
            return

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] != "http.request":
                # The client disconnected before sending a complete body.
                return
            body.extend(message.get("body", b""))
            if len(body) > limit:
                await _reject(scope, receive, send, 413, "That request is too large.")
                return
            if not message.get("more_body", False):
                break

        replayed = False

        async def replay_receive():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {
                    "type": "http.request",
                    "body": bytes(body),
                    "more_body": False,
                }
            return await receive()

        await self.app(scope, replay_receive, send)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    validate_config()
    database.connect()
    indexes.ensure_indexes()
    yield
    database.close()


def _rate_limit_exceeded(_request: Request, _exc: RateLimitExceeded):
    return JSONResponse(
        status_code=429,
        content={"detail": "Too many attempts. Please try again later."},
    )


def _validation_failed(_request: Request, exc: RequestValidationError):
    errors = [
        {"loc": error["loc"], "msg": error["msg"], "type": error["type"]}
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": errors})


app = FastAPI(title="EazyInvites API", version="0.6.0", lifespan=lifespan)
app.state.limiter = limiter
app.add_middleware(RequestBodyLimitMiddleware, limits=AI_BODY_LIMITS)
app.add_middleware(
    CORSMiddleware,
    allow_origins=sorted(auth_allowed_origins()),
    allow_credentials=True,
    allow_methods=CORS_ALLOWED_METHODS,
    allow_headers=CORS_ALLOWED_HEADERS,
    max_age=600,
)
@app.exception_handler(PyMongoError)
async def database_unavailable(_request: Request, _error: PyMongoError):
    return JSONResponse(status_code=503, content={"detail": "Database unavailable"})


app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded)
app.add_exception_handler(RequestValidationError, _validation_failed)
app.include_router(listings_router, prefix="/api")
app.include_router(availability_router, prefix="/api")
app.include_router(guest_bookings_router, prefix="/api")
app.include_router(host_router, prefix="/api")
app.include_router(ai_router, prefix="/api")
app.include_router(reviews_router, prefix="/api")
app.include_router(auth_router, prefix="/api")
app.include_router(uploads_router, prefix="/api")


@app.get("/api/config")
def client_config():
    """Public browser configuration."""
    return {"maptiler_key": maptiler_api_key() or None}


@app.get("/api/health")
def health():
    try:
        database.ping()
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return {"status": "ok"}


@app.get("/api/health/live")
def liveness():
    """Report that the process is running. Used by container restarts."""
    return {"status": "ok"}


@app.get("/api/health/ready")
def readiness():
    """Verify that reservation writes are enabled as well as database access."""
    try:
        database.ping()
        require_guard_migration(database.get_database())
    except GuardMigrationIncomplete as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except PyMongoError as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc
    return {"status": "ok"}
