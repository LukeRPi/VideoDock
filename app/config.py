"""Configurazione centralizzata da variabili d'ambiente per VideoDock2."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on", "si", "s"}


def _parse_int(value: str | None, default: int, minimum: int = 0) -> int:
    if value is None or not value.strip():
        return default
    try:
        parsed = int(value.strip())
        return max(minimum, parsed)
    except ValueError:
        return default


def _load_or_create_secret(data_dir: Path, env_secret: str) -> str:
    if env_secret:
        return env_secret
    data_dir.mkdir(parents=True, exist_ok=True)
    secret_file = data_dir / ".secret_key"
    if secret_file.exists():
        stored = secret_file.read_text(encoding="utf-8").strip()
        if stored:
            return stored
    generated = secrets.token_hex(32)
    secret_file.write_text(generated, encoding="utf-8")
    try:
        os.chmod(secret_file, 0o600)
    except OSError:
        pass
    return generated


@dataclass
class Settings:
    data_dir: Path
    app_password: str
    secret_key: str
    retention_days: int
    max_upload_mb: int
    ffmpeg_hwaccel: str
    ffmpeg_hwaccel_fallback: bool
    ffmpeg_vaapi_device: str
    ffmpeg_crf: int
    ffmpeg_preset: str
    proxy_max_height: int
    max_concurrent_jobs: int
    port: int

    @property
    def projects_dir(self) -> Path:
        return self.data_dir / "projects"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


def load_settings() -> Settings:
    data_dir = Path(os.environ.get("DATA_DIR", "/data")).resolve()
    hwaccel = os.environ.get("FFMPEG_HWACCEL", "none").strip().lower()
    if hwaccel not in {"none", "vaapi", "nvenc"}:
        hwaccel = "none"

    preset = os.environ.get("FFMPEG_PRESET", "medium").strip().lower()
    allowed_presets = {
        "ultrafast",
        "superfast",
        "veryfast",
        "faster",
        "fast",
        "medium",
        "slow",
        "slower",
        "veryslow",
    }
    if preset not in allowed_presets:
        preset = "medium"

    return Settings(
        data_dir=data_dir,
        app_password=os.environ.get("APP_PASSWORD", "").strip(),
        secret_key=_load_or_create_secret(
            data_dir, os.environ.get("SECRET_KEY", "").strip()
        ),
        retention_days=_parse_int(os.environ.get("RETENTION_DAYS"), default=7, minimum=0),
        max_upload_mb=_parse_int(os.environ.get("MAX_UPLOAD_MB"), default=2048, minimum=10),
        ffmpeg_hwaccel=hwaccel,
        ffmpeg_hwaccel_fallback=_parse_bool(
            os.environ.get("FFMPEG_HWACCEL_FALLBACK"), default=True
        ),
        ffmpeg_vaapi_device=os.environ.get(
            "FFMPEG_VAAPI_DEVICE", "/dev/dri/renderD128"
        ).strip(),
        ffmpeg_crf=min(51, _parse_int(os.environ.get("FFMPEG_CRF"), default=20, minimum=10)),
        ffmpeg_preset=preset,
        proxy_max_height=min(
            1080, _parse_int(os.environ.get("PROXY_MAX_HEIGHT"), default=480, minimum=240)
        ),
        max_concurrent_jobs=min(
            4, _parse_int(os.environ.get("MAX_CONCURRENT_JOBS"), default=1, minimum=1)
        ),
        port=_parse_int(os.environ.get("PORT"), default=8080, minimum=1),
    )


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = load_settings()
    return _settings


def reload_settings() -> Settings:
    global _settings
    _settings = load_settings()
    return _settings
