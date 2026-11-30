"""Drafty. FastAPI backend. Run: uvicorn main:app --reload --host 0.0.0.0 --port 8000"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import UUID

from fastapi import Body, Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from auth import get_authenticated_user_id
from config import settings
from models import (
    AudioUploadResponse,
    ContainerDeleteResponse,
    ContainerUpdateRequest,
    DraftedSyncRequest,
    DraftedSyncResponse,
    ErrorResponse,
    IdeaContainer,
    RegenerateHooksRequest,
    RegenerateHooksResponse,
    UserProfileRequest,
    UserProfileResponse,
)
from services import db_service
from services.ai_service import (
    AIService,
    ContentSafetyError,
    EmptyTranscriptError,
    ParsingError,
    TranscriptionError,
)

logging.basicConfig(level=settings.LOG_LEVEL)
logger = logging.getLogger("drafty.api")

MAX_AUDIO_BYTES = settings.MAX_AUDIO_BYTES
MIN_AUDIO_BYTES = settings.MIN_AUDIO_BYTES
ALLOWED_TYPES = {
    "audio/m4a": "m4a",
    "audio/x-m4a": "m4a",
    "audio/mp4": "mp4",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
}


def api_error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"detail": message, "code": code})


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.ai = AIService()
    if db_service.get_client() is None:
        logger.warning("Supabase not configured; persistence endpoints will return DB_FAILED.")
    yield


app = FastAPI(title="Drafty. API", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---- Security headers middleware + in-memory AI rate limiter ---------------
_AI_RATE_WINDOW_SECONDS = 300.0
_AI_RATE_MAX_REQUESTS = 15
_AI_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)


def _enforce_ai_rate_limit(request: Request, user_id: str | None) -> None:
    """Sliding-window rate limit (15 AI calls / 5 min per user or IP) to protect OpenAI quota."""
    client_ip = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip() or (
        request.client.host if request.client else "unknown"
    )
    key = f"u:{user_id}" if user_id else f"ip:{client_ip}"
    now = time.monotonic()
    bucket = _AI_RATE_BUCKETS[key]
    cutoff = now - _AI_RATE_WINDOW_SECONDS
    while bucket and bucket[0] < cutoff:
        bucket.popleft()
    if len(bucket) >= _AI_RATE_MAX_REQUESTS:
        retry_after = max(1, int(bucket[0] + _AI_RATE_WINDOW_SECONDS - now))
        raise HTTPException(
            status_code=429,
            detail={
                "detail": "You're drafting super fast! Please wait a moment and try again.",
                "code": "RATE_LIMITED",
            },
            headers={"Retry-After": str(retry_after)},
        )
    bucket.append(now)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/auth/"):
        resp.headers["Cache-Control"] = "no-store"
    return resp


# ---- Flat error format: {"detail": "...", "code": "..."} -------------------
@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
    if isinstance(exc.detail, dict) and "detail" in exc.detail and "code" in exc.detail:
        body = {"detail": str(exc.detail["detail"]), "code": str(exc.detail["code"])}
    else:
        body = {"detail": str(exc.detail), "code": f"HTTP_{exc.status_code}"}
    return JSONResponse(status_code=exc.status_code, content=body, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    first = exc.errors()[0] if exc.errors() else {}
    loc = ".".join(str(p) for p in first.get("loc", []) if p != "body")
    message = f"{loc}: {first.get('msg', 'Invalid request')}" if loc else "Invalid request"
    return JSONResponse(status_code=422, content={"detail": message, "code": "VALIDATION_ERROR"})


@app.exception_handler(Exception)
async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error")
    return JSONResponse(status_code=500, content={"detail": "Internal server error.", "code": "INTERNAL_ERROR"})


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/auth/verified", response_class=HTMLResponse)
async def auth_verified_page() -> HTMLResponse:
    """Clean HTTPS email-confirmation landing page that avoids invalid-scheme errors on desktop/Gmail webviews."""
    html = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Email Verified · Drafty</title>
  <style>
    body { margin:0; font-family:-apple-system,BlinkMacSystemFont,'Inter',sans-serif; background:#FAFAFC; color:#0E0E10; display:flex; align-items:center; justify-content:center; min-height:100vh; padding:24px; box-sizing:border-box; }
    .card { background:#FFFFFF; border:1px solid #ECECF0; border-radius:24px; padding:36px 28px; max-width:400px; width:100%; text-align:center; box-shadow:0 8px 24px rgba(0,0,0,0.05); }
    .badge { display:inline-block; background:#EAF7EE; color:#157A42; font-family:ui-monospace,monospace; font-size:11px; font-weight:600; padding:6px 12px; border-radius:999px; letter-spacing:0.6px; margin-bottom:16px; }
    h1 { margin:0 0 10px; font-size:24px; letter-spacing:-0.4px; }
    p { margin:0 0 24px; font-size:14.5px; line-height:1.5; color:#71717A; }
    .btn { display:block; background:#0E0E10; color:#FFFFFF; text-decoration:none; font-weight:600; font-size:15px; padding:14px 20px; border-radius:999px; }
  </style>
</head>
<body>
  <div class="card">
    <div class="badge">VERIFIED · DRAFTY &amp; DRAFTED</div>
    <h1>Email verified!</h1>
    <p>Your account is confirmed and ready to sync between Drafty and Drafted. Return to the Drafty app and tap <strong>I've Verified &middot; Continue</strong>.</p>
    <a id="openApp" class="btn" href="drafty://auth-callback">Open Drafty App</a>
  </div>
  <script>
    (function() {
      var suffix = (window.location.search || '') + (window.location.hash || '');
      var deepLink = 'drafty://auth-callback' + suffix;
      document.getElementById('openApp').setAttribute('href', deepLink);
      if (/Android/i.test(navigator.userAgent)) {
        window.location.href = deepLink;
      }
    })();
  </script>
</body>
</html>"""
    return HTMLResponse(content=html)


