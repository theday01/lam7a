"""Direct OpenAI-compatible pipeline (no proxy) for users with their own key.

Fixes over the previous implementation:

* chunk offsets are derived from the true frame position, so word timestamps no
  longer drift by ``overlap`` seconds per chunk (which made captions and cuts
  land seconds away from the actual speech on long episodes),
* overlapping chunks are merged monotonically without dropping words,
* clip selection covers the *whole* transcript in sentence-aware windows
  instead of only the first 600 words and always validates the model output.
"""

from __future__ import annotations

import json
import os
import re
import wave
from pathlib import Path
from typing import Any, Callable
from urllib import request as urllib_request
from urllib.error import HTTPError, URLError

from .models import (
    ClipCandidate,
    DialectId,
    PipelineError,
    TranscriptResult,
    WordTimestamp,
)
from .prompts import CLIP_SELECTION_SYSTEM_PROMPT, DIALECT_LABELS, DIALECT_PROMPTS

ProgressCallback = Callable[[str, int, str], None]

_WHISPER_ENDPOINT = "https://api.openai.com/v1/audio/transcriptions"
_CHAT_ENDPOINT = "https://api.openai.com/v1/chat/completions"
_WHISPER_MODEL = "whisper-1"
_SELECTION_MODEL = os.environ.get("LAMHA_SELECTION_MODEL", "gpt-4o-mini")

_CHUNK_SEC = 180.0
_OVERLAP_SEC = 5.0
_WINDOW_CHARS = 9000


def _http_error(
    exc: HTTPError,
    *,
    generic_code: str,
    action_en: str,
    action_ar: str,
    action_fr: str,
) -> PipelineError:
    """Turn an OpenAI HTTP failure into an actionable, localized error."""
    body_msg = ""
    try:
        body_msg = exc.read().decode("utf-8", errors="replace")[:300]
    except Exception:
        pass

    if exc.code in (401, 403):
        return PipelineError(
            code="INVALID_OPENAI_KEY",
            message_en=(
                f"OpenAI rejected the API key (HTTP {exc.code}). Add a valid key "
                "in Settings and try again."
            ),
            message_ar=(
                "مفتاح OpenAI غير صالح أو منتهي الصلاحية. افتح الإعدادات وأضف "
                "مفتاحاً جديداً من حسابك في OpenAI."
            ),
            message_fr=(
                f"La clé OpenAI a été refusée (HTTP {exc.code}). Ajoutez une clé "
                "valide dans les réglages."
            ),
            details={"http_status": exc.code},
        )

    if exc.code == 429:
        return PipelineError(
            code="OPENAI_RATE_LIMITED",
            message_en=(
                "Your OpenAI account hit a usage or billing limit (HTTP 429). "
                "Check your OpenAI billing/usage, then retry."
            ),
            message_ar=(
                "حسابك في OpenAI تجاوز حد الاستخدام أو الرصيد (HTTP 429). "
                "تحقق من الفوترة والاستخدام في حسابك ثم أعد المحاولة."
            ),
            message_fr=(
                "Votre compte OpenAI a atteint une limite d'utilisation ou de "
                "facturation (HTTP 429). Vérifiez votre compte puis réessayez."
            ),
            details={"http_status": exc.code},
        )

    return PipelineError(
        code=generic_code,
        message_en=f"{action_en} (HTTP {exc.code}): {body_msg}",
        message_ar=f"{action_ar} (HTTP {exc.code}).",
        message_fr=f"{action_fr} (HTTP {exc.code}) : {body_msg}",
        details={"http_status": exc.code},
    )


def _wav_duration(wav_path: Path) -> float:
    with wave.open(str(wav_path), "rb") as wf:
        return wf.getnframes() / max(1.0, float(wf.getframerate()))


