"""Persistenza atomica dei progetti su /data e pulizia automatica retention."""

from __future__ import annotations

import logging
import os
import re
import shutil
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from .config import get_settings
from .models import Project, ProjectSummary

logger = logging.getLogger(__name__)

PROJECT_ID_RE = re.compile(r"^[a-f0-9]{12,64}$")
_store_lock = threading.RLock()


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_project_id(project_id: str) -> str:
    if not PROJECT_ID_RE.match(project_id):
        raise ValueError("Identificativo progetto non valido")
    return project_id


def ensure_storage_dirs() -> Path:
    projects_dir = get_settings().projects_dir
    projects_dir.mkdir(parents=True, exist_ok=True)
    return projects_dir


def project_dir(project_id: str) -> Path:
    validate_project_id(project_id)
    return ensure_storage_dirs() / project_id


def project_json_path(project_id: str) -> Path:
    return project_dir(project_id) / "project.json"


def proxy_path(project_id: str) -> Path:
    return project_dir(project_id) / "proxy.mp4"


def thumb_path(project_id: str) -> Path:
    return project_dir(project_id) / "thumb.jpg"


def export_path(project_id: str) -> Path:
    return project_dir(project_id) / "export.mp4"


def find_original_video(project_id: str) -> Optional[Path]:
    pdir = project_dir(project_id)
    if not pdir.exists():
        return None
    for item in pdir.iterdir():
        if item.is_file() and item.name.startswith("original."):
            return item
    return None


def create_project(name: str) -> Project:
    now = utc_now_iso()
    pid = uuid.uuid4().hex
    clean_name = name.strip()[:120] or "Nuovo progetto"
    project = Project(
        id=pid,
        name=clean_name,
        created_at=now,
        updated_at=now,
        status="uploading",
        progress=0,
        status_message="Caricamento del video in corso...",
    )
    with _store_lock:
        pdir = project_dir(pid)
        pdir.mkdir(parents=True, exist_ok=True)
        save_project(project)
    return project


def save_project(project: Project, touch: bool = True) -> Project:
    if touch:
        project.updated_at = utc_now_iso()
    project.has_export = export_path(project.id).exists()
    with _store_lock:
        pdir = project_dir(project.id)
        pdir.mkdir(parents=True, exist_ok=True)
        target = project_json_path(project.id)
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(project.model_dump_json(indent=2), encoding="utf-8")
        os.replace(tmp, target)
    return project


def load_project(project_id: str) -> Optional[Project]:
    try:
        target = project_json_path(project_id)
    except ValueError:
        return None
    with _store_lock:
        if not target.exists():
            return None
        try:
            data = target.read_text(encoding="utf-8")
            project = Project.model_validate_json(data)
            project.has_export = export_path(project.id).exists()
            return project
        except Exception as exc:
            logger.warning("Impossibile leggere il progetto %s: %s", project_id, exc)
            return None


def list_projects() -> list[ProjectSummary]:
    projects_dir = ensure_storage_dirs()
    summaries: list[ProjectSummary] = []
    with _store_lock:
        for entry in projects_dir.iterdir():
            if not entry.is_dir():
                continue
            project = load_project(entry.name)
            if not project:
                continue
            summaries.append(
                ProjectSummary(
                    id=project.id,
                    name=project.name,
                    created_at=project.created_at,
                    updated_at=project.updated_at,
                    status=project.status,
                    progress=project.progress,
                    overlay_count=len(project.overlays),
                    duration=project.video.duration if project.video else None,
                    has_export=project.has_export,
                    has_thumb=thumb_path(project.id).exists(),
                )
            )
    summaries.sort(key=lambda s: s.updated_at, reverse=True)
    return summaries


def delete_project(project_id: str) -> bool:
    try:
        pdir = project_dir(project_id)
    except ValueError:
        return False
    with _store_lock:
        if not pdir.exists():
            return False
        shutil.rmtree(pdir, ignore_errors=True)
        return True


def recover_interrupted_projects() -> None:
    """Riporta in uno stato coerente eventuali progetti interrotti da un riavvio del container."""
    projects_dir = ensure_storage_dirs()
    with _store_lock:
        for entry in projects_dir.iterdir():
            if not entry.is_dir():
                continue
            project = load_project(entry.name)
            if not project:
                continue
            if project.status in {"uploading", "processing_proxy", "exporting"}:
                if proxy_path(project.id).exists() and project.video is not None:
                    project.status = "ready"
                    project.progress = 100
                    project.status_message = "Pronto"
                    project.error_message = None
                else:
                    project.status = "error"
                    project.progress = 0
                    project.status_message = "Elaborazione interrotta"
                    project.error_message = (
                        "L'elaborazione precedente è stata interrotta. "
                        "Ricarica il video per riprovare."
                    )
                save_project(project, touch=False)


def cleanup_expired_projects(retention_days: Optional[int] = None) -> int:
    """Rimuove i progetti non modificati da più di retention_days giorni."""
    days = get_settings().retention_days if retention_days is None else retention_days
    if days <= 0:
        return 0

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    removed = 0
    projects_dir = ensure_storage_dirs()

    with _store_lock:
        for entry in list(projects_dir.iterdir()):
            if not entry.is_dir():
                continue
            project = load_project(entry.name)
            if project is None:
                # Cartella orfana: verifica mtime
                mtime = datetime.fromtimestamp(entry.stat().st_mtime, tz=timezone.utc)
                if mtime < cutoff:
                    shutil.rmtree(entry, ignore_errors=True)
                    removed += 1
                continue

            if project.status in {"uploading", "processing_proxy", "exporting"}:
                continue

            try:
                updated = datetime.fromisoformat(project.updated_at)
                if updated.tzinfo is None:
                    updated = updated.replace(tzinfo=timezone.utc)
            except ValueError:
                updated = datetime.fromtimestamp(entry.stat().st_mtime, tz=timezone.utc)

            if updated < cutoff:
                shutil.rmtree(entry, ignore_errors=True)
                removed += 1
                logger.info("Rimosso progetto scaduto %s (%s)", project.id, project.name)

    return removed