@app.get(
    "/api/v1/users/profile",
    response_model=UserProfileResponse,
    responses={code: {"model": ErrorResponse} for code in (401, 404, 422, 502)},
)
async def get_profile(
    user_id: str | None = Query(default=None),
    auth_user_id: str | None = Depends(get_authenticated_user_id),
) -> UserProfileResponse:
    raw_uid = auth_user_id or user_id
    if not raw_uid:
        raise api_error(422, "INVALID_USER_ID", "user_id is required.")
    try:
        uid = str(UUID(raw_uid))
    except ValueError:
        raise api_error(422, "INVALID_USER_ID", "user_id must be a UUID.")
    try:
        profile = await db_service.get_user_profile(uid)
    except db_service.DatabaseError:
        logger.exception("get_user_profile failed")
        raise api_error(502, "DB_FAILED", "Could not fetch user profile.")
    if profile is None:
        raise api_error(404, "PROFILE_NOT_FOUND", "User profile not found.")
    return UserProfileResponse(**profile)


@app.post(
    "/api/v1/users/profile",
    response_model=UserProfileResponse,
    responses={code: {"model": ErrorResponse} for code in (401, 422, 502)},
)
async def upsert_profile(
    payload: UserProfileRequest,
    auth_user_id: str | None = Depends(get_authenticated_user_id),
) -> UserProfileResponse:
    if auth_user_id:
        payload = payload.model_copy(update={"user_id": UUID(auth_user_id)})
    try:
        saved = await db_service.upsert_user_profile(payload)
    except db_service.DatabaseError:
        logger.exception("upsert_user_profile failed")
        raise api_error(502, "DB_FAILED", "Could not save user profile.")
    return UserProfileResponse(**saved)



