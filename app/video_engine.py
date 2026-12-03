"""Motore FFprobe e FFmpeg per analisi, generazione proxy 480p ed export Full-Res (CPU/VAAPI/NVENC)."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from pathlib import Path
from typing import Callable, Optional

from .config import get_settings
from .logo import resolve_logo_path
from .models import LogoOverlay, TextOverlay, VideoMeta
from .renderer import RenderedLogo, RenderedOverlay, render_logo_png, render_overlay_png

logger = logging.getLogger(__name__)

ProgressCallback = Callable[[int, str], None]


class VideoProcessingError(RuntimeError):
    """Errore durante l'analisi o l'elaborazione FFmpeg."""


def _parse_fps(raw: str | None) -> float:
    if not raw or raw in {"0/0", "N/A"}:
        return 30.0
    try:
        if "/" in raw:
            num, den = raw.split("/", 1)
            den_f = float(den)
            if den_f <= 0:
                return 30.0
            fps = float(num) / den_f
        else:
            fps = float(raw)
        return max(1.0, min(120.0, round(fps, 3)))
    except (ValueError, ZeroDivisionError):
        return 30.0


def _extract_rotation(video_stream: dict) -> int:
    tags = video_stream.get("tags") or {}
    if "rotate" in tags:
        try:
            return int(round(float(tags["rotate"])))
        except (ValueError, TypeError):
            pass

    for side_data in video_stream.get("side_data_list") or []:
        if "rotation" in side_data:
            try:
                return int(round(float(side_data["rotation"])))
            except (ValueError, TypeError):
                pass
    return 0


def probe_video(video_path: Path, original_filename: Optional[str] = None) -> VideoMeta:
    """Analizza il video con ffprobe e ricava dimensioni reali di visualizzazione, durata, FPS e audio."""
    cmd = [
        "ffprobe",
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(video_path),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise VideoProcessingError(
            "Il file caricato non sembra un video valido o supportato."
        )

    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise VideoProcessingError("Impossibile leggere i metadati del video.") from exc

    streams = payload.get("streams") or []
    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not video_stream:
        raise VideoProcessingError("Il file non contiene alcuna traccia video.")

    has_audio = any(s.get("codec_type") == "audio" for s in streams)

    width = int(video_stream.get("width") or 0)
    height = int(video_stream.get("height") or 0)
    if width <= 0 or height <= 0:
        raise VideoProcessingError("Dimensioni del video non valide.")

    rotation = _extract_rotation(video_stream)
    if abs(rotation) % 180 == 90:
        width, height = height, width

    fmt = payload.get("format") or {}
    raw_duration = fmt.get("duration") or video_stream.get("duration")
    try:
        duration = float(raw_duration)
    except (TypeError, ValueError):
        duration = 0.0

    if duration <= 0:
        raise VideoProcessingError("Impossibile determinare la durata del video.")

    fps = _parse_fps(
        video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate")
    )

    return VideoMeta(
        width=width,
        height=height,
        duration=round(duration, 3),
        fps=fps,
        has_audio=has_audio,
        original_filename=original_filename or video_path.name,
        file_size=video_path.stat().st_size if video_path.exists() else 0,
    )


def _run_ffmpeg_with_progress(
    cmd: list[str],
    duration: float,
    progress_cb: Optional[ProgressCallback],
    stage_label: str,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> tuple[int, str]:
    """Esegue FFmpeg leggendo il progresso in tempo reale da -progress pipe:1."""
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    last_pct = -1
    assert proc.stdout is not None
    assert proc.stderr is not None

    try:
        for raw_line in proc.stdout:
            if cancel_check and cancel_check():
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                return (-99, "Operazione annullata")

            line = raw_line.strip()
            if line.startswith("out_time_us="):
                val = line.split("=", 1)[1].strip()
                if val.isdigit() and duration > 0:
                    current_sec = int(val) / 1_000_000.0
                    pct = max(0, min(99, int((current_sec / duration) * 100)))
                    if pct != last_pct:
                        last_pct = pct
                        if progress_cb:
                            progress_cb(pct, stage_label)
            elif line == "progress=end":
                if progress_cb and last_pct < 99:
                    progress_cb(99, stage_label)
    finally:
        stderr_out = proc.stderr.read()
        proc.wait()

    return proc.returncode, stderr_out


def generate_proxy(
    input_path: Path,
    proxy_output: Path,
    thumb_output: Path,
    meta: VideoMeta,
    progress_cb: Optional[ProgressCallback] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> None:
    """Genera una miniatura JPEG e un video proxy H.264 480p ultraleggero per Windows 8.1."""
    settings = get_settings()
    max_h = settings.proxy_max_height
    max_w = max(854, int(round(max_h * 16 / 9)))

    # 1. Miniatura per la lista progetti
    thumb_time = min(0.5, max(0.0, meta.duration / 3.0))
    thumb_tmp = thumb_output.with_suffix(".tmp.jpg")
    thumb_cmd = [
        "ffmpeg",
        "-y",
        "-ss",
        f"{thumb_time:.3f}",
        "-i",
        str(input_path),
        "-frames:v",
        "1",
        "-vf",
        "scale='min(400,iw)':-2",
        "-q:v",
        "4",
        str(thumb_tmp),
    ]
    thumb_res = subprocess.run(thumb_cmd, capture_output=True, text=True, check=False)
    if thumb_res.returncode == 0 and thumb_tmp.exists():
        os.replace(thumb_tmp, thumb_output)
    elif thumb_tmp.exists():
        thumb_tmp.unlink(missing_ok=True)

    # 2. Proxy H.264 Main Profile Level 3.1 leggero e universalmente riproducibile su Win 8.1
    scale_expr = (
        f"scale="
        f"w='max(2,trunc(iw*min(1,min({max_w}/iw,{max_h}/ih))/2)*2)':"
        f"h='max(2,trunc(ih*min(1,min({max_w}/iw,{max_h}/ih))/2)*2)',setsar=1"
    )
    if meta.fps > 30.5:
        vf_chain = f"{scale_expr},fps=30"
    else:
        vf_chain = scale_expr

    proxy_tmp = proxy_output.with_suffix(".tmp.mp4")
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(input_path),
        "-vf",
        vf_chain,
        "-c:v",
        "libx264",
        "-profile:v",
        "main",
        "-level",
        "3.1",
        "-pix_fmt",
        "yuv420p",
        "-preset",
        "veryfast",
        "-crf",
        "28",
        "-movflags",
        "+faststart",
    ]
    if meta.has_audio:
        cmd.extend(["-c:a", "aac", "-b:a", "96k", "-ac", "2"])
    else:
        cmd.append("-an")

    cmd.extend(["-progress", "pipe:1", "-nostats", str(proxy_tmp)])

    rc, stderr_out = _run_ffmpeg_with_progress(
        cmd,
        duration=meta.duration,
        progress_cb=progress_cb,
        stage_label="Preparazione anteprima leggera...",
        cancel_check=cancel_check,
    )
    if rc != 0:
        proxy_tmp.unlink(missing_ok=True)
        logger.error("Errore generazione proxy FFmpeg (rc=%s): %s", rc, stderr_out)
        raise VideoProcessingError(
            "Impossibile preparare l'anteprima del video. Verifica che il file non sia danneggiato."
        )

    os.replace(proxy_tmp, proxy_output)
    if progress_cb:
        progress_cb(100, "Pronto")


def _build_export_command(
    input_path: Path,
    output_tmp: Path,
    meta: VideoMeta,
    rendered: list[RenderedOverlay],
    rendered_logo: Optional[RenderedLogo],
    filter_script_path: Path,
    hwaccel: str,
) -> list[str]:
    settings = get_settings()
    out_fps = max(1.0, min(60.0, meta.fps))

    cmd: list[str] = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]

    if hwaccel == "vaapi":
        cmd.extend(["-vaapi_device", settings.ffmpeg_vaapi_device])

    cmd.extend(["-i", str(input_path)])

    filter_parts: list[str] = [
        "[0:v]scale=max(2\\,trunc(iw/2)*2):max(2\\,trunc(ih/2)*2),setsar=1[v0]"
    ]
    prev_label = "v0"
    next_input_idx = 1

    # Logo fisso per tutta la durata del video, posizionato SOTTO ai testi
    if rendered_logo is not None:
        cmd.extend(["-i", str(rendered_logo.png_path)])
        logo_in = next_input_idx
        next_input_idx += 1
        filter_parts.append(f"[{logo_in}:v]format=rgba[logo_rgba]")
        filter_parts.append(
            f"[{prev_label}][logo_rgba]overlay="
            f"x={rendered_logo.pos_x}:y={rendered_logo.pos_y}:"
            f"shortest=0:eof_action=repeat[v_logo]"
        )
        prev_label = "v_logo"

    for idx, item in enumerate(rendered):
        ov = item.overlay
        start = max(0.0, min(ov.start_time, max(0.0, meta.duration - 0.05)))
        end = max(start + 0.05, min(ov.end_time, meta.duration))
        dur = end - start
        input_idx = next_input_idx
        next_input_idx += 1
        ov_label = f"ov{idx}"
        next_label = f"v{idx + 1}"

        if ov.fade and dur >= 0.16:
            fade_dur = min(0.35, dur / 2.2)
            fade_out_start = max(0.0, dur - fade_dur)
            cmd.extend(
                [
                    "-loop",
                    "1",
                    "-framerate",
                    f"{out_fps:.3f}",
                    "-t",
                    f"{dur:.3f}",
                    "-i",
                    str(item.png_path),
                ]
            )
            filter_parts.append(
                f"[{input_idx}:v]format=rgba,"
                f"fade=t=in:st=0:d={fade_dur:.3f}:alpha=1,"
                f"fade=t=out:st={fade_out_start:.3f}:d={fade_dur:.3f}:alpha=1,"
                f"setpts=PTS-STARTPTS+{start:.3f}/TB[{ov_label}]"
            )
            filter_parts.append(
                f"[{prev_label}][{ov_label}]overlay="
                f"x={item.pos_x}:y={item.pos_y}:"
                f"enable='between(t,{start:.3f},{end:.3f})':"
                f"shortest=0:eof_action=pass[{next_label}]"
            )
        else:
            cmd.extend(["-i", str(item.png_path)])
            filter_parts.append(f"[{input_idx}:v]format=rgba[{ov_label}]")
            filter_parts.append(
                f"[{prev_label}][{ov_label}]overlay="
                f"x={item.pos_x}:y={item.pos_y}:"
                f"enable='between(t,{start:.3f},{end:.3f})':"
                f"shortest=0:eof_action=repeat[{next_label}]"
            )

        prev_label = next_label

    if hwaccel == "vaapi":
        filter_parts.append(f"[{prev_label}]format=nv12,hwupload[vout]")
        final_video_pad = "[vout]"
    else:
        final_video_pad = f"[{prev_label}]"

    filter_script_path.write_text(";\n".join(filter_parts), encoding="utf-8")

    cmd.extend(["-filter_complex_script", str(filter_script_path)])
    cmd.extend(["-map", final_video_pad])

    if meta.has_audio:
        cmd.extend(["-map", "0:a:0?", "-c:a", "aac", "-b:a", "192k"])
    else:
        cmd.append("-an")

    if hwaccel == "vaapi":
        cmd.extend(["-c:v", "h264_vaapi", "-qp", str(settings.ffmpeg_crf)])
    elif hwaccel == "nvenc":
        cmd.extend(
            [
                "-c:v",
                "h264_nvenc",
                "-preset",
                "p4",
                "-cq",
                str(settings.ffmpeg_crf),
                "-pix_fmt",
                "yuv420p",
            ]
        )
    else:
        cmd.extend(
            [
                "-c:v",
                "libx264",
                "-preset",
                settings.ffmpeg_preset,
                "-crf",
                str(settings.ffmpeg_crf),
                "-pix_fmt",
                "yuv420p",
            ]
        )

    cmd.extend(["-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(output_tmp)])
    return cmd


def export_video(
    input_path: Path,
    output_path: Path,
    work_dir: Path,
    meta: VideoMeta,
    overlays: list[TextOverlay],
    logo: Optional[LogoOverlay] = None,
    progress_cb: Optional[ProgressCallback] = None,
    cancel_check: Optional[Callable[[], bool]] = None,
) -> str:
    """Esporta il video alla risoluzione originale con eventuale logo e tutti i testi sovrapposti.

    Restituisce l'encoder effettivamente usato ('libx264', 'h264_vaapi' o 'h264_nvenc').
    """
    settings = get_settings()
    if work_dir.exists():
        shutil.rmtree(work_dir, ignore_errors=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    # Dimensioni pari coerenti con il filtro scale iniziale
    target_w = max(2, (meta.width // 2) * 2)
    target_h = max(2, (meta.height // 2) * 2)

    rendered_logo: Optional[RenderedLogo] = None
    rendered: list[RenderedOverlay] = []
    if progress_cb:
        progress_cb(2, "Preparazione logo e testi...")

    if logo is not None and logo.enabled:
        logo_file = resolve_logo_path()
        if logo_file is not None:
            rendered_logo = render_logo_png(
                logo_path=logo_file,
                logo=logo,
                video_width=target_w,
                video_height=target_h,
                output_path=work_dir / "logo_overlay.png",
            )
        else:
            logger.warning("Logo abilitato sul progetto ma logo.png non trovato: esportazione senza logo.")

    for idx, ov in enumerate(overlays):
        png_path = work_dir / f"overlay_{idx:03d}.png"
        item = render_overlay_png(ov, target_w, target_h, png_path)
        if item is not None:
            rendered.append(item)

    filter_script_path = work_dir / "filter.txt"
    output_tmp = output_path.with_suffix(".tmp.mp4")

    modes_to_try = [settings.ffmpeg_hwaccel]
    if settings.ffmpeg_hwaccel != "none" and settings.ffmpeg_hwaccel_fallback:
        modes_to_try.append("none")

    last_error = ""
    used_mode = "none"

    try:
        for mode in modes_to_try:
            used_mode = mode
            if mode == "vaapi" and not Path(settings.ffmpeg_vaapi_device).exists():
                last_error = f"Dispositivo VAAPI {settings.ffmpeg_vaapi_device} non trovato."
                logger.warning("%s Ripiego sulla CPU...", last_error)
                continue

            cmd = _build_export_command(
                input_path=input_path,
                output_tmp=output_tmp,
                meta=meta,
                rendered=rendered,
                rendered_logo=rendered_logo,
                filter_script_path=filter_script_path,
                hwaccel=mode,
            )
            label = (
                "Creazione del video finale (GPU)..."
                if mode != "none"
                else "Creazione del video finale sul server..."
            )
            rc, stderr_out = _run_ffmpeg_with_progress(
                cmd,
                duration=meta.duration,
                progress_cb=progress_cb,
                stage_label=label,
                cancel_check=cancel_check,
            )
            if rc == 0 and output_tmp.exists():
                os.replace(output_tmp, output_path)
                if progress_cb:
                    progress_cb(100, "Video finale pronto!")
                return {
                    "none": "libx264",
                    "vaapi": "h264_vaapi",
                    "nvenc": "h264_nvenc",
                }[used_mode]

            output_tmp.unlink(missing_ok=True)
            last_error = stderr_out.strip()
            if rc == -99:
                raise VideoProcessingError("Esportazione annullata.")
            logger.warning(
                "Export FFmpeg fallito in modalità %s (rc=%s): %s", mode, rc, last_error
            )

        raise VideoProcessingError(
            f"Errore durante la creazione del video finale. {last_error[:300]}"
        )
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
