from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lamha_engine.binaries import resolve_binaries, run_command_array
from lamha_engine.cli import main as cli_main
from lamha_engine.ingest import download_youtube_video, ingest_source, probe_media
from lamha_engine.models import PipelineError


class TestIngestIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.binaries = resolve_binaries()

    def _create_sample_mp4(self, out_path: Path, *, with_audio: bool, duration_sec: int = 3) -> None:
        args = [
            self.binaries.ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=size=320x240:rate=24:duration={duration_sec}",
        ]
        if with_audio:
            args.extend(
                [
                    "-f",
                    "lavfi",
                    "-i",
                    f"sine=frequency=440:sample_rate=44100:duration={duration_sec}",
                    "-c:a",
                    "aac",
                ]
            )
        else:
            args.append("-an")
        args.extend(["-c:v", "libx264", "-pix_fmt", "yuv420p", str(out_path)])
        run_command_array(args, timeout_sec=30, error_code="TEST_SETUP_FAILED")

    def test_ingest_local_mp4_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            video_path = tmp_dir / "sample_podcast.mp4"
            work_dir = tmp_dir / "work"
            self._create_sample_mp4(video_path, with_audio=True, duration_sec=3)

            events: list[tuple[str, int, str]] = []
            result = ingest_source(
                str(video_path),
                source_kind="file",
                plan="free",
                work_dir=work_dir,
                binaries=self.binaries,
                on_progress=lambda stage, pct, detail: events.append((stage, pct, detail)),
            )

            self.assertGreaterEqual(len(events), 3)
            self.assertEqual(events[-1][1], 100)
            self.assertTrue(result.media.has_audio)
            self.assertAlmostEqual(result.media.duration_sec, 3.0, delta=0.4)
            self.assertEqual(result.media.video_codec, "h264")
            self.assertEqual(result.media.audio_codec, "aac")

            wav_path = Path(result.audio_wav_path)
            self.assertTrue(wav_path.is_file())
            wav_probe = run_command_array(
                [
                    self.binaries.ffprobe,
                    "-v",
                    "error",
                    "-print_format",
                    "json",
                    "-show_streams",
                    str(wav_path),
                ],
                timeout_sec=15,
                error_code="FFPROBE_FAILED",
            )
            wav_info = json.loads(wav_probe.stdout)["streams"][0]
            self.assertEqual(wav_info["codec_name"], "pcm_s16le")
            self.assertEqual(int(wav_info["sample_rate"]), 16000)
            self.assertEqual(int(wav_info["channels"]), 1)

    def test_ingest_rejects_video_without_audio_stream(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            silent_video = tmp_dir / "silent.mp4"
            self._create_sample_mp4(silent_video, with_audio=False, duration_sec=2)

            with self.assertRaises(PipelineError) as ctx:
                probe_media(silent_video, self.binaries)
            self.assertEqual(ctx.exception.code, "MISSING_AUDIO_STREAM")

    def test_youtube_over_limit_rejected_before_download(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            mock_meta = json.dumps({"duration": 425, "filesize_approx": 12_000_000, "is_live": False})
            with patch("lamha_engine.ingest.run_command_array") as mock_cmd:
                mock_cmd.return_value = subprocess.CompletedProcess(
                    args=[],
                    returncode=0,
                    stdout=mock_meta,
                    stderr="",
                )
                with self.assertRaises(PipelineError) as ctx:
                    download_youtube_video(
                        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                        out_dir,
                        self.binaries,
                        "free",
                    )
                self.assertEqual(ctx.exception.code, "OVER_DURATION_LIMIT")
                # Must only invoke metadata probe, never the download command
                self.assertEqual(mock_cmd.call_count, 1)

    def test_cli_ingest_json_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            video_path = tmp_dir / "cli_sample.mp4"
            work_dir = tmp_dir / "cli_work"
            self._create_sample_mp4(video_path, with_audio=True, duration_sec=2)

            import io
            from contextlib import redirect_stdout

            buf = io.StringIO()
            with redirect_stdout(buf):
                exit_code = cli_main(
                    [
                        "ingest",
                        "--source",
                        str(video_path),
                        "--source-kind",
                        "file",
                        "--plan",
                        "free",
                        "--work-dir",
                        str(work_dir),
                    ]
                )
            self.assertEqual(exit_code, 0)
            lines = [json.loads(line) for line in buf.getvalue().strip().splitlines()]
            self.assertTrue(any(item["event"] == "progress" for item in lines))
            self.assertEqual(lines[-1]["event"], "result")
            self.assertTrue(Path(lines[-1]["data"]["audio_wav_path"]).is_file())
