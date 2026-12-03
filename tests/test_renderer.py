"""Test unitari del renderer Pillow per i testi in sovraimpressione."""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from app import fonts
from app.models import TextOverlay
from app.renderer import render_overlay_png


def test_all_five_fonts_resolve():
    items = fonts.list_fonts()
    assert len(items) == 5
    resolved_files = set()
    for item in items:
        path = fonts.resolve_font_path(item["id"])
        assert path.exists()
        assert path.suffix.lower() in {".ttf", ".otf"}
        resolved_files.add(path.name)
    assert len(resolved_files) == 5, f"Font duplicati: {resolved_files}"


def test_render_multiline_italian_all_styles(tmp_path: Path):
    for style in ("box", "outline", "none"):
        ov = TextOverlay(
            id=f"ov_{style}",
            text="Ciao città!\nPerché è così semplice?",
            x=0.5,
            y=0.8,
            start_time=0.0,
            end_time=3.0,
            font_id="moderno",
            font_size=0.07,
            color="#FFFFFF",
            bg_style=style,
            bg_color="#1D4ED8",
            fade=True,
        )
        out = tmp_path / f"test_{style}.png"
        rendered = render_overlay_png(ov, 1280, 720, out)
        assert rendered is not None
        assert out.exists()
        assert rendered.width % 2 == 0
        assert rendered.height % 2 == 0
        assert rendered.width < 1280
        assert rendered.height < 720

        with Image.open(out) as img:
            assert img.mode == "RGBA"
            assert img.size == (rendered.width, rendered.height)
            # Verifica che ci siano effettivamente pixel visibili (alpha > 0)
            alpha_extrema = img.getchannel("A").getextrema()
            assert alpha_extrema[1] == 255


def test_render_blank_text_returns_none(tmp_path: Path):
    ov = TextOverlay(
        id="empty",
        text="   \n  ",
        start_time=0.0,
        end_time=2.0,
    )
    assert render_overlay_png(ov, 1280, 720, tmp_path / "empty.png") is None
