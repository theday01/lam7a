"""Pinned, checksum-verified binary resolution and safe subprocess execution."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from .models import PipelineError


@dataclass(frozen=True)
class BinarySet:
    ffmpeg: str
    ffprobe: str
    yt_dlp_cmd: tuple[str, ...]


def compute_sha256(file_path: Path) -> str:
    """Compute SHA-256 hex digest for a binary file."""
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest().lower()


def verify_manifest_checksum(binary_path: Path, manifest_path: Path) -> None:
    """Verify binary_path against an adjacent manifest.json if present."""
    if not manifest_path.exists():
        return
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PipelineError(
            code="BINARY_INTEGRITY_ERROR",
            message_en=f"Failed to read binary checksum manifest: {exc}",
            message_ar="تعذر قراءة ملف التحقق من سلامة المكونات.",
            message_fr="Impossible de lire le manifeste de contrôle des binaires.",
        ) from exc

    expected = manifest.get("sha256", {}).get(binary_path.name)
    if not expected:
        return

    actual = compute_sha256(binary_path)
    if actual != str(expected).lower():
        raise PipelineError(
            code="BINARY_INTEGRITY_ERROR",
            message_en=f"Checksum mismatch for {binary_path.name}.",
            message_ar=f"فشل التحقق من بصمة الملف {binary_path.name}.",
            message_fr=f"Échec de vérification d'intégrité pour {binary_path.name}.",
            details={"binary": binary_path.name, "expected": expected, "actual": actual},
        )


def _find_tool(name: str, bundled_dir: Path | None) -> str | None:
    exe_name = f"{name}.exe" if os.name == "nt" else name
    if bundled_dir is not None:
        candidate = bundled_dir / exe_name
        if candidate.is_file():
            verify_manifest_checksum(candidate, bundled_dir / "manifest.json")
            return str(candidate)

    in_path = shutil.which(name)
    if in_path:
        return in_path

    if os.name == "nt":
        win_fallback = Path("C:/ffmpeg/bin") / exe_name
        if win_fallback.is_file():
            return str(win_fallback)

    return None


def resolve_fonts_dir(engine_dir: str | Path | None = None) -> Path | None:
    """Locate the bundled caption font directory (Tajawal, OFL licensed).

    Order: explicit argument → LAMHA_FONTS_DIR → LAMHA_FFMPEG_DIR/fonts →
    directory next to the frozen engine → repo ``engine/fonts``.
    """
    candidates: list[Path] = []

    if engine_dir is not None:
        candidates.append(Path(engine_dir).expanduser() / "fonts")

    env_fonts = os.environ.get("LAMHA_FONTS_DIR")
    if env_fonts:
        candidates.append(Path(env_fonts).expanduser())

    env_engine = os.environ.get("LAMHA_FFMPEG_DIR")
    if env_engine:
        candidates.append(Path(env_engine).expanduser() / "fonts")

    if getattr(sys, "frozen", False):
        candidates.append(Path(sys.executable).resolve().parent / "fonts")

    candidates.append(Path(__file__).resolve().parent.parent / "fonts")

    for candidate in candidates:
        try:
            if candidate.is_dir() and any(candidate.glob("*.ttf")):
                return candidate.resolve()
        except OSError:
            continue
    return None


def resolve_binaries(ffmpeg_dir: str | Path | None = None) -> BinarySet:
    """Locate ffmpeg, ffprobe, and yt-dlp without using a shell."""
    env_dir = os.environ.get("LAMHA_FFMPEG_DIR")
    bundled_dir: Path | None = None
    if ffmpeg_dir is not None:
        bundled_dir = Path(ffmpeg_dir).expanduser().resolve()
    elif env_dir:
        bundled_dir = Path(env_dir).expanduser().resolve()
    else:
        if getattr(sys, "frozen", False):
            frozen_dir = Path(sys.executable).resolve().parent
            if frozen_dir.is_dir():
                bundled_dir = frozen_dir
        if bundled_dir is None:
            default_bin = Path(__file__).resolve().parent.parent / "bin"
            if default_bin.is_dir():
                bundled_dir = default_bin

    ffmpeg_path = _find_tool("ffmpeg", bundled_dir)
    ffprobe_path = _find_tool("ffprobe", bundled_dir)

    if not ffmpeg_path or not ffprobe_path:
        raise PipelineError(
            code="MISSING_BINARY",
            message_en="FFmpeg / FFprobe binaries could not be found.",
            message_ar="تعذر العثور على مكونات FFmpeg / FFprobe المحلية.",
            message_fr="Les binaires FFmpeg / FFprobe sont introuvables.",
        )

    if getattr(sys, "frozen", False):
        yt_dlp_cmd: tuple[str, ...] = (sys.executable, "--yt-dlp")
    else:
        yt_dlp_cmd = (sys.executable, "-m", "yt_dlp")

    return BinarySet(
        ffmpeg=ffmpeg_path,
        ffprobe=ffprobe_path,
        yt_dlp_cmd=yt_dlp_cmd,
    )


def run_command_array(
    args: Sequence[str],
    *,
    timeout_sec: int,
    error_code: str,
) -> subprocess.CompletedProcess[str]:
    """Execute a subprocess strictly via argument array (shell=False) with timeout."""
    if not args:
        raise ValueError("args must not be empty")

    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        completed = subprocess.run(
            list(args),
            shell=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_sec,
            check=False,
            creationflags=creationflags,
        )
    except subprocess.TimeoutExpired as exc:
        raise PipelineError(
            code="SUBPROCESS_TIMEOUT",
            message_en=f"Subprocess timed out after {timeout_sec}s: {Path(args[0]).name}",
            message_ar="استغرقت العملية وقتاً أطول من الحد المسموح به.",
            message_fr=f"Délai d'exécution dépassé ({timeout_sec}s).",
            details={"timeout_sec": timeout_sec, "binary": Path(args[0]).name},
        ) from exc
    except OSError as exc:
        raise PipelineError(
            code=error_code,
            message_en=f"Failed to start {Path(args[0]).name}: {exc}",
            message_ar=f"تعذر تشغيل الأداة المحلية: {Path(args[0]).name}",
            message_fr=f"Impossible de lancer {Path(args[0]).name} : {exc}",
        ) from exc

    if completed.returncode != 0:
        stderr_tail = (completed.stderr or "").strip()[-600:]
        raise PipelineError(
            code=error_code,
            message_en=f"{Path(args[0]).name} exited with code {completed.returncode}: {stderr_tail}",
            message_ar="فشلت معالجة ملف الوسائط محلياً.",
            message_fr=f"Échec de {Path(args[0]).name} (code {completed.returncode}).",
            details={"returncode": completed.returncode, "stderr": stderr_tail},
        )

    return completed
