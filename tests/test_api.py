"""Test end-to-end delle API FastAPI (upload, bozze, export, auth opzionale, retention cleanup)."""

from __future__ import annotations

import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app import storage
from app.config import reload_settings
from app.main import app


def _make_clip(path: Path) -> None:
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "lavfi",
        "-i",
        "color=c=0x223344:s=640x360:d=2.0:r=24",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr


def _wait_ready(client: TestClient, project_id: str, timeout: float = 20.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        res = client.get(f"/api/projects/{project_id}")
        assert res.status_code == 200
        data = res.json()
        if data["status"] in {"ready", "error"}:
            return data
        time.sleep(0.2)
    raise AssertionError("Timeout attesa completamento job")


def test_full_project_lifecycle_and_retention(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("APP_PASSWORD", "")
    monkeypatch.setenv("RETENTION_DAYS", "7")
    monkeypatch.setenv("FFMPEG_PRESET", "ultrafast")
    reload_settings()

    clip = tmp_path / "vacanza.mp4"
    _make_clip(clip)

    with TestClient(app) as client:
        # Health & Fonts
        h = client.get("/api/health")
        assert h.status_code == 200
        assert h.json()["status"] == "ok"
        assert h.json()["auth_enabled"] is False

        f = client.get("/api/fonts")
        assert f.status_code == 200
        assert len(f.json()["fonts"]) == 5

        ttf = client.get("/api/fonts/moderno.ttf")
        assert ttf.status_code == 200
        assert len(ttf.content) > 1000

        # Upload video
        with clip.open("rb") as fh:
            up = client.post(
                "/api/projects",
                files={"file": ("vacanza.mp4", fh, "video/mp4")},
            )
        assert up.status_code == 201
        project_id = up.json()["id"]

        ready = _wait_ready(client, project_id)
        assert ready["status"] == "ready"

        # Proxy e miniatura raggiungibili
        assert client.get(f"/api/projects/{project_id}/proxy").status_code == 200
        assert client.get(f"/api/projects/{project_id}/thumb").status_code == 200

        # Salvataggio bozza con testi
        upd = client.put(
            f"/api/projects/{project_id}",
            json={
                "name": "Vacanza al mare",
                "overlays": [
                    {
                        "id": "t1",
                        "text": "Estate 2026\nRicordi",
                        "x": 0.5,
                        "y": 0.5,
                        "start_time": 0.2,
                        "end_time": 1.8,
                        "font_id": "elegante",
                        "font_size": 0.08,
                        "color": "#FFFFFF",
                        "bg_style": "box",
                        "bg_color": "#000000",
                        "fade": True,
                    }
                ],
            },
        )
        assert upd.status_code == 200
        assert upd.json()["name"] == "Vacanza al mare"
        assert len(upd.json()["overlays"]) == 1

        # Export finale
        exp = client.post(f"/api/projects/{project_id}/export")
        assert exp.status_code == 200
        done = _wait_ready(client, project_id)
        assert done["status"] == "ready"
        assert done["has_export"] is True
        assert done["error_message"] is None

        # Download MP4 esportato
        dl = client.get(f"/api/projects/{project_id}/export/download")
        assert dl.status_code == 200
        assert dl.headers["content-type"] == "video/mp4"
        assert len(dl.content) > 1000

        # Test pulizia retention (simula progetto vecchio di 10 giorni)
        proj = storage.load_project(project_id)
        assert proj is not None
        proj.updated_at = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
        storage.save_project(proj, touch=False)

        removed = storage.cleanup_expired_projects(retention_days=7)
        assert removed == 1
        assert client.get(f"/api/projects/{project_id}").status_code == 404


def test_optional_password_protection(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data_auth"))
    monkeypatch.setenv("APP_PASSWORD", "segreto123")
    reload_settings()

    with TestClient(app) as client:
        # API protetta senza login -> 401
        res = client.get("/api/projects")
        assert res.status_code == 401

        # Home senza login -> redirect a /login
        home = client.get("/", follow_redirects=False)
        assert home.status_code == 303
        assert home.headers["location"] == "/login"

        # Password errata -> 401
        bad = client.post("/api/auth/login", json={"password": "wrong"})
        assert bad.status_code == 401

        # Password corretta -> cookie di sessione valido
        ok = client.post("/api/auth/login", json={"password": "segreto123"})
        assert ok.status_code == 200

        # Ora /api/projects funziona
        res_ok = client.get("/api/projects")
        assert res_ok.status_code == 200
        assert res_ok.json() == []