async def _validate_audio_upload(file: UploadFile, user_id: str) -> tuple[bytes, str, str]:
    try:
        UUID(user_id)
    except ValueError:
        raise api_error(422, "INVALID_USER_ID", "user_id must be a UUID.")

    content_type = (file.content_type or "").split(";")[0].strip().lower()
    if content_type not in ALLOWED_TYPES:
        raise api_error(415, "UNSUPPORTED_MEDIA", "Use audio/m4a, audio/mp4 or audio/wav.")

    audio = await file.read(MAX_AUDIO_BYTES + 1)
    if len(audio) > MAX_AUDIO_BYTES:
        raise api_error(413, "TOO_LARGE", "Audio file too large.")
    if len(audio) < MIN_AUDIO_BYTES:
        raise api_error(422, "TOO_SHORT", "Recording too short.")

    return audio, ALLOWED_TYPES[content_type], content_type


@app.post(
    "/api/v1/voice/upload",
    response_model=AudioUploadResponse,
    responses={code: {"model": ErrorResponse} for code in (401, 413, 415, 422, 502)},
)
async def upload_voice_audio(
    file: UploadFile = File(...),
    user_id: str = Form(...),
    auth_user_id: str | None = Depends(get_authenticated_user_id),
) -> AudioUploadResponse:
    effective_user_id = auth_user_id or user_id
    audio, ext, content_type = await _validate_audio_upload(file, effective_user_id)
    try:
        storage_path = await db_service.upload_audio_to_storage(effective_user_id, audio, ext, content_type, strict=True)
    except db_service.DatabaseError:
        logger.exception("upload_audio_to_storage failed")
        raise api_error(502, "STORAGE_FAILED", "Could not upload audio file to storage.")
    return AudioUploadResponse(storage_path=storage_path or "", bytes_received=len(audio), content_type=content_type)


