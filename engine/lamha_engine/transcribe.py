"""Phase 2 transcription: chunked WAV upload to proxy and timestamp merge."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from .chunker import get_wav_duration, merge_chunk_words, split_wav_with_overlap
from .models import DialectId, PipelineError, TranscriptResult, WordTimestamp
from .proxy_client import ProxyClient

ProgressCallback = Callable[[str, int, str], None]


def transcribe_wav(
    wav_path: Path,
    *,
    dialect: DialectId,
    work_dir: Path,
    client: ProxyClient,
    chunk_duration_sec: float = 180.0,
    overlap_sec: float = 5.0,
    on_progress: ProgressCallback | None = None,
) -> TranscriptResult:
    """Chunk WAV audio with overlap, call /transcribe per chunk, and merge timestamps."""
    emit = on_progress or (lambda _s, _p, _d: None)
    total_duration = get_wav_duration(wav_path)
    chunks_dir = work_dir / "chunks"

    emit("transcribe", 10, "Splitting audio into overlapping chunks")
    chunks = split_wav_with_overlap(
        wav_path,
        chunks_dir,
        chunk_duration_sec=chunk_duration_sec,
        overlap_sec=overlap_sec,
    )

    chunk_results = []
    total_chunks = max(1, len(chunks))
    for i, chunk in enumerate(chunks):
        pct = 15 + int((i / total_chunks) * 75)
        emit("transcribe", pct, f"Transcribing chunk {i + 1}/{total_chunks} ({dialect})")
        raw = client.post_transcribe_chunk(
            wav_path=chunk.wav_path,
            dialect=dialect,
            chunk_index=chunk.index,
        )
        raw_words = raw.get("words")
        if not isinstance(raw_words, list):
            raise PipelineError(
                code="MALFORMED_TRANSCRIPT",
                message_en="Transcription response missing 'words' list.",
                message_ar="استجابة التفريغ النصي لا تحتوي على قائمة كلمات صالحة.",
                message_fr="La réponse de transcription ne contient pas de liste 'words'.",
            )
        parsed_words: list[WordTimestamp] = []
        for item in raw_words:
            try:
                word_str = str(item["word"]).strip()
                start = float(item["start"])
                end = float(item["end"])
                conf = float(item.get("confidence", 1.0))
            except (KeyError, TypeError, ValueError) as exc:
                raise PipelineError(
                    code="MALFORMED_TRANSCRIPT",
                    message_en=f"Invalid word entry in transcript: {exc}",
                    message_ar="بيانات الكلمات في التفريغ النصي غير مكتملة.",
                    message_fr=f"Entrée de mot invalide dans la transcription : {exc}",
                ) from exc
            if word_str:
                parsed_words.append(
                    WordTimestamp(word=word_str, start=start, end=max(start, end), confidence=conf)
                )
        chunk_results.append((chunk, parsed_words))

    emit("transcribe", 95, "Merging overlapping chunk timestamps")
    merged_words = merge_chunk_words(chunk_results)
    full_text = " ".join(w.word for w in merged_words)

    emit("transcribe", 100, f"Transcribed {len(merged_words)} words")
    return TranscriptResult(
        dialect=dialect,
        duration_sec=round(total_duration, 3),
        text=full_text,
        words=merged_words,
    )
