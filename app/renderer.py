"""Rendering lato server dei testi multiriga in immagini PNG RGBA ritagliate con Pillow."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .fonts import resolve_font_path
from .models import TextOverlay


@dataclass(frozen=True)
class RenderedOverlay:
    overlay: TextOverlay
    png_path: Path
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
