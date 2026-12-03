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


def test_render_custom_point_size_range(tmp_path: Path):
    small = TextOverlay(id="s", text="Piccolo 12pt", font_size=0.012, start_time=0.0, end_time=1.0)
    large = TextOverlay(id="l", text="Grande 200pt", font_size=0.200, start_time=0.0, end_time=1.0)
    r_small = render_overlay_png(small, 1280, 720, tmp_path / "small.png")
    r_large = render_overlay_png(large, 1280, 720, tmp_path / "large.png")
    assert r_small is not None and r_large is not None
    assert r_large.height > r_small.height * 4


def test_render_logo_silhouette_glow(tmp_path: Path):
    from PIL import ImageDraw
    from app.models import LogoOverlay
    from app.renderer import render_logo_png

    # Crea un logo PNG trasparente 200x100 con un cerchio rosso al centro
    logo_src = tmp_path / "logo.png"
    base = Image.new("RGBA", (200, 100), (0, 0, 0, 0))
    draw = ImageDraw.Draw(base)
    draw.ellipse([60, 15, 140, 85], fill=(220, 20, 20, 255))
    base.save(logo_src, format="PNG")

    no_glow = render_logo_png(
        logo_src,
        LogoOverlay(enabled=True, x=0.5, y=0.5, size=0.20, glow_color="none"),
        1280,
        720,
        tmp_path / "logo_none.png",
    )
    white_glow = render_logo_png(
        logo_src,
        LogoOverlay(
            enabled=True, x=0.5, y=0.5, size=0.20, glow_color="white", glow_spread=0.5, glow_softness=0.5
        ),
        1280,
        720,
        tmp_path / "logo_white.png",
    )
    black_glow = render_logo_png(
        logo_src,
        LogoOverlay(
            enabled=True, x=0.5, y=0.5, size=0.20, glow_color="black", glow_spread=0.5, glow_softness=0.5
        ),
        1280,
        720,
        tmp_path / "logo_black.png",
    )

    assert white_glow.width > no_glow.width
    assert white_glow.height > no_glow.height
    assert white_glow.core_height == no_glow.core_height

    # Verifica che attorno alla silhouette ci siano pixel bianchi semi/pieni per glow_color="white"
    with Image.open(white_glow.png_path) as img:
        pixels = list(img.getdata())
        bright_halo = [p for p in pixels if p[0] > 230 and p[1] > 230 and p[2] > 230 and p[3] > 80]
        assert len(bright_halo) > 100

    # Verifica che attorno alla silhouette ci siano pixel neri per glow_color="black"
    with Image.open(black_glow.png_path) as img:
        pixels = list(img.getdata())
        dark_halo = [p for p in pixels if p[0] < 20 and p[1] < 20 and p[2] < 20 and p[3] > 80]
        assert len(dark_halo) > 100

