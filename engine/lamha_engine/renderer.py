"""Phase 3: Local FFmpeg render pipeline — 9:16 center crop, ASS burn, loudness normalize.

Quality notes
-------------
* Crop is centred (``x=(iw-ow)/2``). The previous version cropped from the
  top-left corner, which threw the subject out of frame on landscape sources.
* Two-pass EBU R128 loudnorm (-14 LUFS / -1.5 dBTP) keeps every clip at the
  loudness short-form platforms expect instead of a single approximate pass.
* H.264 High profile, CRF 19, 48 kHz stereo AAC 192 kb/s + faststart.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .binaries import BinarySet, resolve_binaries, resolve_fonts_dir, run_command_array
from .captions import build_ass_subtitles
from .models import ClipCandidate, PipelineError, TranscriptResult, WordTimestamp

OUTPUT_WIDTH = 1080
OUTPUT_HEIGHT = 1920
VIDEO_CODEC = "libx264"
AUDIO_CODEC = "aac"
CRF = "19"
PRESET = "medium"
AUDIO_BITRATE = "192k"
AUDIO_RATE = "48000"
MAX_OUTPUT_FPS = 30.0
# Small canvas used for the blurred backdrop: blurring at 1/4 resolution and
# upscaling is visually identical and several times faster than blurring 1080p.
BACKDROP_WIDTH = 270
BACKDROP_HEIGHT = 480
LOUDNESS_I = "-14"    # EBU R128 integrated loudness (platform standard)
LOUDNESS_TP = "-1.5"  # true-peak ceiling
LOUDNESS_LRA = "11"   # loudness range

ProgressCallback = Callable[[str, int, str], None]


@dataclass(frozen=True)
class RenderResult:
    clip_id: str
    output_path: Path
    ass_path: Path
    duration_sec: float
    file_size_bytes: int

    def to_dict(self) -> dict:
        return {
            "clip_id": self.clip_id,
            "output_path": str(self.output_path),
            "ass_path": str(self.ass_path),
            "duration_sec": self.duration_sec,
            "file_size_bytes": self.file_size_bytes,
        }


def _probe_duration(path: Path, ffprobe: str) -> float:
    result = run_command_array(
        [ffprobe, "-v", "error", "-print_format", "json",
         "-show_format", str(path)],
        timeout_sec=30,
        error_code="FFPROBE_FAILED",
    )
    fmt = json.loads(result.stdout).get("format", {})
    return float(fmt.get("duration", 0))


def _parse_frame_rate(value: str | None) -> float | None:
    if not value or value in ("0/0", "N/A"):
        return None
    try:
        if "/" in value:
            num, den = value.split("/", 1)
            den_f = float(den)
            return float(num) / den_f if den_f else None
        return float(value)
    except (TypeError, ValueError):
        return None


def _probe_streams(path: Path, ffprobe: str) -> tuple[int | None, int | None, float | None]:
    """Return (width, height, fps) for the first video stream."""
    result = run_command_array(
        [ffprobe, "-v", "error", "-print_format", "json",
         "-select_streams", "v:0", "-show_streams", str(path)],
        timeout_sec=30,
        error_code="FFPROBE_FAILED",
    )
    try:
        streams = json.loads(result.stdout).get("streams") or []
    except json.JSONDecodeError:
        return None, None, None
    if not streams:
        return None, None, None
    stream = streams[0]
    width = int(stream["width"]) if stream.get("width") else None
    height = int(stream["height"]) if stream.get("height") else None
    fps = _parse_frame_rate(stream.get("avg_frame_rate")) or _parse_frame_rate(
        stream.get("r_frame_rate")
    )
    return width, height, fps


def _build_vertical_chain(
    subtitle_filter: str,
    *,
    out_width: int = OUTPUT_WIDTH,
    out_height: int = OUTPUT_HEIGHT,
    target_fps: int | None = None,
) -> str:
    """Build the 9:16 filter graph: blurred backdrop + fitted, uncropped video.

    The previous version centre-cropped the source, which throws the speaker out
    of frame on almost every podcast (16:9 or wider). Here the full frame is
    scaled to fit inside 1080×1920 and centred over a blurred copy that fills
    the rest, so nothing is ever cut, whatever the source aspect ratio.
    """
    fps_clause = f",fps={int(target_fps)}:round=near" if target_fps else ""
    return (
        "[0:v]split=2[bg][fg];"
        f"[bg]scale={BACKDROP_WIDTH}:{BACKDROP_HEIGHT}:"
        "force_original_aspect_ratio=increase,"
        f"crop={BACKDROP_WIDTH}:{BACKDROP_HEIGHT},"
        "gblur=sigma=14:steps=2,"
        # Slightly darkened and desaturated so the white captions always keep
        # their contrast, whatever the source colours are.
        "eq=brightness=-0.10:saturation=0.85,"
        f"scale={out_width}:{out_height}:flags=bicubic,setsar=1[bgb];"
        f"[fg]scale={out_width}:{out_height}:"
        "force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,"
        "setsar=1[fgs];"
        "[bgb][fgs]overlay=(W-w)/2:(H-h)/2,"
        f"{subtitle_filter}{fps_clause}[vout]"
    )


def _escape_filter_path(path: Path) -> str:
    """Escape a Windows/POSIX path for use as a filter option value."""
    text = str(path).replace("\\", "/")
    text = text.replace(":", "\\:")
    text = text.replace("'", "\\'")
    return text


def _build_subtitle_filter(ass_path: Path, fonts_dir: Path | None) -> str:
    escaped = _escape_filter_path(ass_path)
    if fonts_dir is not None and fonts_dir.is_dir():
        fonts = _escape_filter_path(fonts_dir)
        return f"ass=filename='{escaped}':fontsdir='{fonts}'"
    return f"ass=filename='{escaped}'"


_LOUDNORM_JSON_RE = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.DOTALL)


def _measure_loudness(
    ffmpeg: str,
    source_path: Path,
    start: float,
    duration: float,
) -> dict | None:
    """Run an analysis-only loudnorm pass and return its measurements."""
    args = [
        ffmpeg,
        "-hide_banner",
        "-nostats",
        "-ss", str(round(start, 3)),
        "-t", str(round(duration, 3)),
        "-i", str(source_path),
        "-vn",
        "-af", f"loudnorm=I={LOUDNESS_I}:TP={LOUDNESS_TP}:LRA={LOUDNESS_LRA}:print_format=json",
        "-f", "null",
        "-",
    ]
    try:
        result = run_command_array(
            args, timeout_sec=max(90, int(duration * 4)), error_code="RENDER_FAILED"
        )
    except PipelineError:
        return None

    matches = _LOUDNORM_JSON_RE.findall(result.stderr or "")
    if not matches:
        return None
    try:
        data = json.loads(matches[-1])
    except json.JSONDecodeError:
        return None
    if not data.get("input_i") or data["input_i"] in ("-inf", "inf"):
        return None
    return data


def _loudnorm_filter(measurement: dict | None) -> str:
    if not measurement:
        return f"loudnorm=I={LOUDNESS_I}:TP={LOUDNESS_TP}:LRA={LOUDNESS_LRA}:print_format=summary"
    try:
        return (
            f"loudnorm=I={LOUDNESS_I}:TP={LOUDNESS_TP}:LRA={LOUDNESS_LRA}"
            f":measured_I={measurement['input_i']}"
            f":measured_TP={measurement['input_tp']}"
            f":measured_LRA={measurement['input_lra']}"
            f":measured_thresh={measurement['input_thresh']}"
            f":offset={measurement.get('target_offset', '0.0')}"
            f":linear=true:print_format=summary"
        )
    except KeyError:
        return f"loudnorm=I={LOUDNESS_I}:TP={LOUDNESS_TP}:LRA={LOUDNESS_LRA}:print_format=summary"


def render_clip(
    *,
    clip_id: str,
    source_path: Path,
    clip: ClipCandidate,
    transcript: TranscriptResult,
    output_dir: Path,
    binaries: BinarySet | None = None,
    font_path: Path | None = None,
    src_width: int | None = None,
    src_height: int | None = None,
    src_fps: float | None = None,
    on_progress: ProgressCallback | None = None,
) -> RenderResult:
    """Render one 9:16 vertical clip with burned-in animated Arabic captions."""
    emit = on_progress or (lambda _s, _p, _d: None)
    resolved = binaries or resolve_binaries()
    output_dir.mkdir(parents=True, exist_ok=True)

    duration = round(clip.end - clip.start, 3)
    if duration <= 0.2:
        raise PipelineError(
            code="INVALID_CLIP_BOUNDS",
            message_en=f"Clip {clip_id} has a non-positive duration.",
            message_ar="مدة المقطع غير صالحة.",
            message_fr=f"La durée du clip {clip_id} est invalide.",
        )

    safe_id = re.sub(r"[^0-9A-Za-z_-]", "_", clip_id) or "clip"
    ass_path = output_dir / f"{safe_id}.ass"
    mp4_path = output_dir / f"{safe_id}.mp4"

    if src_width is None or src_height is None or src_fps is None:
        probed_w, probed_h, probed_fps = _probe_streams(source_path, resolved.ffprobe)
        src_width = src_width or probed_w
        src_height = src_height or probed_h
        src_fps = src_fps or probed_fps

    fonts_dir = resolve_fonts_dir() if font_path is None else font_path.parent
    if font_path is not None and font_path.is_file():
        font_name = font_path.stem
    else:
        font_name = None

    # 1. Build ASS captions for this clip's word window
    emit("captions", 5, f"Building captions for clip {clip_id}")
    ass_file = build_ass_subtitles(
        transcript.words,
        clip_start=clip.start,
        clip_end=clip.end,
        output_path=ass_path,
        headline=clip.hook,
        play_w=OUTPUT_WIDTH,
        play_h=OUTPUT_HEIGHT,
    )
    if font_name:
        _rewrite_style_font(ass_file.path, font_name)

    subtitle_filter = _build_subtitle_filter(ass_file.path, fonts_dir)
    target_fps = int(MAX_OUTPUT_FPS) if src_fps and src_fps > MAX_OUTPUT_FPS else None
    filter_graph = _build_vertical_chain(subtitle_filter, target_fps=target_fps)

    # 2. Measure loudness for an accurate second pass (audio only → fast)
    emit("render", 20, f"Measuring loudness for clip {clip_id}")
    measurement = _measure_loudness(
        resolved.ffmpeg, source_path, clip.start, duration
    )
    audio_filter = _loudnorm_filter(measurement)

    emit("render", 35, f"Encoding clip {clip_id} ({duration:.1f}s)")
    ffmpeg_args = [
        resolved.ffmpeg,
        "-y",
        "-hide_banner",
        "-loglevel", "error",
        "-ss", str(round(clip.start, 3)),
        "-t", str(duration),
        "-i", str(source_path),
        "-filter_complex", filter_graph,
        "-map", "[vout]",
        "-map", "0:a:0",
        "-sn",
        "-dn",
        "-af", audio_filter,
        "-c:v", VIDEO_CODEC,
        "-crf", CRF,
        "-preset", PRESET,
        "-profile:v", "high",
        "-level", "4.1",
        "-pix_fmt", "yuv420p",
        "-c:a", AUDIO_CODEC,
        "-b:a", AUDIO_BITRATE,
        "-ar", AUDIO_RATE,
        "-ac", "2",
        "-movflags", "+faststart",
        str(mp4_path),
    ]

    try:
        run_command_array(
            ffmpeg_args,
            timeout_sec=max(120, int(duration * 12)),
            error_code="RENDER_FAILED",
        )
    except PipelineError:
        mp4_path.unlink(missing_ok=True)
        raise

    if not mp4_path.is_file() or mp4_path.stat().st_size < 1024:
        mp4_path.unlink(missing_ok=True)
        raise PipelineError(
            code="RENDER_FAILED",
            message_en=f"Rendered output for clip {clip_id} is missing or empty.",
            message_ar="فشل تصيير المقطع المحلي.",
            message_fr=f"Le rendu local du clip {clip_id} est absent ou vide.",
        )

    actual_duration = _probe_duration(mp4_path, resolved.ffprobe)
    emit("render", 100, f"Clip {clip_id} rendered → {mp4_path.name}")

    return RenderResult(
        clip_id=clip_id,
        output_path=mp4_path,
        ass_path=ass_file.path,
        duration_sec=actual_duration,
        file_size_bytes=mp4_path.stat().st_size,
    )


def _rewrite_style_font(ass_path: Path, font_name: str) -> None:
    """Point the ASS styles at an explicitly supplied font family."""
    from .captions import FONT_NAME

    if font_name == FONT_NAME:
        return
    text = ass_path.read_text(encoding="utf-8-sig")
    updated = text.replace(f"Style: Default,{FONT_NAME},", f"Style: Default,{font_name},")
    updated = updated.replace(f"Style: Headline,{FONT_NAME},", f"Style: Headline,{font_name},")
    if updated != text:
        ass_path.write_text(updated, encoding="utf-8-sig")


def render_all_clips(
    *,
    source_path: Path,
    clips: list[ClipCandidate],
    transcript: TranscriptResult,
    output_dir: Path,
    binaries: BinarySet | None = None,
    font_path: Path | None = None,
    src_width: int | None = None,
    src_height: int | None = None,
    src_fps: float | None = None,
    on_progress: ProgressCallback | None = None,
) -> list[RenderResult]:
    """Render every clip, returning successful results in clip order."""
    emit = on_progress or (lambda _s, _p, _d: None)
    resolved = binaries or resolve_binaries()
    results: list[RenderResult] = []
    failures: list[PipelineError] = []
    total = max(1, len(clips))

    if src_width is None or src_height is None or src_fps is None:
        probed_w, probed_h, probed_fps = _probe_streams(source_path, resolved.ffprobe)
        src_width = src_width or probed_w
        src_height = src_height or probed_h
        src_fps = src_fps or probed_fps

    for idx, clip in enumerate(clips):
        clip_id = f"clip_{idx + 1:02d}"
        base_pct = int((idx / total) * 100)

        def clip_progress(stage: str, percent: int, detail: str, _base: int = base_pct) -> None:
            mapped = _base + int((percent / 100) * (100 / total))
            emit(stage, min(99, mapped), detail)

        try:
            result = render_clip(
                clip_id=clip_id,
                source_path=source_path,
                clip=clip,
                transcript=transcript,
                output_dir=output_dir,
                binaries=resolved,
                font_path=font_path,
                src_width=src_width,
                src_height=src_height,
                src_fps=src_fps,
                on_progress=clip_progress,
            )
            results.append(result)
        except PipelineError as exc:
            failures.append(exc)

    if not results:
        if failures:
            raise failures[0]
        raise PipelineError(
            code="RENDER_FAILED",
            message_en="No clips were rendered.",
            message_ar="لم يتم تصيير أي مقطع.",
            message_fr="Aucun clip n'a été rendu.",
        )

    emit("render", 100, f"Rendered {len(results)}/{len(clips)} clips")
    return results


def rerender_clip_with_new_caption(
    *,
    clip_id: str,
    source_path: Path,
    clip: ClipCandidate,
    new_caption_text: str,
    output_dir: Path,
    binaries: BinarySet | None = None,
    src_width: int | None = None,
    src_height: int | None = None,
    src_fps: float | None = None,
) -> RenderResult:
    """Re-render a single clip after the user corrects the caption text.

    The corrected plain text is laid out on the clip duration with timing
    proportional to word length, which keeps long words on screen long enough
    to be read instead of an even (and visibly wrong) split.
    """
    resolved = binaries or resolve_binaries()
    duration = clip.end - clip.start
    tokens = [t for t in new_caption_text.strip().split() if t]
    if not tokens:
        tokens = ["."]

    weights = [max(1.0, len(token) ** 0.8) for token in tokens]
    total_weight = sum(weights)
    synthetic_words: list[WordTimestamp] = []
    cursor = clip.start
    for idx, token in enumerate(tokens):
        share = weights[idx] / total_weight
        start = round(cursor, 3)
        end = round(min(clip.end, cursor + duration * share), 3)
        if idx == len(tokens) - 1:
            end = round(clip.end, 3)
        if end <= start:
            end = round(min(clip.end, start + 0.12), 3)
        synthetic_words.append(WordTimestamp(word=token, start=start, end=max(start, end)))
        cursor = end

    synthetic_transcript = TranscriptResult(
        dialect="darija",
        duration_sec=round(clip.end, 3),
        text=new_caption_text,
        words=synthetic_words,
    )

    return render_clip(
        clip_id=clip_id,
        source_path=source_path,
        clip=clip,
        transcript=synthetic_transcript,
        output_dir=output_dir,
        binaries=resolved,
        src_width=src_width,
        src_height=src_height,
        src_fps=src_fps,
    )