@app.post(
    "/api/v1/voice/transcribe-and-parse",
    response_model=IdeaContainer,
    responses={code: {"model": ErrorResponse} for code in (401, 413, 415, 422, 502)},
)
async def transcribe_and_parse(
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    user_id: str = Form(...),
    client_timestamp: str = Form(...),
    duration_seconds: int | None = Form(default=None),
    auth_user_id: str | None = Depends(get_authenticated_user_id),
) -> IdeaContainer:
    started = time.perf_counter()
    user_id = auth_user_id or user_id
    _enforce_ai_rate_limit(request, user_id)

    audio, ext, content_type = await _validate_audio_upload(file, user_id)
    valid_duration = duration_seconds if (duration_seconds is not None and duration_seconds >= 0) else None
    server_now = datetime.now(timezone.utc)
    try:
        client_time = datetime.fromisoformat(client_timestamp.replace("Z", "+00:00"))
        if client_time.tzinfo is None:
            client_time = client_time.replace(tzinfo=timezone.utc)
        # Guard against drifted emulator/device clocks (>24h off server UTC) while preserving local tz offset.
        if abs((client_time.astimezone(timezone.utc) - server_now).total_seconds()) > 86_400:
            logger.warning("Drifted client_timestamp %r; snapping to server time", client_timestamp)
            client_time = server_now.astimezone(client_time.tzinfo)
    except ValueError:
        client_time = server_now
        logger.warning("Bad client_timestamp %r; using server time", client_timestamp)

    filename = f"memo.{ext}"
    ai: AIService = app.state.ai

    # 1) Transcribe + upload raw audio + fetch brand voice & existing scheduled dates concurrently
    t_asr_start = time.perf_counter()
    storage_task = asyncio.create_task(
        db_service.upload_audio_to_storage(user_id, audio, ext, content_type, strict=False)
    )
    brand_voice_task = asyncio.create_task(db_service.get_brand_voice(user_id))
    booked_dates_task = asyncio.create_task(db_service.get_recent_scheduled_dates(user_id))
    try:
        transcript = await ai.transcribe(audio, filename, content_type)
    except EmptyTranscriptError as exc:
        storage_task.cancel()
        brand_voice_task.cancel()
        booked_dates_task.cancel()
        raise api_error(422, "NO_SPEECH", str(exc))
    except TranscriptionError:
        storage_task.cancel()
        brand_voice_task.cancel()
        booked_dates_task.cancel()
        raise api_error(502, "ASR_FAILED", "Transcription service failed.")
    asr_elapsed = time.perf_counter() - t_asr_start
    # Do not block GPT parsing on audio archival upload; storage_task finishes in background.
    brand_voice, booked_dates = await asyncio.gather(brand_voice_task, booked_dates_task)

    # 2) Persist the draft (pending) AND run GPT-4o mini structured parse concurrently
    t_parse_start = time.perf_counter()
    draft_task = asyncio.create_task(
        db_service.save_voice_draft(
            user_id,
            transcript,
            audio_path=None,
            duration_seconds=valid_duration,
        )
    )
    parse_task = asyncio.create_task(
        ai.parse(transcript, client_time, brand_voice=brand_voice, booked_dates=booked_dates)
    )

    try:
        draft_id = await draft_task
    except db_service.DatabaseError:
        parse_task.cancel()
        storage_task.cancel()
        logger.exception("save_voice_draft failed")
        raise api_error(502, "DB_FAILED", "Could not save the draft.")

    try:
        parsed = await parse_task
        parse_elapsed = time.perf_counter() - t_parse_start
        t_db_start = time.perf_counter()
        container = IdeaContainer(**parsed.model_dump(), draft_id=UUID(draft_id))
        await db_service.save_content_container(draft_id, user_id, container)
        db_elapsed = time.perf_counter() - t_db_start
    except ContentSafetyError as exc:
        storage_task.cancel()
        try:
            await db_service.mark_draft_failed(draft_id)
        except Exception:
            pass
        raise api_error(422, "CONTENT_BLOCKED", str(exc))
    except ParsingError:
        storage_task.cancel()
        try:
            await db_service.mark_draft_failed(draft_id)
        except Exception:
            pass
        raise api_error(502, "PARSE_FAILED", "Content parsing failed.")
    except db_service.DatabaseError:
        storage_task.cancel()
        logger.exception("save_content_container failed")
        try:
            await db_service.mark_draft_failed(draft_id)
        except Exception:
            pass
        raise api_error(502, "DB_FAILED", "Could not save the content container.")
    except Exception:
        storage_task.cancel()
        try:
            await db_service.mark_draft_failed(draft_id)
        except Exception:
            pass
        raise

    # Finalize voice_draft status & audio_storage_path in background without delaying response
    async def _finalize_draft_bg() -> None:
        audio_path: str | None = None
        try:
            audio_path = await storage_task
        except Exception:
            audio_path = None
        await db_service.finalize_voice_draft(draft_id, audio_path)

    asyncio.create_task(_finalize_draft_bg())

    elapsed = time.perf_counter() - started
    response.headers["X-Process-Time-Seconds"] = f"{elapsed:.3f}"
    response.headers["X-ASR-Time-Seconds"] = f"{asr_elapsed:.3f}"
    response.headers["X-Parse-Time-Seconds"] = f"{parse_elapsed:.3f}"
    response.headers["X-DB-Time-Seconds"] = f"{db_elapsed:.3f}"
    logger.info(
        "user=%s processed in %.2fs (asr=%.2fs parse=%.2fs db=%.2fs)",
        user_id,
        elapsed,
        asr_elapsed,
        parse_elapsed,
        db_elapsed,
    )
    return container


@app.get(
    "/api/v1/containers",
    response_model=list[IdeaContainer],
    responses={code: {"model": ErrorResponse} for code in (401, 422, 502)},
)
async def list_containers(
    user_id: str = Query(...),
    auth_user_id: str | None = Depends(get_authenticated_user_id),
) -> list[IdeaContainer]:
    try:
        uid = str(UUID(auth_user_id or user_id))
    except ValueError:
        raise api_error(422, "INVALID_USER_ID", "user_id must be a UUID.")
    try:
        return await db_service.list_user_containers(uid)
    except db_service.DatabaseError:
        logger.exception("list_user_containers failed")
        raise api_error(502, "DB_FAILED", "Could not fetch content containers.")