def _split_wav_with_offsets(
    wav_path: Path,
    work_dir: Path,
    chunk_sec: float = _CHUNK_SEC,
    overlap_sec: float = _OVERLAP_SEC,
) -> list[tuple[Path, float]]:
    """Split a WAV into overlapping chunks and return (path, true offset)."""
    with wave.open(str(wav_path), "rb") as wf:
        rate = wf.getframerate()
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        total_frames = wf.getnframes()

    duration = total_frames / float(rate)
    if duration <= chunk_sec + overlap_sec:
        return [(wav_path, 0.0)]

    work_dir.mkdir(parents=True, exist_ok=True)
    chunks: list[tuple[Path, float]] = []
    frames_per_chunk = max(1, int(rate * chunk_sec))
    frames_overlap = max(0, int(rate * overlap_sec))
    pos = 0
    idx = 0

    with wave.open(str(wav_path), "rb") as src:
        while pos < total_frames:
            offset_sec = pos / float(rate)
            src.setpos(pos)
            frames_to_read = min(frames_per_chunk + frames_overlap, total_frames - pos)
            data = src.readframes(frames_to_read)
            chunk_path = work_dir / f"chunk_{idx:04d}.wav"
            with wave.open(str(chunk_path), "wb") as dst:
                dst.setnchannels(channels)
                dst.setsampwidth(sampwidth)
                dst.setframerate(rate)
                dst.writeframes(data)
            chunks.append((chunk_path, round(offset_sec, 4)))
            pos += frames_per_chunk
            idx += 1

    return chunks


def _words_from_segments(payload: dict[str, Any], offset_sec: float) -> list[WordTimestamp]:
    """Fallback when the API returns segments without word granularity."""
    words: list[WordTimestamp] = []
    for segment in payload.get("segments") or []:
        text = str(segment.get("text") or "").strip()
        if not text:
            continue
        tokens = [t for t in text.split() if t]
        start = float(segment.get("start", 0.0))
        end = float(segment.get("end", start))
        span = max(0.1, end - start)
        step = span / max(1, len(tokens))
        for i, token in enumerate(tokens):
            w_start = start + i * step
            words.append(
                WordTimestamp(
                    word=token,
                    start=round(offset_sec + w_start, 3),
                    end=round(offset_sec + min(end, w_start + step), 3),
                    confidence=0.8,
                )
            )
    return words


def _whisper_transcribe_chunk(
    chunk_path: Path,
    *,
    api_key: str,
    dialect: DialectId,
    offset_sec: float = 0.0,
) -> list[WordTimestamp]:
    """Call Whisper for one chunk and return offset-adjusted word timestamps."""
    prompt = DIALECT_PROMPTS.get(dialect, DIALECT_PROMPTS["msa"])
    boundary = b"----LamhaFormBoundary"
    body_parts: list[bytes] = []

    def field(name: str, value: str) -> bytes:
        return (
            b"--" + boundary + b"\r\n"
            b'Content-Disposition: form-data; name="' + name.encode() + b'"\r\n\r\n'
            + value.encode("utf-8") + b"\r\n"
        )

    body_parts.append(field("model", _WHISPER_MODEL))
    body_parts.append(field("response_format", "verbose_json"))
    body_parts.append(field("timestamp_granularities[]", "word"))
    body_parts.append(field("language", "ar"))
    body_parts.append(field("prompt", prompt))
    body_parts.append(field("temperature", "0"))

    file_data = chunk_path.read_bytes()
    body_parts.append(
        b"--" + boundary + b"\r\n"
        b'Content-Disposition: form-data; name="file"; filename="audio.wav"\r\n'
        b"Content-Type: audio/wav\r\n\r\n"
        + file_data + b"\r\n"
    )
    body_parts.append(b"--" + boundary + b"--\r\n")
    body = b"".join(body_parts)

    req = urllib_request.Request(
        _WHISPER_ENDPOINT,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary.decode()}",
        },
        method="POST",
    )
    try:
        with urllib_request.urlopen(req, timeout=180) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        raise _http_error(
            exc,
            generic_code="TRANSCRIPTION_API_ERROR",
            action_en="Whisper transcription failed",
            action_ar="فشل التفريغ الصوتي عبر Whisper",
            action_fr="La transcription Whisper a échoué",
        ) from exc
    except URLError as exc:
        raise PipelineError(
            code="TRANSCRIPTION_OFFLINE",
            message_en=f"Cannot reach OpenAI API: {exc.reason}",
            message_ar="تعذر الوصول إلى خدمة التفريغ الصوتي. تحقق من اتصالك بالإنترنت.",
            message_fr=f"Impossible d'atteindre l'API OpenAI : {exc.reason}",
        ) from exc

    words: list[WordTimestamp] = []
    for item in payload.get("words") or []:
        try:
            token = str(item.get("word") or "").strip()
            start = float(item["start"]) + offset_sec
            end = float(item["end"]) + offset_sec
            if token:
                words.append(
                    WordTimestamp(
                        word=token,
                        start=round(start, 3),
                        end=round(max(start, end), 3),
                        confidence=1.0,
                    )
                )
        except (KeyError, TypeError, ValueError):
            continue

    if not words:
        words = _words_from_segments(payload, offset_sec)
    return words


