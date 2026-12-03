"""Modelli dati Pydantic per progetti e testi in sovraimpressione."""

from __future__ import annotations

import re
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class TextOverlay(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    text: str = Field(default="Nuovo testo", max_length=1000)
    x: float = Field(default=0.5, ge=0.0, le=1.0)
    y: float = Field(default=0.82, ge=0.0, le=1.0)
    start_time: float = Field(default=0.0, ge=0.0)
    end_time: float = Field(default=4.0, gt=0.0)
    font_id: str = Field(default="moderno", min_length=1, max_length=32)
    font_size: float = Field(default=0.06, ge=0.012, le=0.25)
    color: str = Field(default="#FFFFFF")
    bg_style: Literal["box", "outline", "none"] = Field(default="box")
    bg_color: str = Field(default="#000000")
    fade: bool = Field(default=True)

    @field_validator("color", "bg_color")
    @classmethod
    def validate_hex_color(cls, value: str) -> str:
        cleaned = value.strip()
        if not HEX_COLOR_RE.match(cleaned):
            raise ValueError("Colore non valido: usa il formato esadecimale #RRGGBB")
        return cleaned.upper()

    @model_validator(mode="after")
    def validate_timing(self) -> "TextOverlay":
        if self.end_time <= self.start_time:
            self.end_time = round(self.start_time + 0.5, 3)
        return self


class LogoOverlay(BaseModel):
    enabled: bool = Field(default=False)
    x: float = Field(default=0.88, ge=0.0, le=1.0)
    y: float = Field(default=0.14, ge=0.0, le=1.0)
    size: float = Field(default=0.16, ge=0.04, le=0.70)
    glow_color: Literal["none", "white", "black"] = Field(default="none")
    glow_spread: float = Field(default=0.25, ge=0.0, le=1.0)
    glow_softness: float = Field(default=0.40, ge=0.0, le=1.0)


class VideoMeta(BaseModel):
    width: int = Field(..., gt=0)
    height: int = Field(..., gt=0)
    duration: float = Field(..., gt=0.0)
    fps: float = Field(default=30.0, gt=0.0)
    has_audio: bool = Field(default=False)
    original_filename: str = Field(default="video.mp4")
    file_size: int = Field(default=0, ge=0)


ProjectStatus = Literal[
    "uploading",
    "processing_proxy",
    "ready",
    "exporting",
    "error",
]


class Project(BaseModel):
    id: str
    name: str
    created_at: str
    updated_at: str
    status: ProjectStatus = "uploading"
    progress: int = Field(default=0, ge=0, le=100)
    status_message: str = ""
    error_message: Optional[str] = None
    video: Optional[VideoMeta] = None
    overlays: list[TextOverlay] = Field(default_factory=list)
    logo: LogoOverlay = Field(default_factory=LogoOverlay)
    last_export_filename: Optional[str] = None
    last_export_at: Optional[str] = None
    has_export: bool = False


class ProjectSummary(BaseModel):
    id: str
    name: str
    created_at: str
    updated_at: str
    status: ProjectStatus
    progress: int
    overlay_count: int
    duration: Optional[float] = None
    has_export: bool = False
    has_thumb: bool = False


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    overlays: list[TextOverlay] = Field(default_factory=list)
    logo: Optional[LogoOverlay] = None
