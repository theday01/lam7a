"""Optional fully-local speech-to-text (offline, no API key, no proxy).

Two backends are supported when the user has them installed:

* ``faster-whisper`` (recommended — CPU int8, small download, word timestamps)
* ``openai-whisper`` (PyTorch based)

The model is downloaded once to the Hugging Face cache (or
``LAMHA_ASR_MODEL_DIR``) and reused afterwards. When neither backend is
available we raise a clear, actionable error instead of inventing captions.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import wave
from pathlib import Path
from typing import Callable

from .models import DialectId, PipelineError, TranscriptResult, WordTimestamp
from .prompts import DIALECT_PROMPTS

ProgressCallback = Callable[[str, int, str], None]

DEFAULT_MODEL_SIZE = "small"


def _wav_duration(wav_path: Path) -> float:
    with wave.open(str(wav_path), "rb") as wf:
        rate = wf.getframerate() or 16000
        return wf.getnframes() / float(rate)


def _module_available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def detect_backend() -> str | None:
    """Return the name of the installed local ASR backend, if any."""
    if _module_available("faster_whisper"):
        return "faster-whisper"
    if _module_available("whisper"):
        return "openai-whisper"
    return None


def is_available() -> bool:
    return detect_backend() is not None


def missing_engine_error() -> PipelineError:
    # The packaged app does not bundle a Python ASR runtime, so telling end
    # users to pip install one would be misleading. Only the developer build
    # can fall back to a local engine.
    if getattr(sys, "frozen", False):
        return PipelineError(
            code="TRANSCRIPTION_ENGINE_MISSING",
            message_en=(
                "Add your own OpenAI API key in Settings to enable transcription. "
                "Lamha is free; the key is billed by your own OpenAI account."
            ),
            message_ar=(
                "أضف مفتاح OpenAI الخاص بك من الإعدادات لتفعيل التفريغ النصي. "
                "لمحة مجانية، والمفتاح تُدفع تكلفته من حسابك في OpenAI."
            ),
            message_fr=(
                "Ajoutez votre propre clé OpenAI dans les réglages pour activer la "
                "transcription. Lamha est gratuit ; la clé est facturée par votre "
                "compte OpenAI."
            ),
        )
    return PipelineError(
        code="TRANSCRIPTION_ENGINE_MISSING",
        message_en=(
            "No speech-to-text engine is configured yet. Add your own OpenAI API "
            "key in Settings (Settings → OpenAI API key), or install a local "
            "engine for offline transcription (pip install faster-whisper)."
        ),
        message_ar=(
            "لم تُضف محرك تفريغ نصي بعد. أضف مفتاح OpenAI الخاص بك من الإعدادات "
            "(الإعدادات ← مفتاح OpenAI)، أو ثبّت محركاً محلياً للعمل دون اتصال "
            "(pip install faster-whisper)."
        ),
        message_fr=(
            "Aucun moteur de transcription n'est encore configuré. Ajoutez votre "
            "propre clé OpenAI dans les réglages (Réglages → clé API OpenAI), ou "
            "installez un moteur local (pip install faster-whisper)."
        ),
    )


def _model_size(requested: str | None) -> str:
    return (requested or os.environ.get("LAMHA_ASR_MODEL") or DEFAULT_MODEL_SIZE).strip()


def _transcribe_faster_whisper(
    wav_path: Path,
    *,
    dialect: DialectId,
    model_size: str,
    on_progress: ProgressCallback,
) -> list[WordTimestamp]:
    from faster_whisper import WhisperModel  # type: ignore[import-not-found]

    model_dir = os.environ.get("LAMHA_ASR_MODEL_DIR") or None
    model_kwargs: dict = {"device": "cpu", "compute_type": "int8"}
    if model_dir:
        model = WhisperModel(model_size, download_root=model_dir, **model_kwargs)
    else:
        model = WhisperModel(model_size, **model_kwargs)

    total = max(0.1, _wav_duration(wav_path))
    segments, _info = model.transcribe(
        str(wav_path),
        language="ar",
        beam_size=5,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 300},
        word_timestamps=True,
        condition_on_previous_text=False,
        initial_prompt=DIALECT_PROMPTS.get(dialect, DIALECT_PROMPTS["msa"]),
    )

    words: list[WordTimestamp] = []
    for segment in segments:
        seg_words = getattr(segment, "words", None) or []
        for item in seg_words:
            token = (item.word or "").strip()
            if not token:
                continue
            words.append(
                WordTimestamp(
                    word=token,
                    start=round(float(item.start), 3),
                    end=round(max(float(item.start), float(item.end)), 3),
                    confidence=1.0,
                )
            )
        if seg_words:
            on_progress(
                "transcribe",
                min(94, 15 + int((float(segment.end) / total) * 75)),
                f"Local transcription: {float(segment.end):.0f}s / {total:.0f}s",
            )
    return words


def _transcribe_openai_whisper(
    wav_path: Path,
    *,
    dialect: DialectId,
    model_size: str,
    on_progress: ProgressCallback,
) -> list[WordTimestamp]:
    import whisper  # type: ignore[import-not-found]

    model = whisper.load_model(model_size)
    on_progress("transcribe", 30, f"Local Whisper ({model_size}) is transcribing…")
    result = model.transcribe(
        str(wav_path),
        language="ar",
        word_timestamps=True,
        initial_prompt=DIALECT_PROMPTS.get(dialect, DIALECT_PROMPTS["msa"]),
        fp16=False,
        verbose=False,
        condition_on_previous_text=False,
    )

    words: list[WordTimestamp] = []
    for segment in result.get("segments", []):
        for item in segment.get("words", []) or []:
            token = str(item.get("word") or "").strip()
            if not token:
                continue
            start = float(item.get("start", 0.0))
            end = float(item.get("end", start))
            words.append(
                WordTimestamp(
                    word=token,
                    start=round(start, 3),
                    end=round(max(start, end), 3),
                    confidence=1.0,
                )
            )
    return words


def transcribe_wav_local(
    wav_path: Path,
    *,
    dialect: DialectId = "darija",
    model_size: str | None = None,
    on_progress: ProgressCallback | None = None,
) -> TranscriptResult:
    """Transcribe a 16 kHz mono WAV locally with whichever engine is installed."""
    emit = on_progress or (lambda _s, _p, _d: None)
    backend = detect_backend()
    if backend is None:
        raise missing_engine_error()

    size = _model_size(model_size)
    emit("transcribe", 12, f"Loading local ASR engine ({backend}, model={size})…")

    try:
        if backend == "faster-whisper":
            words = _transcribe_faster_whisper(
                wav_path, dialect=dialect, model_size=size, on_progress=emit
            )
        else:
            words = _transcribe_openai_whisper(
                wav_path, dialect=dialect, model_size=size, on_progress=emit
            )
    except PipelineError:
        raise
    except Exception as exc:  # model download / memory / runtime failure
        raise PipelineError(
            code="LOCAL_ASR_FAILED",
            message_en=f"Local transcription failed ({backend}): {exc}",
            message_ar=(
                "تعذر التفريغ النصي محلياً. تأكد من تثبيت المحرك وتنزيل النموذج، "
                "أو استخدم مفتاح OpenAI من الإعدادات."
            ),
            message_fr=f"La transcription locale a échoué ({backend}) : {exc}",
            details={"backend": backend, "model": size},
        ) from exc

    if not words:
        raise PipelineError(
            code="EMPTY_TRANSCRIPT",
            message_en="Local transcription produced no words (silent or unsupported audio).",
            message_ar="لم يُنتج التفريغ المحلي أي كلمات. تحقق من وجود صوت واضح في الملف.",
            message_fr="La transcription locale n'a produit aucun mot.",
        )

    duration = round(_wav_duration(wav_path), 3)
    full_text = " ".join(w.word for w in words)
    emit("transcribe", 100, f"Local transcription complete ({len(words)} words)")
    return TranscriptResult(
        dialect=dialect,
        duration_sec=duration,
        text=full_text,
        words=words,
    )
