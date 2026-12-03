"""Rendering lato server dei testi multiriga e del logo con alone blur/feather (Pillow)."""

from __future__ import annotations

import io
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .fonts import resolve_font_path
from .models import LogoOverlay, TextOverlay


@dataclass(frozen=True)
class RenderedOverlay:
    overlay: TextOverlay
    png_path: Path
    width: int
    height: int
    pos_x: int
    pos_y: int


@dataclass(frozen=True)
class RenderedLogo:
    png_path: Path
    core_width: int
    core_height: int
    width: int
    height: int
    pos_x: int
    pos_y: int


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    cleaned = hex_color.strip().lstrip("#")
    return (
        int(cleaned[0:2], 16),
        int(cleaned[2:4], 16),
        int(cleaned[4:6], 16),
    )


def render_overlay_png(
    overlay: TextOverlay,
    video_width: int,
    video_height: int,
    output_path: Path,
) -> RenderedOverlay | None:
    """Genera un PNG RGBA ritagliato per un singolo testo e calcola la posizione sul video."""
    normalized_text = overlay.text.replace("\r\n", "\n").replace("\r", "\n")
    if not normalized_text.strip():
        return None

    font_px = max(12, round(overlay.font_size * video_height))
    line_spacing = max(2, round(font_px * 0.25))
    font_path = resolve_font_path(overlay.font_id)
    font = ImageFont.truetype(str(font_path), size=font_px)

    text_rgb = hex_to_rgb(overlay.color)
    bg_rgb = hex_to_rgb(overlay.bg_color)

    stroke_width = (
        max(2, round(font_px * 0.085)) if overlay.bg_style == "outline" else 0
    )

    dummy_img = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    dummy_draw = ImageDraw.Draw(dummy_img)
    bbox = dummy_draw.multiline_textbbox(
        (0, 0),
        normalized_text,
        font=font,
        align="center",
        spacing=line_spacing,
        stroke_width=stroke_width,
    )
    left, top, right, bottom = bbox
    text_w = max(1, int(round(right - left)))
    text_h = max(1, int(round(bottom - top)))

    if overlay.bg_style == "box":
        pad_x = max(8, round(font_px * 0.42))
        pad_y = max(5, round(font_px * 0.24))
        radius = max(4, round(font_px * 0.20))
        shadow_offset = 0
    elif overlay.bg_style == "outline":
        pad_x = stroke_width + 4
        pad_y = stroke_width + 4
        radius = 0
        shadow_offset = 0
    else:
        shadow_offset = max(2, round(font_px * 0.045))
        pad_x = shadow_offset + 4
        pad_y = shadow_offset + 4
        radius = 0

    box_w = text_w + pad_x * 2
    box_h = text_h + pad_y * 2

    # Limita a dimensioni pari per la massima pulizia nei filtri FFmpeg
    if box_w % 2 == 1:
        box_w += 1
    if box_h % 2 == 1:
        box_h += 1

    canvas = Image.new("RGBA", (box_w, box_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    if overlay.bg_style == "box":
        draw.rounded_rectangle(
            [0, 0, box_w - 1, box_h - 1],
            radius=min(radius, box_h // 2),
            fill=(*bg_rgb, 184),
        )

    draw_x = pad_x - left
    draw_y = pad_y - top

    if overlay.bg_style == "none":
        draw.multiline_text(
            (draw_x + shadow_offset, draw_y + shadow_offset),
            normalized_text,
            font=font,
            fill=(0, 0, 0, 150),
            align="center",
            spacing=line_spacing,
        )

    draw.multiline_text(
        (draw_x, draw_y),
        normalized_text,
        font=font,
        fill=(*text_rgb, 255),
        align="center",
        spacing=line_spacing,
        stroke_width=stroke_width,
        stroke_fill=(*bg_rgb, 255) if stroke_width > 0 else None,
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_path, format="PNG")

    pos_x = int(round(overlay.x * video_width - box_w / 2))
    pos_y = int(round(overlay.y * video_height - box_h / 2))

    return RenderedOverlay(
        overlay=overlay,
        png_path=output_path,
        width=box_w,
        height=box_h,
        pos_x=pos_x,
        pos_y=pos_y,
    )


# ---------------------------------------------------------------------------
# Rendering Logo con alone blur/feather a silhouette (condiviso Preview & Export)
# ---------------------------------------------------------------------------

PREVIEW_LOGO_CORE_HEIGHT = 220


def compute_logo_glow_params(
    core_h: int,
    glow_color: Literal["none", "white", "black"],
    glow_spread: float,
    glow_softness: float,
) -> tuple[int, float, int]:
    """Calcola (spread_px, blur_px, pad_px) in modo deterministico e proporzionale a core_h."""
    if glow_color == "none" or (glow_spread <= 0.001 and glow_softness <= 0.001):
        return 0, 0.0, 0
    spread_px = int(round(max(0.0, min(1.0, glow_spread)) * core_h * 0.28))
    blur_px = max(0.0, min(1.0, glow_softness)) * core_h * 0.30
    pad_px = spread_px + int(math.ceil(blur_px * 2.6)) + max(4, int(round(core_h * 0.02)))
    return spread_px, blur_px, pad_px


def _dilate_alpha_smooth(alpha: Image.Image, radius_px: int) -> Image.Image:
    """Espande la silhouette alpha di radius_px mantenendo bordi morbidi e organici."""
    if radius_px <= 0:
        return alpha

    # Lavora in modo rapido ed efficiente: passi MaxFilter(5) (2px per passo) + eventuale MaxFilter(3)
    # intervallati da una leggera sfumatura per arrotondare gli spigoli.
    mask = alpha
    remaining = radius_px
    step_count = 0
    while remaining >= 2:
        mask = mask.filter(ImageFilter.MaxFilter(size=5))
        remaining -= 2
        step_count += 1
        if step_count % 3 == 0 and remaining > 0:
            mask = mask.filter(ImageFilter.GaussianBlur(radius=1.0))
            mask = mask.point(lambda v: 255 if v >= 110 else v * 2)
    if remaining == 1:
        mask = mask.filter(ImageFilter.MaxFilter(size=3))

    # Arrotondamento finale leggero sugli spigoli della dilatazione
    round_r = max(0.8, min(3.5, radius_px * 0.22))
    mask = mask.filter(ImageFilter.GaussianBlur(radius=round_r))
    mask = mask.point(lambda v: min(255, int(v * 1.8)))
    return mask


def render_logo_image(
    logo_path: Path,
    core_height: int,
    glow_color: Literal["none", "white", "black"],
    glow_spread: float,
    glow_softness: float,
    force_even: bool = True,
) -> tuple[Image.Image, int, int]:
    """Renderizza il logo ridimensionato a core_height con eventuale alone silhouette bianco/nero.

    Restituisce (immagine_RGBA, core_w, core_h).
    """
    with Image.open(logo_path) as src:
        rgba = src.convert("RGBA")
        orig_w, orig_h = rgba.size

    core_h = max(16, int(round(core_height)))
    core_w = max(16, int(round(core_h * (orig_w / max(1, orig_h)))))
    resized = rgba.resize((core_w, core_h), Image.Resampling.LANCZOS)

    spread_px, blur_px, pad_px = compute_logo_glow_params(
        core_h, glow_color, glow_spread, glow_softness
    )

    canvas_w = core_w + pad_px * 2
    canvas_h = core_h + pad_px * 2
    if force_even:
        if canvas_w % 2 == 1:
            canvas_w += 1
        if canvas_h % 2 == 1:
            canvas_h += 1

    offset_x = (canvas_w - core_w) // 2
    offset_y = (canvas_h - core_h) // 2

    padded_logo = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    padded_logo.paste(resized, (offset_x, offset_y))

    if pad_px == 0:
        return padded_logo, core_w, core_h

    alpha = padded_logo.getchannel("A")
    glow_mask = _dilate_alpha_smooth(alpha, spread_px)
    if blur_px > 0.2:
        glow_mask = glow_mask.filter(ImageFilter.GaussianBlur(radius=blur_px))

    rgb = (255, 255, 255) if glow_color == "white" else (0, 0, 0)
    glow_layer = Image.new("RGBA", (canvas_w, canvas_h), (*rgb, 0))
    glow_layer.putalpha(glow_mask)

    composed = Image.alpha_composite(glow_layer, padded_logo)
    return composed, core_w, core_h


def render_logo_png(
    logo_path: Path,
    logo: LogoOverlay,
    video_width: int,
    video_height: int,
    output_path: Path,
) -> RenderedLogo:
    """Genera il PNG RGBA finale del logo alla risoluzione del video e calcola (pos_x, pos_y)."""
    target_core_h = max(16, int(round(logo.size * video_height)))
    img, core_w, core_h = render_logo_image(
        logo_path=logo_path,
        core_height=target_core_h,
        glow_color=logo.glow_color,
        glow_spread=logo.glow_spread,
        glow_softness=logo.glow_softness,
        force_even=True,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(output_path, format="PNG")

    canvas_w, canvas_h = img.size
    pos_x = int(round(logo.x * video_width - canvas_w / 2))
    pos_y = int(round(logo.y * video_height - canvas_h / 2))

    return RenderedLogo(
        png_path=output_path,
        core_width=core_w,
        core_height=core_h,
        width=canvas_w,
        height=canvas_h,
        pos_x=pos_x,
        pos_y=pos_y,
    )


@lru_cache(maxsize=64)
def render_logo_preview_png_bytes(
    logo_path_str: str,
    version_tag: str,
    glow_color: Literal["none", "white", "black"],
    spread_bucket: int,
    softness_bucket: int,
) -> bytes:
    """Genera e mette in cache LRU i byte PNG leggeri per l'anteprima su Windows 8.1."""
    del version_tag  # Usato come parte della chiave di cache
    img, _, _ = render_logo_image(
        logo_path=Path(logo_path_str),
        core_height=PREVIEW_LOGO_CORE_HEIGHT,
        glow_color=glow_color,
        glow_spread=spread_bucket / 100.0,
        glow_softness=softness_bucket / 100.0,
        force_even=False,
    )
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=4)
    return buf.getvalue()
