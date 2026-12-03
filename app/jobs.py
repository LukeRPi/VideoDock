"""Gestore coda lavori asincroni lato server (proxy 480p ed esportazione finale)."""

from __future__ import annotations

import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import storage
from .config import get_settings
from .models import VideoMeta
from .video_engine import VideoProcessingError, export_video, generate_proxy

logger = logging.getLogger(__name__)


def _safe_download_filename(project_name: str) -> str:
    cleaned = re.sub(r"[^\w\s-]+", "", project_name, flags=re.UNICODE).strip()
    cleaned = re.sub(r"\s+", "_", cleaned)[:60]
    return f"{cleaned or 'video'}_con_testi.mp4"


class JobManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cancel_flags: dict[str, threading.Event] = {}
        self._executor: ThreadPoolExecutor | None = None

    def _get_executor(self) -> ThreadPoolExecutor:
        with self._lock:
            if self._executor is None:
                workers = get_settings().max_concurrent_jobs
                self._executor = ThreadPoolExecutor(
                    max_workers=workers, thread_name_prefix="videodock-worker"
                )
            return self._executor

    def cancel_project(self, project_id: str) -> None:
        with self._lock:
            flag = self._cancel_flags.get(project_id)
            if flag:
                flag.set()

    def _register_cancel_flag(self, project_id: str) -> threading.Event:
        with self._lock:
            event = threading.Event()
            self._cancel_flags[project_id] = event
            return event

    def _clear_cancel_flag(self, project_id: str) -> None:
        with self._lock:
            self._cancel_flags.pop(project_id, None)

    def submit_proxy_job(self, project_id: str, input_path: Path, meta: VideoMeta) -> None:
        cancel_event = self._register_cancel_flag(project_id)

        def _worker() -> None:
            def _on_progress(pct: int, msg: str) -> None:
                proj = storage.load_project(project_id)
                if proj and proj.status == "processing_proxy":
                    proj.progress = pct
                    proj.status_message = msg
                    storage.save_project(proj, touch=False)

            try:
                generate_proxy(
                    input_path=input_path,
                    proxy_output=storage.proxy_path(project_id),
                    thumb_output=storage.thumb_path(project_id),
                    meta=meta,
                    progress_cb=_on_progress,
                    cancel_check=cancel_event.is_set,
                )
                proj = storage.load_project(project_id)
                if proj:
                    proj.status = "ready"
                    proj.progress = 100
                    proj.status_message = "Pronto"
                    proj.error_message = None
                    storage.save_project(proj)
            except VideoProcessingError as exc:
                proj = storage.load_project(project_id)
                if proj:
                    proj.status = "error"
                    proj.progress = 0
                    proj.status_message = "Errore nella preparazione del video"
                    proj.error_message = str(exc)
                    storage.save_project(proj)
            except Exception as exc:
                logger.exception("Errore inatteso nel job proxy %s", project_id)
                proj = storage.load_project(project_id)
                if proj:
                    proj.status = "error"
                    proj.progress = 0
                    proj.status_message = "Errore imprevisto"
                    proj.error_message = str(exc)
                    storage.save_project(proj)
            finally:
                self._clear_cancel_flag(project_id)

        self._get_executor().submit(_worker)

    def submit_export_job(self, project_id: str) -> None:
        cancel_event = self._register_cancel_flag(project_id)

        def _worker() -> None:
            def _on_progress(pct: int, msg: str) -> None:
                proj = storage.load_project(project_id)
                if proj and proj.status == "exporting":
                    proj.progress = pct
                    proj.status_message = msg
                    storage.save_project(proj, touch=False)

            proj = storage.load_project(project_id)
            if not proj or not proj.video:
                self._clear_cancel_flag(project_id)
                return

            input_path = storage.find_original_video(project_id)
            if not input_path or not input_path.exists():
                proj.status = "error"
                proj.error_message = "File video originale non trovato sul server."
                storage.save_project(proj)
                self._clear_cancel_flag(project_id)
                return

            try:
                encoder_used = export_video(
                    input_path=input_path,
                    output_path=storage.export_path(project_id),
                    work_dir=storage.project_dir(project_id) / "work",
                    meta=proj.video,
                    overlays=proj.overlays,
                    logo=proj.logo,
                    progress_cb=_on_progress,
                    cancel_check=cancel_event.is_set,
                )
                proj = storage.load_project(project_id)
                if proj:
                    proj.status = "ready"
                    proj.progress = 100
                    proj.status_message = f"Video finale pronto ({encoder_used})"
                    proj.error_message = None
                    proj.last_export_filename = _safe_download_filename(proj.name)
                    proj.last_export_at = storage.utc_now_iso()
                    proj.has_export = True
                    storage.save_project(proj)
            except VideoProcessingError as exc:
                proj = storage.load_project(project_id)
                if proj:
                    proj.status = "ready"
                    proj.progress = 0
                    proj.status_message = "Esportazione non riuscita"
                    proj.error_message = str(exc)
                    storage.save_project(proj)
            except Exception as exc:
                logger.exception("Errore inatteso nell'esportazione %s", project_id)
                proj = storage.load_project(project_id)
                if proj:
                    proj.status = "ready"
                    proj.progress = 0
                    proj.status_message = "Errore imprevisto durante l'esportazione"
                    proj.error_message = str(exc)
                    storage.save_project(proj)
            finally:
                self._clear_cancel_flag(project_id)

        self._get_executor().submit(_worker)

    def shutdown(self) -> None:
        with self._lock:
            for ev in self._cancel_flags.values():
                ev.set()
            if self._executor is not None:
                self._executor.shutdown(wait=False, cancel_futures=True)
                self._executor = None


job_manager = JobManager()