def _merge_chunk_words(chunks: list[tuple[float, list[WordTimestamp]]]) -> list[WordTimestamp]:
    """Merge per-chunk words into one monotonic timeline without losing speech."""
    merged: list[WordTimestamp] = []
    for _offset, words in chunks:
        for word in words:
            start = round(word.start, 3)
            end = round(max(start, word.end), 3)
            if merged:
                if end <= merged[-1].end + 0.02:
                    # Fully inside the overlap already covered by the previous chunk.
                    continue
                if start < merged[-1].end:
                    start = merged[-1].end
                if start < merged[-1].start:
                    continue
            merged.append(
                WordTimestamp(
                    word=word.word,
                    start=start,
                    end=max(start, end),
                    confidence=word.confidence,
                )
            )
    return merged


def transcribe_wav_direct(
    wav_path: Path,
    *,
    api_key: str,
    dialect: DialectId = "darija",
    work_dir: Path | None = None,
    on_progress: ProgressCallback | None = None,
    chunk_duration_sec: float = _CHUNK_SEC,
    overlap_sec: float = _OVERLAP_SEC,
) -> TranscriptResult:
    """Transcribe a WAV via OpenAI Whisper with accurate word timestamps."""
    emit = on_progress or (lambda _s, _p, _d: None)
    emit("transcribe", 8, "Preparing audio for Whisper…")

    chunks_dir = (work_dir / "chunks") if work_dir else wav_path.parent / "chunks"
    chunks = _split_wav_with_offsets(
        wav_path,
        chunks_dir,
        chunk_sec=chunk_duration_sec,
        overlap_sec=overlap_sec,
    )
    total = max(1, len(chunks))

    all_chunks: list[tuple[float, list[WordTimestamp]]] = []
    for i, (chunk_path, offset) in enumerate(chunks):
        pct = 12 + int((i / total) * 78)
        emit("transcribe", pct, f"Transcribing part {i + 1}/{total}…")
        words = _whisper_transcribe_chunk(
            chunk_path, api_key=api_key, dialect=dialect, offset_sec=offset
        )
        all_chunks.append((offset, words))

    emit("transcribe", 94, "Merging transcription segments…")
    merged = _merge_chunk_words(all_chunks)
    if not merged:
        raise PipelineError(
            code="EMPTY_TRANSCRIPT",
            message_en="Transcription returned no words.",
            message_ar="لم يُنتج التفريغ النصي أي كلمات. تحقق من وضوح الصوت.",
            message_fr="La transcription n'a produit aucun mot.",
        )

    duration_sec = _wav_duration(wav_path)
    full_text = " ".join(w.word for w in merged)
    emit("transcribe", 100, f"Transcribed {len(merged)} words")
    return TranscriptResult(
        dialect=dialect,
        duration_sec=round(duration_sec, 3),
        text=full_text,
        words=merged,
    )


