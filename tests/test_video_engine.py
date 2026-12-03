"""Test di integrazione reali con FFprobe e FFmpeg (proxy, rotazione, export con fade e fallback)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from PIL import Image

from app.config import reload_settings
from app.models import TextOverlay
from app.video_engine import export_video, generate_proxy, probe_video


def _make_sample_video(path: Path, width: int = 1280, height: int = 720, duration: float = 3.0) -> None:
    cmd = [
        "ffmpeg",
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"color=c=0x112233:s={width}x{height}:d={duration}:r=25",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=440:duration={duration}",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr


def test_probe_proxy_and_export_with_overlays(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("FFMPEG_HWACCEL", "none")
    monkeypatch.setenv("FFMPEG_PRESET", "ultrafast")
    reload_settings()

    src = tmp_path / "clip.mp4"
    _make_sample_video(src, width=1280, height=720, duration=3.0)

    meta = probe_video(src, "clip.mp4")
    assert meta.width == 1280
    assert meta.height == 720
    assert meta.has_audio is True
    assert 2.7 <= meta.duration <= 3.3

    proxy = tmp_path / "proxy.mp4"
    thumb = tmp_path / "thumb.jpg"
    progress_events: list[int] = []
    generate_proxy(src, proxy, thumb, meta, progress_cb=lambda p, _: progress_events.append(p))

    assert proxy.exists()
    assert thumb.exists()
    proxy_meta = probe_video(proxy)
    assert proxy_meta.height == 480
    assert proxy_meta.width <= 854
    assert 100 in progress_events

    overlays = [
        TextOverlay(
            id="ov1",
            text="TITOLO CENTRALE",
            x=0.5,
            y=0.5,
            start_time=0.5,
            end_time=2.5,
            font_id="moderno",
            font_size=0.12,
            color="#FFFFFF",
            bg_style="box",
            bg_color="#FF0000",
            fade=True,
        ),
        TextOverlay(
            id="ov2",
            text="Sottotitolo fisso",
            x=0.5,
            y=0.85,
            start_time=0.0,
            end_time=3.0,
            font_id="classico",
            font_size=0.06,
            color="#FFE600",
            bg_style="outline",
            bg_color="#000000",
            fade=False,
        ),
    ]

    out = tmp_path / "export.mp4"
    encoder = export_video(
        input_path=src,
        output_path=out,
        work_dir=tmp_path / "work",
        meta=meta,
        overlays=overlays,
    )
    assert encoder == "libx264"
    assert out.exists()

    out_meta = probe_video(out)
    assert out_meta.width == 1280
    assert out_meta.height == 720
    assert out_meta.has_audio is True
    assert 2.7 <= out_meta.duration <= 3.3

    # Estrai il frame al secondo 1.5 (dove ov1 rosso/bianco è al centro) e verifica i pixel
    frame_path = tmp_path / "frame_mid.png"
    res = subprocess.run(
        ["ffmpeg", "-y", "-ss", "1.5", "-i", str(out), "-frames:v", "1", str(frame_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    with Image.open(frame_path) as img:
        center_px = img.getpixel((640, 360))
        # Lo sfondo originale è blu scuro (17, 34, 51); al centro deve esserci il box rosso o testo bianco
        assert center_px[0] > 100, f"Pixel centrale inatteso: {center_px}"


def test_hwaccel_vaapi_fallback_to_cpu(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("FFMPEG_HWACCEL", "vaapi")
    monkeypatch.setenv("FFMPEG_VAAPI_DEVICE", "/dev/dri/nonexistent_device")
    monkeypatch.setenv("FFMPEG_HWACCEL_FALLBACK", "true")
    monkeypatch.setenv("FFMPEG_PRESET", "ultrafast")
    reload_settings()

    src = tmp_path / "short.mp4"
    _make_sample_video(src, width=640, height=360, duration=1.5)
    meta = probe_video(src)

    out = tmp_path / "export_fallback.mp4"
    encoder = export_video(
        input_path=src,
        output_path=out,
        work_dir=tmp_path / "work",
        meta=meta,
        overlays=[],
    )
    assert encoder == "libx264"
    assert out.exists()


def test_rotated_portrait_video(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("FFMPEG_HWACCEL", "none")
    monkeypatch.setenv("FFMPEG_PRESET", "ultrafast")
    reload_settings()

    # Simula un video girato da smartphone: flusso 1280x720 con Display Matrix rotation 90° -> display 720x1280
    base = tmp_path / "base_landscape.mp4"
    _make_sample_video(base, width=1280, height=720, duration=1.5)
    src = tmp_path / "portrait_rotated.mp4"
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(base),
        "-c",
        "copy",
        "-metadata:s:v:0",
        "rotate=90",
        str(src),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stderr

    meta = probe_video(src)
    assert meta.width == 720
    assert meta.height == 1280

    proxy = tmp_path / "proxy_portrait.mp4"
    thumb = tmp_path / "thumb_portrait.jpg"
    generate_proxy(src, proxy, thumb, meta)
    proxy_meta = probe_video(proxy)
    assert proxy_meta.height == 480
    assert proxy_meta.width == 270

