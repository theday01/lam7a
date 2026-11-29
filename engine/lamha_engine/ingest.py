"""Phase 1 ingest: ffprobe validation, YouTube metadata check/download, and audio extraction."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from .binaries import BinarySet, resolve_binaries, run_command_array
from .limits import (
    enforce_limits,
    ensure_safe_workdir,
    validate_local_file_path,
    validate_youtube_url,
)
from .models import PLAN_LIMITS, IngestResult, MediaInfo, PipelineError, PlanTier, SourceKind

ProgressCallback = Callable[[str, int, str], None]


def _noop_progress(stage: str, percent: int, detail: str) -> None:
    return None


def probe_media(
    file_path: Path,
    binaries: BinarySet,
    *,
    source_kind: SourceKind = "file",
) -> MediaInfo:
    """Inspect a local media file with ffprobe and return structured metadata."""
    completed = run_command_array(
        [
            binaries.ffprobe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(file_path),
        ],
        timeout_sec=30,
        error_code="FFPROBE_FAILED",
    )

    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise PipelineError(
            code="FFPROBE_FAILED",
            message_en="ffprobe returned invalid JSON output.",
            message_ar="تعذر قراءة بيانات ملف الفيديو عبر ffprobe.",
            message_fr="ffprobe a renvoyé une sortie JSON invalide.",
        ) from exc

    streams = payload.get("streams") or []
    fmt = payload.get("format") or {}

    video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    raw_duration = fmt.get("duration") or (video_stream or {}).get("duration") or (audio_stream or {}).get("duration")
    try:
        duration_sec = float(raw_duration)
    except (TypeError, ValueError) as exc:
        raise PipelineError(
            code="INVALID_MEDIA",
            message_en="Could not determine media duration.",
            message_ar="تعذر تحديد مدة ملف الفيديو أو الصوت.",
            message_fr="Impossible de déterminer la durée du média.",
        ) from exc

    if duration_sec <= 0:
        raise PipelineError(
            code="INVALID_MEDIA",
            message_en="Media duration must be greater than zero.",
            message_ar="مدة الملف غير صالحة.",
            message_fr="La durée du média doit être supérieure à zéro.",
        )

    if audio_stream is None:
        raise PipelineError(
            code="MISSING_AUDIO_STREAM",
            message_en="The selected file has no audio track to transcribe.",
            message_ar="الملف المختار لا يحتوي على مسار صوتي.",
            message_fr="Le fichier sélectionné ne contient aucune piste audio.",
        )

    size_bytes = file_path.stat().st_size
    return MediaInfo(
        path=str(file_path),
        source_kind=source_kind,
        size_bytes=size_bytes,
        duration_sec=duration_sec,
        video_codec=video_stream.get("codec_name") if video_stream else None,
        audio_codec=audio_stream.get("codec_name"),
        width=int(video_stream["width"]) if video_stream and video_stream.get("width") else None,
        height=int(video_stream["height"]) if video_stream and video_stream.get("height") else None,
        has_audio=True,
    )


def _yt_dlp_base_args(binaries: BinarySet) -> list[str]:
    """Return base yt-dlp args with bundled ffmpeg location and retries."""
    return [
        *binaries.yt_dlp_cmd,
        "--no-playlist",
        "--no-warnings",
        "--ffmpeg-location",
        str(Path(binaries.ffmpeg).parent),
        "--add-headers",
        "Accept-Language:ar-MA,ar;q=0.9,en;q=0.8",
        "--retries",
        "3",
        "--fragment-retries",
        "3",
    ]


def probe_youtube_metadata(url: str, binaries: BinarySet) -> tuple[float, int | None]:
    """Fetch YouTube metadata via yt-dlp without downloading the video."""
    completed = run_command_array(
        [
            *_yt_dlp_base_args(binaries),
            "--dump-single-json",
            "--skip-download",
            url,
        ],
        timeout_sec=45,
        error_code="YOUTUBE_PROBE_FAILED",
    )

    try:
        meta = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise PipelineError(
            code="YOUTUBE_PROBE_FAILED",
            message_en="Could not parse YouTube metadata.",
            message_ar="تعذر قراءة معلومات فيديو يوتيوب.",
            message_fr="Impossible d'analyser les métadonnées YouTube.",
        ) from exc

    if meta.get("is_live"):
        raise PipelineError(
            code="LIVE_STREAM_UNSUPPORTED",
            message_en="Live streams are not supported.",
            message_ar="البث المباشر غير مدعوم.",
            message_fr="Les diffusions en direct ne sont pas prises en charge.",
        )

    raw_duration = meta.get("duration")
    if raw_duration is None:
        raise PipelineError(
            code="YOUTUBE_PROBE_FAILED",
            message_en="YouTube video duration is unavailable.",
            message_ar="مدة فيديو يوتيوب غير متوفرة.",
            message_fr="La durée de la vidéo YouTube est indisponible.",
        )

    duration_sec = float(raw_duration)
    size_estimate = meta.get("filesize") or meta.get("filesize_approx")
    return duration_sec, int(size_estimate) if size_estimate else None


def download_youtube_video(
    url: str,
    output_dir: Path,
    binaries: BinarySet,
    plan: PlanTier,
) -> Path:
    """Validate YouTube metadata against plan limits, then download the source video."""
    duration_sec, size_estimate = probe_youtube_metadata(url, binaries)
    enforce_limits(plan, duration_sec=duration_sec, size_bytes=size_estimate)

    max_bytes = PLAN_LIMITS[plan].max_size_bytes
    output_template = str(output_dir / "source.%(ext)s")

    run_command_array(
        [
            *_yt_dlp_base_args(binaries),
            "--max-filesize",
            str(max_bytes),
            "-f",
            "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/b",
            "-o",
            output_template,
            url,
        ],
        timeout_sec=600,
        error_code="YOUTUBE_DOWNLOAD_FAILED",
    )

    candidates = sorted(output_dir.glob("source.*"))
    media_files = [p for p in candidates if p.is_file() and not p.name.endswith(".part")]
    if not media_files:
        raise PipelineError(
            code="YOUTUBE_DOWNLOAD_FAILED",
            message_en="YouTube download produced no media file.",
            message_ar="لم يتم العثور على الملف بعد تنزيله من يوتيوب.",
            message_fr="Le téléchargement YouTube n'a produit aucun fichier.",
        )
    return media_files[0]


def extract_audio(
    input_path: Path,
    output_wav_path: Path,
    binaries: BinarySet,
) -> Path:
    """Extract 16 kHz mono PCM WAV audio locally using FFmpeg argument array."""
    if output_wav_path.exists():
        output_wav_path.unlink()

    try:
        run_command_array(
            [
                binaries.ffmpeg,
                "-y",
                "-i",
                str(input_path),
                "-vn",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                str(output_wav_path),
            ],
            timeout_sec=300,
            error_code="AUDIO_EXTRACT_FAILED",
        )
    except Exception:
        if output_wav_path.exists():
            output_wav_path.unlink(missing_ok=True)
        raise

    if not output_wav_path.is_file() or output_wav_path.stat().st_size <= 44:
        output_wav_path.unlink(missing_ok=True)
        raise PipelineError(
            code="AUDIO_EXTRACT_FAILED",
            message_en="Audio extraction produced an empty WAV file.",
            message_ar="فشل استخراج الصوت من الملف.",
            message_fr="L'extraction audio a produit un fichier vide.",
        )

    return output_wav_path


def ingest_source(
    source: str,
    *,
    source_kind: SourceKind,
    plan: PlanTier,
    work_dir: str | Path,
    binaries: BinarySet | None = None,
    on_progress: ProgressCallback | None = None,
) -> IngestResult:
    """Run full Phase 1 ingest: validate source, enforce limits, and extract WAV audio."""
    emit = on_progress or _noop_progress
    resolved_bins = binaries or resolve_binaries()
    safe_workdir = ensure_safe_workdir(work_dir)

    emit("ingest", 10, "Validating input source")
    if source_kind == "file":
        local_path = validate_local_file_path(source)
        # Pre-check raw file size before running ffprobe
        enforce_limits(plan, duration_sec=None, size_bytes=local_path.stat().st_size)
        media_path = local_path
    elif source_kind == "youtube":
        valid_url = validate_youtube_url(source)
        emit("ingest", 25, "Checking YouTube metadata")
        media_path = download_youtube_video(valid_url, safe_workdir, resolved_bins, plan)
    else:
        raise PipelineError(
            code="INVALID_INPUT",
            message_en=f"Unsupported source_kind: {source_kind}",
            message_ar="نوع المصدر غير مدعوم.",
            message_fr=f"Type de source non pris en charge : {source_kind}",
        )

    emit("ingest", 55, "Probing media streams with ffprobe")
    media_info = probe_media(media_path, resolved_bins, source_kind=source_kind)
    enforce_limits(
        plan,
        duration_sec=media_info.duration_sec,
        size_bytes=media_info.size_bytes,
    )

    emit("ingest", 75, "Extracting 16 kHz mono WAV audio")
    audio_wav = extract_audio(media_path, safe_workdir / "audio_16k.wav", resolved_bins)

    emit("ingest", 100, "Ingest complete")
    return IngestResult(
        media=media_info,
        audio_wav_path=str(audio_wav),
        work_dir=str(safe_workdir),
    )
