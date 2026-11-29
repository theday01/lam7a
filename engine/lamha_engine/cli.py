"""JSON-lines CLI entrypoint for local Electron IPC invocation."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

from .clip_selector import select_clips
from .direct_api import select_clips_direct, transcribe_wav_direct
from .ingest import ingest_source
from .local_asr import is_available as local_asr_available, missing_engine_error
from .models import ClipCandidate, DialectId, PipelineError, TranscriptResult, WordTimestamp
from .offline_fallback import select_clips_offline, transcribe_wav_offline
from .proxy_client import ProxyClient, ProxyConfig
from .renderer import render_clip, rerender_clip_with_new_caption
from .transcribe import transcribe_wav


def _emit_json_line(payload: dict[str, Any]) -> None:
    line = json.dumps(payload, ensure_ascii=False) + "\n"
    if hasattr(sys.stdout, "buffer"):
        sys.stdout.buffer.write(line.encode("utf-8"))
        sys.stdout.buffer.flush()
    else:
        sys.stdout.write(line)
        sys.stdout.flush()


def _progress_cb(stage: str, percent: int, detail: str) -> None:
    _emit_json_line(
        {
            "event": "progress",
            "stage": stage,
            "percent": percent,
            "detail": detail,
        }
    )


def _resolve_hmac_secret(cli_secret: str | None) -> str:
    secret = cli_secret or os.environ.get("LAMHA_HMAC_SECRET", "")
    if not secret:
        raise PipelineError(
            code="MISSING_HMAC_SECRET",
            message_en="HMAC secret is required via --hmac-secret or LAMHA_HMAC_SECRET.",
            message_ar="مفتاح التوقيع مطلوب للاتصال بالخادم.",
            message_fr="La clé HMAC est requise via --hmac-secret ou LAMHA_HMAC_SECRET.",
        )
    return secret


def _validate_openai_key(raw_key: str | None) -> str | None:
    """Normalize the user's own key and fail early on an obvious typo."""
    key = (raw_key or "").strip()
    if not key:
        return None
    if not key.startswith("sk-"):
        raise PipelineError(
            code="INVALID_OPENAI_KEY",
            message_en=(
                "The OpenAI API key format is invalid (it must start with 'sk-'). "
                "Copy it again from platform.openai.com/api-keys."
            ),
            message_ar=(
                "صيغة مفتاح OpenAI غير صحيحة (يجب أن يبدأ بـ sk-). انسخ المفتاح "
                "مرة أخرى من platform.openai.com/api-keys."
            ),
            message_fr=(
                "Le format de la clé OpenAI est invalide (elle doit commencer "
                "par 'sk-'). Copiez-la à nouveau depuis platform.openai.com/api-keys."
            ),
        )
    return key


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="lamha-engine", description="Lamha local media CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    ingest_cmd = subparsers.add_parser("ingest", help="Validate media and extract 16 kHz WAV audio")
    ingest_cmd.add_argument("--source", required=True, help="Local file path or YouTube URL")
    ingest_cmd.add_argument("--source-kind", choices=["file", "youtube"], default="file")
    ingest_cmd.add_argument("--plan", choices=["free", "full"], default="full")
    ingest_cmd.add_argument("--work-dir", default=None)

    transcribe_cmd = subparsers.add_parser("transcribe", help="Transcribe a WAV file via proxy")
    transcribe_cmd.add_argument("--wav", required=True, help="Path to 16 kHz mono WAV file")
    transcribe_cmd.add_argument(
        "--dialect",
        choices=["darija", "msa", "gulf", "egyptian", "levantine"],
        default="darija",
    )
    transcribe_cmd.add_argument("--proxy-url", required=True)
    transcribe_cmd.add_argument("--hmac-secret", default=None)
    transcribe_cmd.add_argument("--license-id", default="")
    transcribe_cmd.add_argument("--work-dir", default=None)
    transcribe_cmd.add_argument("--chunk-sec", type=float, default=180.0)
    transcribe_cmd.add_argument("--overlap-sec", type=float, default=5.0)

    select_cmd = subparsers.add_parser("select-clips", help="Select clips from transcript JSON")
    select_cmd.add_argument("--transcript-json", required=True, help="Path to transcript JSON")
    select_cmd.add_argument("--proxy-url", required=True)
    select_cmd.add_argument("--hmac-secret", default=None)
    select_cmd.add_argument("--license-id", default="")

    analyze_cmd = subparsers.add_parser(
        "analyze",
        help="Run Phase 1 + Phase 2 (ingest, transcribe, select-clips)",
    )
    analyze_cmd.add_argument("--source", required=True)
    analyze_cmd.add_argument("--source-kind", choices=["file", "youtube"], default="file")
    analyze_cmd.add_argument("--plan", choices=["free", "full"], default="full")
    analyze_cmd.add_argument(
        "--dialect",
        choices=["darija", "msa", "gulf", "egyptian", "levantine"],
        default="darija",
    )
    analyze_cmd.add_argument("--proxy-url", default="local://offline")
    analyze_cmd.add_argument("--hmac-secret", default=None)
    analyze_cmd.add_argument("--license-id", default="")
    analyze_cmd.add_argument("--work-dir", default=None)
    analyze_cmd.add_argument("--chunk-sec", type=float, default=180.0)
    analyze_cmd.add_argument("--overlap-sec", type=float, default=5.0)
    analyze_cmd.add_argument("--local-offline", action="store_true")
    analyze_cmd.add_argument("--openai-api-key", default=None)
    analyze_cmd.add_argument(
        "--asr-model",
        default=None,
        help="Local ASR model size/name (tiny/base/small/medium) when offline",
    )

    render_cmd = subparsers.add_parser("render", help="Render a single clip to 9:16 MP4")
    render_cmd.add_argument("--source", required=True, help="Source video file")
    render_cmd.add_argument("--clip-id", default="clip_01")
    render_cmd.add_argument("--clip-json", required=True, help="JSON with clip bounds/metadata")
    render_cmd.add_argument("--transcript-json", required=True, help="JSON transcript file")
    render_cmd.add_argument("--output-dir", required=True)

    rerender_cmd = subparsers.add_parser("rerender", help="Re-render one clip with edited caption text")
    rerender_cmd.add_argument("--source", required=True)
    rerender_cmd.add_argument("--clip-id", required=True)
    rerender_cmd.add_argument("--clip-json", required=True)
    rerender_cmd.add_argument("--caption-text", required=True)
    rerender_cmd.add_argument("--output-dir", required=True)

    zip_cmd = subparsers.add_parser("zip-clips", help="Bundle rendered MP4 clips into a ZIP archive")
    zip_cmd.add_argument("--dest-zip", required=True)
    zip_cmd.add_argument("files", nargs="+")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "ingest":
            work_dir = (
                Path(args.work_dir) if args.work_dir else Path(tempfile.mkdtemp(prefix="lamha_"))
            )
            result = ingest_source(
                args.source,
                source_kind=args.source_kind,
                plan=args.plan,
                work_dir=work_dir,
                on_progress=_progress_cb,
            )
            _emit_json_line({"event": "result", "data": result.to_dict()})
            return 0

        if args.command == "transcribe":
            work_dir = (
                Path(args.work_dir) if args.work_dir else Path(tempfile.mkdtemp(prefix="lamha_"))
            )
            secret = _resolve_hmac_secret(args.hmac_secret)
            client = ProxyClient(
                ProxyConfig(
                    base_url=args.proxy_url,
                    hmac_secret=secret,
                    license_id=args.license_id or "unset-license",
                )
            )
            transcript = transcribe_wav(
                Path(args.wav),
                dialect=args.dialect,
                work_dir=work_dir,
                client=client,
                chunk_duration_sec=args.chunk_sec,
                overlap_sec=args.overlap_sec,
                on_progress=_progress_cb,
            )
            _emit_json_line({"event": "result", "data": transcript.to_dict()})
            return 0

        if args.command == "select-clips":
            raw = json.loads(Path(args.transcript_json).read_text(encoding="utf-8"))
            words = [
                WordTimestamp(
                    word=w["word"],
                    start=float(w["start"]),
                    end=float(w["end"]),
                    confidence=float(w.get("confidence", 1.0)),
                )
                for w in raw["words"]
            ]
            dialect: DialectId = raw["dialect"]
            transcript = TranscriptResult(
                dialect=dialect,
                duration_sec=float(raw["duration_sec"]),
                text=str(raw["text"]),
                words=words,
            )
            secret = _resolve_hmac_secret(args.hmac_secret)
            client = ProxyClient(
                ProxyConfig(
                    base_url=args.proxy_url,
                    hmac_secret=secret,
                    license_id=args.license_id or "unset-license",
                )
            )
            clips = select_clips(transcript, client=client, on_progress=_progress_cb)
            _emit_json_line({"event": "result", "data": {"clips": [c.to_dict() for c in clips]}})
            return 0

        if args.command == "analyze":
            work_dir = (
                Path(args.work_dir) if args.work_dir else Path(tempfile.mkdtemp(prefix="lamha_"))
            )
            use_offline = bool(args.local_offline or args.proxy_url == "local://offline")
            # Read the key from the environment, then drop it before spawning
            # ffmpeg/yt-dlp so it is not inherited by child processes.
            env_key = os.environ.pop("LAMHA_OPENAI_API_KEY", None)
            openai_api_key = _validate_openai_key(args.openai_api_key or env_key)
            if use_offline and not openai_api_key and not local_asr_available():
                # Fail before downloading/probing the source: no fake captions.
                raise missing_engine_error()
            ingest_res = ingest_source(
                args.source,
                source_kind=args.source_kind,
                plan=args.plan,
                work_dir=work_dir,
                on_progress=_progress_cb,
            )
            if openai_api_key:
                transcript = transcribe_wav_direct(
                    Path(ingest_res.audio_wav_path),
                    api_key=openai_api_key,
                    dialect=args.dialect,
                    work_dir=work_dir,
                    on_progress=_progress_cb,
                    chunk_duration_sec=args.chunk_sec,
                    overlap_sec=args.overlap_sec,
                )
                clips_dicts = select_clips_direct(
                    transcript,
                    api_key=openai_api_key,
                    on_progress=_progress_cb,
                )
                clips = [
                    ClipCandidate(
                        start=float(d["start"]),
                        end=float(d["end"]),
                        title=str(d["title"]),
                        hook=str(d["hook"]),
                        score=float(d["score"]),
                        reason=str(d["reason"]),
                    )
                    for d in clips_dicts
                ]
            elif use_offline:
                transcript = transcribe_wav_offline(
                    Path(ingest_res.audio_wav_path),
                    dialect=args.dialect,
                    model_size=args.asr_model,
                    on_progress=_progress_cb,
                )
                clips = select_clips_offline(transcript, on_progress=_progress_cb)
            else:
                secret = _resolve_hmac_secret(args.hmac_secret)
                client = ProxyClient(
                    ProxyConfig(
                        base_url=args.proxy_url,
                        hmac_secret=secret,
                        license_id=args.license_id or "unset-license",
                        plan=args.plan,
                    )
                )
                transcript = transcribe_wav(
                    Path(ingest_res.audio_wav_path),
                    dialect=args.dialect,
                    work_dir=work_dir,
                    client=client,
                    chunk_duration_sec=args.chunk_sec,
                    overlap_sec=args.overlap_sec,
                    on_progress=_progress_cb,
                )
                clips = select_clips(transcript, client=client, on_progress=_progress_cb)
            _emit_json_line(
                {
                    "event": "result",
                    "data": {
                        "ingest": ingest_res.to_dict(),
                        "transcript": transcript.to_dict(),
                        "clips": [c.to_dict() for c in clips],
                    },
                }
            )
            return 0

        if args.command == "render":
            clip_data = json.loads(Path(args.clip_json).read_text(encoding="utf-8-sig"))
            transcript_data = json.loads(Path(args.transcript_json).read_text(encoding="utf-8-sig"))
            clip = ClipCandidate(
                start=float(clip_data["start"]),
                end=float(clip_data["end"]),
                title=str(clip_data["title"]),
                hook=str(clip_data["hook"]),
                score=float(clip_data["score"]),
                reason=str(clip_data["reason"]),
            )
            words = [
                WordTimestamp(
                    word=w["word"],
                    start=float(w["start"]),
                    end=float(w["end"]),
                    confidence=float(w.get("confidence", 1.0)),
                )
                for w in transcript_data["words"]
            ]
            transcript = TranscriptResult(
                dialect=transcript_data["dialect"],
                duration_sec=float(transcript_data["duration_sec"]),
                text=str(transcript_data["text"]),
                words=words,
            )
            result = render_clip(
                clip_id=args.clip_id,
                source_path=Path(args.source),
                clip=clip,
                transcript=transcript,
                output_dir=Path(args.output_dir),
                on_progress=_progress_cb,
            )
            _emit_json_line({"event": "result", "data": result.to_dict()})
            return 0

        if args.command == "rerender":
            clip_data = json.loads(Path(args.clip_json).read_text(encoding="utf-8-sig"))
            clip = ClipCandidate(
                start=float(clip_data["start"]),
                end=float(clip_data["end"]),
                title=str(clip_data["title"]),
                hook=str(clip_data["hook"]),
                score=float(clip_data["score"]),
                reason=str(clip_data["reason"]),
            )
            result = rerender_clip_with_new_caption(
                clip_id=args.clip_id,
                source_path=Path(args.source),
                clip=clip,
                new_caption_text=args.caption_text,
                output_dir=Path(args.output_dir),
            )
            _emit_json_line({"event": "result", "data": result.to_dict()})
            return 0

        if args.command == "zip-clips":
            import zipfile

            dest = Path(args.dest_zip)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                for raw_file in args.files:
                    fp = Path(raw_file)
                    if fp.is_file():
                        zf.write(fp, arcname=fp.name)
            _emit_json_line({"event": "result", "data": {"zip_path": str(dest)}})
            return 0
    except PipelineError as exc:
        _emit_json_line({"event": "error", "error": exc.to_dict()})
        return 1
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # never leave the UI with a bare traceback
        error = PipelineError(
            code="INTERNAL_ERROR",
            message_en=f"Unexpected engine error: {exc}",
            message_ar="حدث خطأ غير متوقع داخل محرك المعالجة.",
            message_fr=f"Erreur interne inattendue : {exc}",
            details={"type": type(exc).__name__},
        )
        _emit_json_line({"event": "error", "error": error.to_dict()})
        return 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
