"""Risoluzione e metadati del file logo.png pre-impostato."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from PIL import Image

from .config import get_settings

APP_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class LogoInfo:
    available: bool
    path: Optional[Path]
    width: int = 0
    height: int = 0
    aspect_ratio: float = 1.0
    version_tag: str = ""

    def to_dict(self) -> dict:
        return {
            "available": self.available,
            "width": self.width,
            "height": self.height,
            "aspect_ratio": round(self.aspect_ratio, 4),
            "version_tag": self.version_tag,
        }


def resolve_logo_path() -> Optional[Path]:
    """Individua logo.png in ordine di priorità:
    1. Variabile d'ambiente LOGO_PATH
    2. {DATA_DIR}/logo.png (sostituibile senza rebuild)
    3. /app/logo.png (copiato dalla root del progetto a build-time)
    4. <project_root>/logo.png (sviluppo/test locali)
    """
    candidates: list[Path] = []
    env_path = os.environ.get("LOGO_PATH", "").strip()
    if env_path:
        candidates.append(Path(env_path))

    candidates.append(get_settings().data_dir / "logo.png")
    candidates.append(Path("/app/logo.png"))
    candidates.append(APP_ROOT / "logo.png")

    seen: set[Path] = set()
    for path in candidates:
        try:
            resolved = path.resolve()
        except OSError:
            continue
        if resolved in seen:
            continue
        seen.add(resolved)
        if resolved.is_file():
            return resolved
    return None


def get_logo_info() -> LogoInfo:
    """Restituisce i metadati del logo se disponibile e leggibile da Pillow."""
    path = resolve_logo_path()
    if path is None:
        return LogoInfo(available=False, path=None)

    try:
        stat = path.stat()
        with Image.open(path) as img:
            w, h = img.size
        if w <= 0 or h <= 0:
            return LogoInfo(available=False, path=None)
        version_tag = f"{int(stat.st_mtime_ns)}-{stat.st_size}"
        return LogoInfo(
            available=True,
            path=path,
            width=w,
            height=h,
            aspect_ratio=w / h,
            version_tag=version_tag,
        )
    except Exception:
        return LogoInfo(available=False, path=None)
