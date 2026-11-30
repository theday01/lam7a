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
                "No local transcription engine is available in this build. Install "
                "the local ASR package (faster-whisper) or add your own OpenAI API key "
                "in Settings — the key is billed by your own OpenAI account."
            ),
            message_ar=(
                "لا يوجد محرك تفريغ محلي في هذه النسخة. ثبّت faster-whisper داخل "
                "بيئة .venv-asr بجانب التطبيق، أو أضف مفتاح OpenAI الخاص بك من "
                "الإعدادات."
            ),
            message_fr=(
                "Aucun moteur de transcription local n'est disponible dans cette "
                "version. Installez faster-whisper dans .venv-asr, ou ajoutez votre "
                "propre clé OpenAI dans les réglages."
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


# Decoding knobs tuned for Arabic podcast speech on CPU. Whisper's defaults
# favour speed; these reduce skipped/misheard words and repeated phrases.
_DECODE_OPTIONS: dict = {
    "beam_size": 5,
    "best_of": 5,
    "temperature": 0.0,
    "patience": 1.0,
    "condition_on_previous_text": False,
    "no_speech_threshold": 0.6,
    "compression_ratio_threshold": 2.4,
    "log_prob_threshold": -1.0,
    "repetition_penalty": 1.05,
    "hallucination_silence_threshold": 2.0,
}

_ZERO_WIDTH = "\u200b\u200c\u200d\u200e\u200f\ufeff"


def _clean_token(raw: str) -> str:
    """Normalise one ASR token without changing the spoken word."""
    token = (raw or "").replace("\u00a0", " ").strip(_ZERO_WIDTH + " \t\r\n")
    return " ".join(token.split())


def _normalise_words(words: list[WordTimestamp]) -> list[WordTimestamp]:
    """Keep word timestamps monotonic and drop empty/duplicate fragments."""
    cleaned: list[WordTimestamp] = []
    for word in words:
        token = _clean_token(word.word)
        if not token:
            continue
        start = max(0.0, round(float(word.start), 3))
        end = round(max(start, float(word.end)), 3)
        if cleaned:
            if end <= cleaned[-1].start:
                continue
            if start < cleaned[-1].end - 0.02:
                start = cleaned[-1].end
            if end <= start:
                end = round(start + 0.08, 3)
        cleaned.append(
            WordTimestamp(word=token, start=start, end=end, confidence=word.confidence)
        )
    return cleaned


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
    prompt = DIALECT_PROMPTS.get(dialect, DIALECT_PROMPTS["msa"])
    transcribe_kwargs: dict = {
        "language": "ar",
        "vad_filter": True,
        # speech_pad keeps the first/last word of a phrase from being clipped
        # by the voice-activity detector.
        "vad_parameters": {"min_silence_duration_ms": 300, "speech_pad_ms": 250},
        "word_timestamps": True,
        "initial_prompt": prompt,
        **_DECODE_OPTIONS,
    }
    try:
        segments, _info = model.transcribe(str(wav_path), **transcribe_kwargs)
    except TypeError:
        # Older faster-whisper builds reject newer keyword arguments.
        for key in ("hallucination_silence_threshold", "patience", "best_of"):
            transcribe_kwargs.pop(key, None)
        segments, _info = model.transcribe(str(wav_path), **transcribe_kwargs)

    words: list[WordTimestamp] = []
    for segment in segments:
        seg_words = getattr(segment, "words", None) or []
        for item in seg_words:
            token = _clean_token(item.word or "")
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
    return _normalise_words(words)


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
        temperature=0.0,
        beam_size=5,
        condition_on_previous_text=False,
    )

    words: list[WordTimestamp] = []
    for segment in result.get("segments", []):
        for item in segment.get("words", []) or []:
            token = _clean_token(str(item.get("word") or ""))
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
    return _normalise_words(words)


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
