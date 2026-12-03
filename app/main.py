"""Applicazione FastAPI principale per VideoDock2."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

import aiofiles
from fastapi import FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, fonts, logo as logo_mod, renderer, storage
from .config import get_settings
from .jobs import job_manager
from .models import Project, ProjectSummary, ProjectUpdate
from .video_engine import VideoProcessingError, probe_video

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
ALLOWED_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".mpg", ".mpeg", ".wmv"}
UPLOAD_CHUNK_BYTES = 1024 * 1024  # 1 MB


class LoginPayload(BaseModel):
    password: str


async def _cleanup_loop() -> None:
    while True:
        try:
            removed = await asyncio.to_thread(storage.cleanup_expired_projects)
            if removed:
                logger.info("Pulizia automatica completata: %d progetti rimossi", removed)
        except Exception:
            logger.exception("Errore nel task di pulizia automatica")
        await asyncio.sleep(3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    storage.ensure_storage_dirs()
    storage.recover_interrupted_projects()
    storage.cleanup_expired_projects()
    cleanup_task = asyncio.create_task(_cleanup_loop())
    logger.info(
        "VideoDock2 avviato (hwaccel=%s, retention=%d giorni, auth=%s)",
        get_settings().ffmpeg_hwaccel,
        get_settings().retention_days,
        "attiva" if auth.is_auth_enabled() else "disattiva",
    )
    try:
        yield
    finally:
        cleanup_task.cancel()
        job_manager.shutdown()


app = FastAPI(title="VideoDock2", version="1.0.0", lifespan=lifespan)
app.middleware("http")(auth.auth_middleware)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ---------------------------------------------------------------------------
# Pagine HTML e Autenticazione
# ---------------------------------------------------------------------------


@app.get("/", include_in_schema=False)
async def index_page():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/login", include_in_schema=False)
async def login_page():
    if not auth.is_auth_enabled():
        return RedirectResponse(url="/", status_code=303)
    return FileResponse(STATIC_DIR / "login.html")


@app.get("/api/health")
async def health():
    settings = get_settings()
    return {
        "status": "ok",
        "auth_enabled": auth.is_auth_enabled(),
        "hwaccel": settings.ffmpeg_hwaccel,
        "retention_days": settings.retention_days,
        "max_upload_mb": settings.max_upload_mb,
        "fonts_count": len(fonts.FONT_SPECS),
        "logo_available": logo_mod.get_logo_info().available,
    }


@app.get("/api/auth/status")
async def auth_status(request: Request):
    enabled = auth.is_auth_enabled()
    authenticated = (
        True
        if not enabled
        else auth.verify_session_token(request.cookies.get(auth.SESSION_COOKIE_NAME))
    )
    return {"enabled": enabled, "authenticated": authenticated}


@app.post("/api/auth/login")
async def auth_login(payload: LoginPayload):
    if not auth.is_auth_enabled():
        return {"ok": True}
    if not auth.verify_password(payload.password):
        raise HTTPException(status_code=401, detail="Password non corretta.")
    token = auth.create_session_token()
    response = JSONResponse({"ok": True})
    response.set_cookie(
        key=auth.SESSION_COOKIE_NAME,
        value=token,
        max_age=auth.SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
    )
    return response


@app.post("/api/auth/logout")
async def auth_logout():
    response = JSONResponse({"ok": True})
    response.delete_cookie(key=auth.SESSION_COOKIE_NAME)
    return response


# ---------------------------------------------------------------------------
# Font locali condivisi tra browser e server
# ---------------------------------------------------------------------------


@app.get("/api/fonts")
async def get_fonts():
    return {"fonts": fonts.list_fonts()}


@app.get("/api/fonts/{font_id}.font")
@app.get("/api/fonts/{font_id}.ttf")
async def get_font_file(font_id: str):
    valid_ids = {f.id for f in fonts.FONT_SPECS}
    if font_id not in valid_ids:
        raise HTTPException(status_code=404, detail="Font non trovato.")
    path = fonts.resolve_font_path(font_id)
    media_type = "font/otf" if path.suffix.lower() == ".otf" else "font/ttf"
    return FileResponse(
        path,
        media_type=media_type,
        headers={"Cache-Control": "public, max-age=86400"},
    )


# ---------------------------------------------------------------------------
# Logo pre-impostato (logo.png) + anteprima leggera con alone blur/feather
# ---------------------------------------------------------------------------


@app.get("/api/logo/info")
async def get_logo_info_endpoint():
    return logo_mod.get_logo_info().to_dict()


@app.get("/api/logo/preview")
async def get_logo_preview(
    glow_color: str = Query(default="none"),
    glow_spread: float = Query(default=0.25, ge=0.0, le=1.0),
    glow_softness: float = Query(default=0.40, ge=0.0, le=1.0),
):
    info = logo_mod.get_logo_info()
    if not info.available or info.path is None:
        raise HTTPException(status_code=404, detail="Nessun file logo.png disponibile sul server.")

    color = glow_color if glow_color in {"none", "white", "black"} else "none"
    # Quantizza a passi del 2% per massimizzare i cache hit durante lo scorrimento degli slider
    spread_bucket = int(round(glow_spread * 100 / 2.0) * 2)
    softness_bucket = int(round(glow_softness * 100 / 2.0) * 2)

    png_bytes = await asyncio.to_thread(
        renderer.render_logo_preview_png_bytes,
        str(info.path),
        info.version_tag,
        color,
        spread_bucket,
        softness_bucket,
    )
    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=300"},
    )


# ---------------------------------------------------------------------------
# Progetti, Upload Streaming, Proxy ed Esportazione
# ---------------------------------------------------------------------------


@app.get("/api/projects", response_model=list[ProjectSummary])
async def list_projects():
    return storage.list_projects()


@app.post("/api/projects", response_model=Project, status_code=201)
async def upload_project(file: UploadFile = File(...)):
    settings = get_settings()
    orig_name = Path(file.filename or "video.mp4").name
    ext = Path(orig_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Formato '{ext or 'sconosciuto'}' non supportato. "
                "Usa un video MP4, MOV, MKV, AVI o WebM."
            ),
        )

    project_title = Path(orig_name).stem or "Nuovo video"
    project = storage.create_project(project_title)
    dest_path = storage.project_dir(project.id) / f"original{ext}"

    written = 0
    try:
        async with aiofiles.open(dest_path, "wb") as out_file:
            while True:
                chunk = await file.read(UPLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                written += len(chunk)
                if written > settings.max_upload_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Il video supera il limite massimo di {settings.max_upload_mb} MB.",
                    )
                await out_file.write(chunk)
    except HTTPException:
        storage.delete_project(project.id)
        raise
    except Exception as exc:
        storage.delete_project(project.id)
        logger.exception("Errore durante l'upload del video")
        raise HTTPException(
            status_code=500, detail=f"Errore durante il salvataggio del video: {exc}"
        ) from exc
    finally:
        await file.close()

    if written == 0:
        storage.delete_project(project.id)
        raise HTTPException(status_code=400, detail="Il file caricato è vuoto.")

    try:
        meta = await asyncio.to_thread(probe_video, dest_path, orig_name)
    except VideoProcessingError as exc:
        storage.delete_project(project.id)
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    project.video = meta
    project.status = "processing_proxy"
    project.progress = 5
    project.status_message = "Preparazione anteprima leggera..."
    storage.save_project(project)

    job_manager.submit_proxy_job(project.id, dest_path, meta)
    return project


@app.get("/api/projects/{project_id}", response_model=Project)
async def get_project(project_id: str):
    project = storage.load_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Progetto non trovato.")
    return project


@app.put("/api/projects/{project_id}", response_model=Project)
async def update_project(project_id: str, payload: ProjectUpdate):
    project = storage.load_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Progetto non trovato.")
    if project.status == "exporting":
        raise HTTPException(
            status_code=409,
            detail="Attendi la fine dell'esportazione prima di modificare il progetto.",
        )

    if payload.name is not None:
        cleaned = payload.name.strip()
        if cleaned:
            project.name = cleaned[:120]

    # Normalizza eventuali tempi fuori dalla durata reale del video
    duration = project.video.duration if project.video else None
    normalized_overlays = []
    for ov in payload.overlays:
        if duration is not None:
            ov.start_time = max(0.0, min(ov.start_time, max(0.0, duration - 0.1)))
            ov.end_time = max(ov.start_time + 0.1, min(ov.end_time, duration))
        normalized_overlays.append(ov)

    project.overlays = normalized_overlays
    if payload.logo is not None:
        project.logo = payload.logo
    return storage.save_project(project)


@app.delete("/api/projects/{project_id}")
async def delete_project(project_id: str):
    job_manager.cancel_project(project_id)
    deleted = storage.delete_project(project_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Progetto non trovato.")
    return {"deleted": True}


@app.get("/api/projects/{project_id}/proxy")
async def get_proxy_video(project_id: str):
    project = storage.load_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Progetto non trovato.")
    path = storage.proxy_path(project_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Anteprima non ancora pronta.")
    return FileResponse(path, media_type="video/mp4")


@app.get("/api/projects/{project_id}/thumb")
async def get_project_thumb(project_id: str):
    path = storage.thumb_path(project_id)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Miniatura non disponibile.")
    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={"Cache-Control": "public, max-age=3600"},
    )


@app.post("/api/projects/{project_id}/export", response_model=Project)
async def start_export(project_id: str):
    project = storage.load_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Progetto non trovato.")
    if project.status == "processing_proxy":
        raise HTTPException(
            status_code=409,
            detail="Attendi il completamento della preparazione del video.",
        )
    if project.status == "exporting":
        return project
    if not project.video:
        raise HTTPException(status_code=400, detail="Nessun video associato al progetto.")

    project.status = "exporting"
    project.progress = 1
    project.status_message = "Avvio creazione del video finale..."
    project.error_message = None
    storage.save_project(project)

    job_manager.submit_export_job(project.id)
    return project


@app.get("/api/projects/{project_id}/export/download")
async def download_export(project_id: str):
    project = storage.load_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Progetto non trovato.")
    path = storage.export_path(project_id)
    if not path.exists():
        raise HTTPException(
            status_code=404,
            detail="Nessun video esportato disponibile. Avvia prima la creazione del video finale.",
        )
    filename = project.last_export_filename or "video_con_testi.mp4"
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=filename,
    )