@app.post(
    "/api/v1/containers/{container_id}/regenerate-hooks",
    response_model=RegenerateHooksResponse,
    responses={code: {"model": ErrorResponse} for code in (401, 422, 502)},
)
async def regenerate_hooks(
    request: Request,
    container_id: str,
    payload: RegenerateHooksRequest = Body(...),
    auth_user_id: str | None = Depends(get_authenticated_user_id),
) -> RegenerateHooksResponse:
    try:
        UUID(container_id)
    except ValueError:
        raise api_error(422, "INVALID_CONTAINER_ID", "container_id must be a UUID.")
    _enforce_ai_rate_limit(request, auth_user_id)
    ai: AIService = app.state.ai
    try:
        hooks = await ai.regenerate_hooks(payload)
        return RegenerateHooksResponse(hook_options=hooks)
    except ContentSafetyError as exc:
        raise api_error(422, "CONTENT_BLOCKED", str(exc))
    except ParsingError:
        raise api_error(502, "PARSE_FAILED", "Could not regenerate hooks right now.")


@app.patch(
    "/api/v1/containers/{container_id}",
    response_model=IdeaContainer,
    responses={code: {"model": ErrorResponse} for code in (401, 404, 422, 502)},
)
async def update_container(
    container_id: str,
    payload: ContainerUpdateRequest = Body(...),
    auth_user_id: str | None = Depends(get_authenticated_user_id),
) -> IdeaContainer:
    try:
        cid = str(UUID(container_id))
    except ValueError:
        raise api_error(422, "INVALID_CONTAINER_ID", "container_id must be a UUID.")
    try:
        return await db_service.update_content_container(cid, payload, owner_user_id=auth_user_id)
    except db_service.ContainerNotFoundError:
        raise api_error(404, "CONTAINER_NOT_FOUND", "Content container not found.")
    except db_service.DatabaseError:
        logger.exception("update_content_container failed")
        raise api_error(502, "DB_FAILED", "Could not update content container.")


@app.delete(
    "/api/v1/containers/{container_id}",
    response_model=ContainerDeleteResponse,
    responses={code: {"model": ErrorResponse} for code in (401, 404, 422, 502)},
)
async def delete_container(
    container_id: str,
    auth_user_id: str | None = Depends(get_authenticated_user_id),
) -> ContainerDeleteResponse:
    try:
        cid = str(UUID(container_id))
    except ValueError:
        raise api_error(422, "INVALID_CONTAINER_ID", "container_id must be a UUID.")
    try:
        result = await db_service.delete_content_container(cid, owner_user_id=auth_user_id)
    except db_service.ContainerNotFoundError:
        raise api_error(404, "CONTAINER_NOT_FOUND", "Content container not found.")
    except db_service.DatabaseError:
        logger.exception("delete_content_container failed")
        raise api_error(502, "DB_FAILED", "Could not delete content container.")
    return ContainerDeleteResponse(**result)


@app.post(
    "/api/v1/containers/{container_id}/schedule-to-drafted",
    response_model=DraftedSyncResponse,
    responses={code: {"model": ErrorResponse} for code in (401, 404, 422, 502)},
)
async def schedule_to_drafted(
    container_id: str,
    payload: DraftedSyncRequest | None = Body(default=None),
    auth_user_id: str | None = Depends(get_authenticated_user_id),
) -> DraftedSyncResponse:
    try:
        container_id = str(UUID(container_id))
    except ValueError:
        raise api_error(422, "INVALID_CONTAINER_ID", "container_id must be a UUID.")
    try:
        result = await db_service.sync_to_drafted_workspace(
            container_id, payload, target_user_id=auth_user_id
        )
    except db_service.ContainerNotFoundError:
        raise api_error(404, "CONTAINER_NOT_FOUND", "Content container not found.")
    except db_service.DatabaseError:
        logger.exception("sync_to_drafted_workspace failed")
        raise api_error(502, "DB_FAILED", "Could not sync to Drafted.")
    return DraftedSyncResponse(**result)