def _mmss(seconds: float) -> str:
    total = int(max(0.0, seconds))
    return f"{total // 60:02d}:{total % 60:02d}"


def _transcript_windows(
    transcript: TranscriptResult,
    max_chars: int = _WINDOW_CHARS,
) -> list[tuple[float, float, str]]:
    """Split the transcript into (start, end, timestamped text) windows.

    Lines are whole sentences, so a window never starts or ends mid-sentence.
    Returns one window for short episodes.
    """
    words = transcript.words
    if not words:
        return []

    lines: list[tuple[float, str]] = []
    current: list[WordTimestamp] = []

    def flush() -> None:
        if not current:
            return
        text = " ".join(w.word.strip() for w in current if w.word.strip())
        if text:
            lines.append((current[0].start, f"[{_mmss(current[0].start)}] {text}"))
        current.clear()

    for idx, word in enumerate(words):
        current.append(word)
        next_word = words[idx + 1] if idx + 1 < len(words) else None
        gap = (next_word.start - word.end) if next_word else 0.0
        token = word.word.strip()
        if (
            token.rstrip("\"'»)]}”’").endswith((".", "؟", "!", "?", "…", "؛"))
            or gap >= 0.6
            or len(current) >= 30
        ):
            flush()
    flush()

    windows: list[tuple[float, float, str]] = []
    chunk: list[tuple[float, str]] = []
    chunk_chars = 0
    for start, line in lines:
        if chunk and chunk_chars + len(line) > max_chars:
            windows.append((chunk[0][0], chunk[-1][0], "\n".join(l for _, l in chunk)))
            chunk, chunk_chars = [], 0
        chunk.append((start, line))
        chunk_chars += len(line) + 1
    if chunk:
        windows.append((chunk[0][0], chunk[-1][0], "\n".join(l for _, l in chunk)))

    total = transcript.duration_sec
    result: list[tuple[float, float, str]] = []
    for idx, (start, _last_start, text) in enumerate(windows):
        end = windows[idx + 1][0] if idx + 1 < len(windows) else total
        result.append((start, end, text))
    return result


def _chat_json(api_key: str, system: str, user: str) -> dict[str, Any]:
    payload = json.dumps(
        {
            "model": _SELECTION_MODEL,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "max_tokens": 2200,
            "temperature": 0.2,
        },
        ensure_ascii=False,
    ).encode("utf-8")

    req = urllib_request.Request(
        _CHAT_ENDPOINT,
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json; charset=utf-8",
        },
        method="POST",
    )
    try:
        with urllib_request.urlopen(req, timeout=90) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        raise _http_error(
            exc,
            generic_code="CLIP_SELECTION_API_ERROR",
            action_en="Clip selection failed",
            action_ar="فشل اختيار المقاطع",
            action_fr="La sélection des extraits a échoué",
        ) from exc
    except URLError as exc:
        raise PipelineError(
            code="CLIP_SELECTION_OFFLINE",
            message_en=f"Cannot reach OpenAI API: {exc.reason}",
            message_ar="تعذر الوصول إلى خدمة اختيار المقاطع.",
            message_fr=f"Impossible d'atteindre l'API OpenAI : {exc.reason}",
        ) from exc


def _extract_json(content: str) -> Any:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise PipelineError(
            code="MALFORMED_CLIPS_JSON",
            message_en=f"Model returned invalid JSON: {exc}",
            message_ar="أعاد النموذج مخرجات JSON غير صالحة.",
            message_fr=f"JSON invalide retourné par le modèle : {exc}",
        ) from exc


