"""Input validation and plan limit enforcement (Free vs Full)."""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlparse

from .models import PLAN_LIMITS, PipelineError, PlanTier

ALLOWED_MEDIA_EXTENSIONS = {
    ".mp4",
    ".mov",
    ".mkv",
    ".webm",
    ".m4v",
    ".avi",
    ".mp3",
    ".wav",
    ".m4a",
    ".aac",
    ".flac",
}

ALLOWED_YOUTUBE_HOSTS = {
    "youtube.com",
    "www.youtube.com",
    "m.youtube.com",
    "music.youtube.com",
    "youtu.be",
}


def validate_local_file_path(raw_path: str) -> Path:
    """Validate that a local media path exists, is a regular file, and is non-empty."""
    if not raw_path or not raw_path.strip():
        raise PipelineError(
            code="INVALID_INPUT",
            message_en="No input file path provided.",
            message_ar="لم يتم تحديد مسار ملف الإدخال.",
            message_fr="Aucun chemin de fichier fourni.",
        )

    if "\x00" in raw_path:
        raise PipelineError(
            code="INVALID_INPUT",
            message_en="Invalid file path.",
            message_ar="مسار الملف غير صالح.",
            message_fr="Chemin de fichier invalide.",
        )

    resolved = Path(raw_path).expanduser().resolve()
    if not resolved.exists() or not resolved.is_file():
        raise PipelineError(
            code="FILE_NOT_FOUND",
            message_en=f"File not found: {resolved.name}",
            message_ar=f"الملف غير موجود: {resolved.name}",
            message_fr=f"Fichier introuvable : {resolved.name}",
        )

    if resolved.suffix.lower() not in ALLOWED_MEDIA_EXTENSIONS:
        raise PipelineError(
            code="UNSUPPORTED_FORMAT",
            message_en=f"Unsupported media extension: {resolved.suffix or 'none'}",
            message_ar="صيغة الملف غير مدعومة.",
            message_fr=f"Format de fichier non pris en charge : {resolved.suffix or 'aucun'}",
        )

    if resolved.stat().st_size <= 0:
        raise PipelineError(
            code="EMPTY_FILE",
            message_en="The selected file is empty.",
            message_ar="الملف المختار فارغ.",
            message_fr="Le fichier sélectionné est vide.",
        )

    return resolved


def validate_youtube_url(raw_url: str) -> str:
    """Validate that a URL is an HTTPS YouTube link with a video identifier."""
    trimmed = (raw_url or "").strip()
    if not trimmed:
        raise PipelineError(
            code="INVALID_URL",
            message_en="Please provide a YouTube URL.",
            message_ar="يرجى إدخال رابط يوتيوب.",
            message_fr="Veuillez saisir une URL YouTube.",
        )

    parsed = urlparse(trimmed)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in ALLOWED_YOUTUBE_HOSTS:
        raise PipelineError(
            code="INVALID_URL",
            message_en="Only https:// YouTube URLs are supported.",
            message_ar="يُسمح فقط بروابط يوتيوب بصيغة https://.",
            message_fr="Seules les URL YouTube en https:// sont prises en charge.",
        )

    if host == "youtu.be" and len(parsed.path.strip("/")) < 5:
        raise PipelineError(
            code="INVALID_URL",
            message_en="YouTube short link is missing a video ID.",
            message_ar="رابط يوتيوب المختصر لا يحتوي على معرف فيديو صالح.",
            message_fr="Le lien YouTube court ne contient pas d'identifiant vidéo valide.",
        )

    if host != "youtu.be" and not (
        "v=" in parsed.query
        or parsed.path.startswith("/shorts/")
        or parsed.path.startswith("/live/")
    ):
        raise PipelineError(
            code="INVALID_URL",
            message_en="YouTube URL does not reference a video.",
            message_ar="رابط يوتيوب لا يشير إلى فيديو محدد.",
            message_fr="L'URL YouTube ne pointe pas vers une vidéo.",
        )

    return trimmed


def enforce_limits(
    plan: PlanTier,
    *,
    duration_sec: float | None,
    size_bytes: int | None,
) -> None:
    """Enforce Free (7 min / 500 MB) and Full (120 min / 2 GB) duration & size limits."""
    limits = PLAN_LIMITS[plan]

    if duration_sec is not None and duration_sec > limits.max_duration_sec:
        if plan == "free":
            raise PipelineError(
                code="OVER_DURATION_LIMIT",
                message_en=(
                    f"Video duration ({int(round(duration_sec))}s) exceeds the Free plan limit "
                    "of 7 minutes (420 seconds)."
                ),
                message_ar=(
                    "مدة الفيديو تتجاوز الحد الأقصى للخطة المجانية وهو 7 دقائق (420 ثانية)."
                ),
                message_fr=(
                    "La durée de la vidéo dépasse la limite de l'offre gratuite de 7 minutes (420 secondes)."
                ),
                details={"duration_sec": duration_sec, "max_duration_sec": limits.max_duration_sec},
            )
        raise PipelineError(
            code="OVER_DURATION_LIMIT",
            message_en=(
                f"Video duration ({int(round(duration_sec))}s) exceeds the maximum limit "
                "of 120 minutes."
            ),
            message_ar="مدة الفيديو تتجاوز الحد الأقصى المسموح به (120 دقيقة).",
            message_fr="La durée de la vidéo dépasse la limite maximale de 120 minutes.",
            details={"duration_sec": duration_sec, "max_duration_sec": limits.max_duration_sec},
        )

    if size_bytes is not None and size_bytes > limits.max_size_bytes:
        if plan == "free":
            raise PipelineError(
                code="OVER_SIZE_LIMIT",
                message_en=(
                    f"File size exceeds the Free plan limit (maximum 7 minutes and 500 MB)."
                ),
                message_ar=(
                    "حجم الملف يتجاوز حد الخطة المجانية (المدة القصوى 7 دقائق، والحجم الأقصى 500 ميغابايت)."
                ),
                message_fr=(
                    "La taille du fichier dépasse la limite de l'offre gratuite (maximum 7 minutes et 500 Mo)."
                ),
                details={"size_bytes": size_bytes, "max_size_bytes": limits.max_size_bytes},
            )
        raise PipelineError(
            code="OVER_SIZE_LIMIT",
            message_en="File size exceeds the maximum limit of 2 GB.",
            message_ar="حجم الملف يتجاوز الحد الأقصى المسموح به (2 غيغابايت).",
            message_fr="La taille du fichier dépasse la limite maximale de 2 Go.",
            details={"size_bytes": size_bytes, "max_size_bytes": limits.max_size_bytes},
        )


def ensure_safe_workdir(work_dir: str | os.PathLike[str]) -> Path:
    """Create and return an absolute working directory for intermediate files."""
    path = Path(work_dir).expanduser().resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path
