"""WAV audio chunking with overlap and monotonic word-timestamp merging."""

from __future__ import annotations

import wave
from dataclasses import dataclass
from pathlib import Path

from .models import PipelineError, WordTimestamp


@dataclass(frozen=True)
class AudioChunk:
    index: int
    start_sec: float
    end_sec: float
    wav_path: Path


def get_wav_duration(wav_path: Path) -> float:
    """Return WAV duration in seconds."""
    with wave.open(str(wav_path), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        if rate <= 0:
            raise PipelineError(
                code="INVALID_MEDIA",
                message_en="WAV sample rate is invalid.",
                message_ar="معدل ترميز الصوت غير صالح.",
                message_fr="La fréquence d'échantillonnage WAV est invalide.",
            )
        return frames / float(rate)


def split_wav_with_overlap(
    wav_path: Path,
    out_dir: Path,
    *,
    chunk_duration_sec: float = 180.0,
    overlap_sec: float = 5.0,
) -> list[AudioChunk]:
    """Split a PCM WAV file into overlapping chunks for transcription."""
    if chunk_duration_sec <= 0 or overlap_sec < 0 or overlap_sec >= chunk_duration_sec:
        raise ValueError("Require chunk_duration_sec > overlap_sec >= 0")

    out_dir.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "rb") as src:
        params = src.getparams()
        rate = params.framerate
        total_frames = params.nframes
        total_sec = total_frames / float(rate)

        if total_sec <= chunk_duration_sec:
            target = out_dir / "chunk_000.wav"
            with wave.open(str(target), "wb") as dst:
                dst.setparams(params)
                src.setpos(0)
                dst.writeframes(src.readframes(total_frames))
            return [AudioChunk(index=0, start_sec=0.0, end_sec=total_sec, wav_path=target)]

        stride_sec = chunk_duration_sec - overlap_sec
        chunks: list[AudioChunk] = []
        cursor_sec = 0.0
        idx = 0

        while cursor_sec < total_sec - 0.05:
            end_sec = min(total_sec, cursor_sec + chunk_duration_sec)
            start_frame = int(round(cursor_sec * rate))
            end_frame = min(total_frames, int(round(end_sec * rate)))
            frame_count = max(0, end_frame - start_frame)
            if frame_count <= 0:
                break

            target = out_dir / f"chunk_{idx:03d}.wav"
            src.setpos(start_frame)
            with wave.open(str(target), "wb") as dst:
                dst.setparams(params)
                dst.writeframes(src.readframes(frame_count))

            chunks.append(
                AudioChunk(
                    index=idx,
                    start_sec=start_frame / float(rate),
                    end_sec=end_frame / float(rate),
                    wav_path=target,
                )
            )
            if end_frame >= total_frames:
                break
            cursor_sec += stride_sec
            idx += 1

    return chunks


def merge_chunk_words(
    chunk_results: list[tuple[AudioChunk, list[WordTimestamp]]],
) -> list[WordTimestamp]:
    """Merge chunk-relative word timestamps into a single global timeline."""
    if not chunk_results:
        return []

    ordered = sorted(chunk_results, key=lambda item: item[0].index)
    merged: list[WordTimestamp] = []

    for idx, (chunk, local_words) in enumerate(ordered):
        lower_cut = 0.0
        if idx > 0:
            prev_chunk = ordered[idx - 1][0]
            if chunk.start_sec < prev_chunk.end_sec:
                lower_cut = (chunk.start_sec + prev_chunk.end_sec) / 2.0
            else:
                lower_cut = chunk.start_sec

        upper_cut = float("inf")
        if idx + 1 < len(ordered):
            next_chunk = ordered[idx + 1][0]
            if next_chunk.start_sec < chunk.end_sec:
                upper_cut = (next_chunk.start_sec + chunk.end_sec) / 2.0

        for word in local_words:
            abs_start = round(chunk.start_sec + max(0.0, word.start), 3)
            abs_end = round(chunk.start_sec + max(word.start, word.end), 3)
            mid = (abs_start + abs_end) / 2.0

            if idx > 0 and mid <= lower_cut:
                continue
            if idx + 1 < len(ordered) and mid > upper_cut:
                continue

            if merged and abs_start < merged[-1].end:
                abs_start = merged[-1].end
                abs_end = max(abs_start, abs_end)

            merged.append(
                WordTimestamp(
                    word=word.word,
                    start=abs_start,
                    end=abs_end,
                    confidence=word.confidence,
                )
            )

    return merged
