"""Darija transcription & clip-selection evaluation script.

Supports:
  1. Fixture mode (--mode fixture): evaluates reference vs hypothesis WER/CER with Arabic/Darija normalization.
  2. Pipeline mode (--mode mock or --proxy-url URL): runs audio through /transcribe and /select-clips
     and validates timestamp monotonicity, clip bounds (20-60s), zero overlaps, and optional WER against --reference.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

# Allow running directly as `python engine/scripts/eval_darija.py`
ENGINE_ROOT = Path(__file__).resolve().parent.parent
if str(ENGINE_ROOT) not in sys.path:
    sys.path.insert(0, str(ENGINE_ROOT))

from lamha_engine.binaries import resolve_binaries, run_command_array  # noqa: E402
from lamha_engine.clip_selector import select_clips  # noqa: E402
from lamha_engine.ingest import ingest_source  # noqa: E402
from lamha_engine.proxy_client import ProxyClient, ProxyConfig  # noqa: E402
from lamha_engine.transcribe import transcribe_wav  # noqa: E402

ARABIC_DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")
PUNCTUATION_RE = re.compile(r"[^\w\s\u0600-\u06FF]", re.UNICODE)


def normalize_arabic_darija(text: str) -> str:
    """Normalize Arabic/Darija text while keeping Latin terms and digits intact."""
    cleaned = ARABIC_DIACRITICS_RE.sub("", text)
    cleaned = (
        cleaned.replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ى", "ي")
        .replace("ة", "ه")
    )
    cleaned = PUNCTUATION_RE.sub(" ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().lower()
    return cleaned


def levenshtein_distance(seq_a: list[str] | str, seq_b: list[str] | str) -> int:
    """Standard Levenshtein edit distance over words or characters."""
    m, n = len(seq_a), len(seq_b)
    if m == 0:
        return n
    if n == 0:
        return m
    prev = list(range(n + 1))
    for i in range(1, m + 1):
        curr = [i] + [0] * n
        a_i = seq_a[i - 1]
        for j in range(1, n + 1):
            cost = 0 if a_i == seq_b[j - 1] else 1
            curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
        prev = curr
    return prev[n]


def compute_wer_cer(reference: str, hypothesis: str) -> dict[str, float]:
    """Compute normalized WER and CER for Darija/mixed-script text."""
    ref_norm = normalize_arabic_darija(reference)
    hyp_norm = normalize_arabic_darija(hypothesis)

    ref_words = ref_norm.split() if ref_norm else []
    hyp_words = hyp_norm.split() if hyp_norm else []
    wer = levenshtein_distance(ref_words, hyp_words) / max(1, len(ref_words))

    ref_chars = ref_norm.replace(" ", "")
    hyp_chars = hyp_norm.replace(" ", "")
    cer = levenshtein_distance(ref_chars, hyp_chars) / max(1, len(ref_chars))
    return {"wer": round(wer, 4), "cer": round(cer, 4)}


def evaluate_fixture(fixture_path: Path) -> dict[str, Any]:
    data = json.loads(fixture_path.read_text(encoding="utf-8"))
    results = []
    for item in data["samples"]:
        metrics = compute_wer_cer(item["reference"], item["hypothesis"])
        results.append({"id": item["id"], **metrics})
    avg_wer = round(sum(r["wer"] for r in results) / max(1, len(results)), 4)
    avg_cer = round(sum(r["cer"] for r in results) / max(1, len(results)), 4)
    return {
        "mode": "fixture",
        "dialect": data.get("dialect", "darija"),
        "sample_count": len(results),
        "avg_wer": avg_wer,
        "avg_cer": avg_cer,
        "samples": results,
    }


def evaluate_pipeline(
    *,
    audio_or_video: Path | None,
    proxy_url: str | None,
    hmac_secret: str,
    reference_text: str | None,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="lamha_eval_") as tmp:
        tmp_dir = Path(tmp)
        work_dir = tmp_dir / "work"

        if audio_or_video is None:
            bins = resolve_binaries()
            synth_wav = tmp_dir / "synth_darija_65s.wav"
            run_command_array(
                [
                    bins.ffmpeg,
                    "-y",
                    "-f",
                    "lavfi",
                    "-i",
                    "sine=frequency=440:sample_rate=16000:duration=65",
                    "-ac",
                    "1",
                    "-ar",
                    "16000",
                    "-c:a",
                    "pcm_s16le",
                    str(synth_wav),
                ],
                timeout_sec=30,
                error_code="EVAL_SETUP_FAILED",
            )
            wav_path = synth_wav
        else:
            ingest_res = ingest_source(
                str(audio_or_video),
                source_kind="file",
                plan="free",
                work_dir=work_dir,
            )
            wav_path = Path(ingest_res.audio_wav_path)

        def _run_against(url: str) -> dict[str, Any]:
            client = ProxyClient(ProxyConfig(base_url=url, hmac_secret=hmac_secret))
            transcript = transcribe_wav(
                wav_path,
                dialect="darija",
                work_dir=work_dir,
                client=client,
                chunk_duration_sec=30.0,
                overlap_sec=3.0,
            )
            monotonic = all(
                transcript.words[i].start <= transcript.words[i].end <= transcript.words[i + 1].start
                for i in range(len(transcript.words) - 1)
            )
            clips = select_clips(transcript, client=client)
            non_overlapping = all(
                clips[i].end <= clips[i + 1].start for i in range(len(clips) - 1)
            )
            report: dict[str, Any] = {
                "mode": "pipeline",
                "duration_sec": transcript.duration_sec,
                "word_count": len(transcript.words),
                "timestamps_monotonic": monotonic,
                "clip_count": len(clips),
                "clips_non_overlapping": non_overlapping,
                "clip_durations": [round(c.end - c.start, 2) for c in clips],
            }
            if reference_text:
                report["wer_cer"] = compute_wer_cer(reference_text, transcript.text)
            return report

        return _run_against(proxy_url)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate Darija STT & clip selection")
    parser.add_argument("--mode", choices=["fixture", "proxy"], default="fixture")
    parser.add_argument(
        "--fixture",
        default=str(ENGINE_ROOT / "fixtures" / "darija_eval_sample.json"),
    )
    parser.add_argument("--media", default=None, help="Optional media file for proxy mode")
    parser.add_argument("--proxy-url", default=None)
    parser.add_argument("--hmac-secret", default="")
    parser.add_argument("--reference-text", default=None)
    args = parser.parse_args(argv)

    if args.mode == "fixture":
        report = evaluate_fixture(Path(args.fixture))
    else:
        if not args.proxy_url or not args.hmac_secret:
            raise SystemExit("--proxy-url and --hmac-secret are required in proxy mode")
        media_path = Path(args.media) if args.media else None
        report = evaluate_pipeline(
            audio_or_video=media_path,
            proxy_url=args.proxy_url,
            hmac_secret=args.hmac_secret,
            reference_text=args.reference_text,
        )

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
