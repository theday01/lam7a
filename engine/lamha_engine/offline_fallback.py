"""Offline mode: real local speech-to-text + transcript-driven clip selection.

Offline mode never fabricates speech. If no local ASR engine is installed the
pipeline stops with an actionable error instead of burning fake Arabic phrases
onto the video. Clip selection without an LLM works from the real transcript:
sentences are scored and grouped into complete, non-overlapping ideas.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from .local_asr import transcribe_wav_local
from .models import ClipCandidate, DialectId, PipelineError, TranscriptResult, WordTimestamp

ProgressCallback = Callable[[str, int, str], None]

MIN_CLIP_SEC = 20.0
MAX_CLIP_SEC = 60.0
TARGET_CLIP_SEC = 34.0
MAX_CLIPS = 5

SENTENCE_END = (".", "؟", "!", "?", "…", "؛", ":")
_HOOK_HINTS = (
    "كيفاش",
    "كيف",
    "علاش",
    "لماذا",
    "أهم",
    "السر",
    "خطأ",
    "غلط",
    "نصيحة",
    "تجربة",
    "مشكل",
    "حقيقة",
    "لازم",
    "خاصك",
    "بزاف",
    "فلوس",
    "درهم",
    "مليون",
    "ألف",
    "بالمية",
    "%",
    "درس",
    "قاعدة",
    "الفرق",
)


def transcribe_wav_offline(
    wav_path: Path,
    *,
    dialect: DialectId = "darija",
    model_size: str | None = None,
    on_progress: ProgressCallback | None = None,
) -> TranscriptResult:
    """Transcribe locally with faster-whisper/openai-whisper (no cloud calls)."""
    return transcribe_wav_local(
        wav_path,
        dialect=dialect,
        model_size=model_size,
        on_progress=on_progress,
    )


def _word_text(sentence: list[WordTimestamp]) -> str:
    return " ".join(w.word.strip() for w in sentence if w.word.strip())


def _clean_title(text: str, max_words: int = 7) -> str:
    cleaned = text.strip().strip("\"'»«“”").rstrip("".join(SENTENCE_END)).strip()
    words = cleaned.split()
    if len(words) > max_words:
        cleaned = " ".join(words[:max_words]).rstrip("،,") + "…"
    return cleaned or "مقطع من الحلقة"


def _clean_hook(text: str, max_words: int = 9) -> str:
    words = text.strip().split()
    hook = " ".join(words[:max_words]).strip().rstrip("،,")
    if len(words) > max_words:
        hook += "…"
    return hook or text.strip()[:45]


def _split_sentences(words: list[WordTimestamp]) -> list[list[WordTimestamp]]:
    """Group words into spoken sentences (punctuation, pauses, max length)."""
    sentences: list[list[WordTimestamp]] = []
    current: list[WordTimestamp] = []
    for idx, word in enumerate(words):
        token = word.word.strip()
        if not token:
            continue
        current.append(word)
        next_word = words[idx + 1] if idx + 1 < len(words) else None
        gap = (next_word.start - word.end) if next_word else 0.0
        ends_sentence = token.rstrip("\"'»)]}”’").endswith(SENTENCE_END)
        if ends_sentence or gap >= 0.7 or len(current) >= 32:
            sentences.append(current)
            current = []
    if current:
        sentences.append(current)
    return [s for s in sentences if _word_text(s)]


def _score_sentence(sentence: list[WordTimestamp]) -> float:
    text = _word_text(sentence)
    duration = max(0.1, sentence[-1].end - sentence[0].start)
    score = 52.0
    score += min(16.0, len(sentence) * 0.7)
    if "؟" in text or "?" in text:
        score += 10.0
    if any(ch.isdigit() for ch in text):
        score += 6.0
    lowered = text.lower()
    score += 3.5 * sum(1 for hint in _HOOK_HINTS if hint in lowered)
    if duration < 5.0:
        score -= 8.0
    elif duration > 40.0:
        score -= 5.0
    if len(text) < 25:
        score -= 6.0
    return max(20.0, min(99.0, score))


def select_clips_offline(
    transcript: TranscriptResult,
    *,
    on_progress: ProgressCallback | None = None,
    min_clip_sec: float = MIN_CLIP_SEC,
    max_clip_sec: float = MAX_CLIP_SEC,
    max_clips: int = MAX_CLIPS,
) -> list[ClipCandidate]:
    """Select complete, non-overlapping ideas from the real transcript."""
    emit = on_progress or (lambda _s, _p, _d: None)
    emit("select_clips", 20, "Scoring sentences locally (offline mode)…")

    total = max(1.0, transcript.duration_sec)
    sentences = _split_sentences(transcript.words)

    if not sentences:
        raise PipelineError(
            code="EMPTY_TRANSCRIPT",
            message_en="Transcript has no words to select clips from.",
            message_ar="النص المفرّغ لا يحتوي على كلمات لاختيار المقاطع.",
            message_fr="La transcription ne contient aucun mot exploitable.",
        )

    # Very short source: export it as one complete clip.
    if total <= min_clip_sec + 12.0:
        sentence = sentences[0]
        text = _word_text(sentence)
        emit("select_clips", 100, "Selected 1 clip (short source)")
        return [
            ClipCandidate(
                start=0.0,
                end=round(total, 3),
                title=_clean_title(text),
                hook=_clean_hook(text),
                score=80.0,
                reason="المقطع كامل الحلقة القصيرة، اختير محلياً دون نموذج لغوي.",
            )
        ]

    candidates: list[tuple[float, int, int, float, float]] = []
    for start_idx in range(len(sentences)):
        window: list[list[WordTimestamp]] = []
        for end_idx in range(start_idx, len(sentences)):
            window.append(sentences[end_idx])
            start_sec = sentences[start_idx][0].start
            end_sec = sentences[end_idx][-1].end
            duration = end_sec - start_sec
            if duration > max_clip_sec:
                break
            if duration >= min_clip_sec:
                scores = [_score_sentence(s) for s in window]
                density = sum(scores) / len(scores)
                completeness = 8.0 if end_idx == start_idx else 4.0
                length_bonus = 6.0 - abs(duration - TARGET_CLIP_SEC) * 0.15
                candidates.append(
                    (
                        density + completeness + length_bonus,
                        start_idx,
                        end_idx,
                        start_sec,
                        end_sec,
                    )
                )
            if duration >= TARGET_CLIP_SEC:
                break

    if not candidates:
        # Sentences are longer than the maximum duration → hard cut at max.
        start = sentences[0][0].start
        end = min(total, start + max_clip_sec)
        text = _word_text(sentences[0])
        return [
            ClipCandidate(
                start=round(start, 3),
                end=round(end, 3),
                title=_clean_title(text),
                hook=_clean_hook(text),
                score=70.0,
                reason="مقطع طويل قُسّم عند حد المدة الأقصى.",
            )
        ]

    candidates.sort(key=lambda item: item[0], reverse=True)
    chosen: list[ClipCandidate] = []
    used_ranges: list[tuple[float, float]] = []

    for score, start_idx, end_idx, start_sec, end_sec in candidates:
        if len(chosen) >= max_clips:
            break
        if any(start_sec < used_end and end_sec > used_start for used_start, used_end in used_ranges):
            continue
        text = _word_text(sentences[start_idx])
        duration = end_sec - start_sec
        chosen.append(
            ClipCandidate(
                start=round(start_sec, 3),
                end=round(end_sec, 3),
                title=_clean_title(text),
                hook=_clean_hook(text),
                score=round(min(99.0, score), 1),
                reason=(
                    "فكرة مكتملة داخل الحلقة: بداية جملة، تطور، ونهاية واضحة "
                    f"({duration:.0f} ثانية). اختيار محلي دون نموذج لغوي."
                ),
            )
        )
        used_ranges.append((start_sec, end_sec))

    chosen.sort(key=lambda c: c.start)
    emit("select_clips", 100, f"Selected {len(chosen)} clips locally")
    return chosen