def select_clips_direct(
    transcript: TranscriptResult,
    *,
    api_key: str,
    on_progress: ProgressCallback | None = None,
) -> list[dict]:
    """Select well-formed, non-overlapping clips covering the whole episode."""
    from .clip_selector import MAX_CLIPS_TARGET, MAX_CLIP_SEC, MIN_CLIP_SEC, validate_and_snap_clips

    emit = on_progress or (lambda _s, _p, _d: None)
    windows = _transcript_windows(transcript)
    if not windows:
        raise PipelineError(
            code="EMPTY_TRANSCRIPT",
            message_en="Transcript is empty; cannot select clips.",
            message_ar="النص المفرّغ فارغ، لا يمكن اختيار مقاطع.",
            message_fr="La transcription est vide, impossible de choisir des extraits.",
        )

    dialect_label = DIALECT_LABELS.get(transcript.dialect, DIALECT_LABELS["msa"])
    collected: list[ClipCandidate] = []
    errors: list[PipelineError] = []
    total = len(windows)

    for idx, (window_start, window_end, window_text) in enumerate(windows):
        pct = 15 + int((idx / max(1, total)) * 70)
        emit(
            "select_clips",
            pct,
            f"Analysing episode part {idx + 1}/{total} ({_mmss(window_start)}–{_mmss(window_end)})",
        )
        expected = 6 if total == 1 else max(2, min(5, len(window_text) // 2200))
        user_prompt = (
            f"اللهجة: {dialect_label}\n"
            f"مدة الحلقة الكاملة: {transcript.duration_sec:.1f} ثانية\n"
            f"هذا الجزء يغطي من {window_start:.1f} إلى {window_end:.1f} ثانية.\n"
            f"اختر {expected} مقاطع صالحة من هذا الجزء فقط، ولا تخرج عن نطاقه الزمني.\n\n"
            f"النص مع توقيت كل جملة:\n{window_text}"
        )
        try:
            response = _chat_json(api_key, CLIP_SELECTION_SYSTEM_PROMPT, user_prompt)
            content = response["choices"][0]["message"]["content"]
            raw = _extract_json(content)
            raw_clips = raw.get("clips") if isinstance(raw, dict) else raw
            clips = validate_and_snap_clips(
                raw_clips,
                words=transcript.words,
                total_duration=transcript.duration_sec,
                min_clip_sec=MIN_CLIP_SEC,
                max_clip_sec=MAX_CLIP_SEC,
                strict=False,
            )
            collected.extend(clips)
        except PipelineError as exc:
            if exc.code in ("INVALID_OPENAI_KEY", "OPENAI_RATE_LIMITED"):
                # Configuration/billing problems will fail for every window.
                raise
            errors.append(exc)
            continue
        except (KeyError, IndexError, TypeError) as exc:
            errors.append(
                PipelineError(
                    code="MALFORMED_CLIPS_JSON",
                    message_en=f"Unexpected model response: {exc}",
                    message_ar="استجابة النموذج غير متوقعة.",
                    message_fr=f"Réponse inattendue du modèle : {exc}",
                )
            )
            continue

    if not collected:
        if errors:
            raise errors[0]
        raise PipelineError(
            code="NO_VALID_CLIPS",
            message_en="The model did not return any usable clip.",
            message_ar="لم يُرجع النموذج أي مقطع صالح.",
            message_fr="Le modèle n'a retourné aucun extrait exploitable.",
        )

    # Prefer the strongest clips; drop overlaps and duplicates across windows.
    ordered = sorted(collected, key=lambda c: (-c.score, c.start))
    final: list[ClipCandidate] = []
    for clip in ordered:
        if len(final) >= MAX_CLIPS_TARGET:
            break
        duplicate = any(
            abs(clip.start - other.start) < 1.0 and abs(clip.end - other.end) < 1.0
            for other in final
        )
        overlaps = any(clip.start < other.end and clip.end > other.start for other in final)
        if duplicate or overlaps:
            continue
        final.append(clip)

    final.sort(key=lambda c: c.start)
    emit("select_clips", 100, f"Selected {len(final)} clips")
    return [c.to_dict() for c in final]
