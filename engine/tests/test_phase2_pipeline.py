from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from lamha_engine.binaries import resolve_binaries, run_command_array
from lamha_engine.cli import main as cli_main
from lamha_engine.clip_selector import select_clips, validate_and_snap_clips
from lamha_engine.models import PipelineError, TranscriptResult, WordTimestamp
from lamha_engine.proxy_client import ProxyClient, ProxyConfig
from lamha_engine.transcribe import transcribe_wav
from mock_proxy_test_helper import DEFAULT_MOCK_SECRET, MockProxyServer


class TestPhase2Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.binaries = resolve_binaries()

    def _create_wav(self, path: Path, duration_sec: int) -> None:
        run_command_array(
            [
                self.binaries.ffmpeg,
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency=440:sample_rate=16000:duration={duration_sec}",
                "-ac",
                "1",
                "-ar",
                "16000",
                "-c:a",
                "pcm_s16le",
                str(path),
            ],
            timeout_sec=30,
            error_code="TEST_SETUP_FAILED",
        )

    def _create_mp4(self, path: Path, duration_sec: int) -> None:
        run_command_array(
            [
                self.binaries.ffmpeg,
                "-y",
                "-f",
                "lavfi",
                "-i",
                f"testsrc=size=320x240:rate=15:duration={duration_sec}",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency=440:sample_rate=44100:duration={duration_sec}",
                "-c:v",
                "libx264",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                str(path),
            ],
            timeout_sec=45,
            error_code="TEST_SETUP_FAILED",
        )

    def test_chunked_transcription_merges_overlapping_timestamps_monotonically(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            wav_path = tmp_dir / "long_audio.wav"
            self._create_wav(wav_path, duration_sec=25)

            with MockProxyServer(hmac_secret=DEFAULT_MOCK_SECRET) as server:
                client = ProxyClient(
                    ProxyConfig(base_url=server.base_url, hmac_secret=DEFAULT_MOCK_SECRET)
                )
                transcript = transcribe_wav(
                    wav_path,
                    dialect="darija",
                    work_dir=tmp_dir / "work",
                    client=client,
                    chunk_duration_sec=10.0,
                    overlap_sec=2.0,
                )

            self.assertEqual(transcript.dialect, "darija")
            self.assertGreater(len(transcript.words), 20)
            for i in range(len(transcript.words) - 1):
                cur = transcript.words[i]
                nxt = transcript.words[i + 1]
                self.assertLessEqual(cur.start, cur.end)
                self.assertLessEqual(cur.end, nxt.start)

    def test_clip_validation_snaps_to_sentence_boundaries_and_rejects_overlaps(self) -> None:
        words = [
            WordTimestamp("بدا", 1.0, 1.4),
            WordTimestamp("البودكاست.", 1.5, 2.0),
            WordTimestamp("نكمل", 2.8, 3.2),
            WordTimestamp("نهاية.", 24.5, 25.2),
            WordTimestamp("جملة", 26.5, 27.0),
        ]
        clips = validate_and_snap_clips(
            [
                {
                    "start": 2.4,
                    "end": 25.9,
                    "title": "عنوان",
                    "hook": "خطاف",
                    "score": 90,
                    "reason": "سبب",
                }
            ],
            words=words,
            total_duration=60.0,
        )
        self.assertEqual(len(clips), 1)
        # Snaps start to pause midpoint (2.4) and end to silence midpoint after "نهاية." (25.85)
        self.assertEqual(clips[0].start, 2.4)
        self.assertEqual(clips[0].end, 25.85)

        with self.assertRaises(PipelineError) as ctx:
            validate_and_snap_clips(
                [
                    {"start": 1.0, "end": 25.0, "title": "A", "hook": "H", "score": 80, "reason": "R"},
                    {"start": 20.0, "end": 45.0, "title": "B", "hook": "H", "score": 85, "reason": "R"},
                ],
                words=words,
                total_duration=60.0,
            )
        self.assertEqual(ctx.exception.code, "OVERLAPPING_CLIPS")

    def test_select_clips_retries_on_malformed_json(self) -> None:
        transcript = TranscriptResult(
            dialect="darija",
            duration_sec=75.0,
            text="كلام تجريبي.",
            words=[WordTimestamp("كلام", 1.0, 1.5), WordTimestamp("تجريبي.", 24.0, 25.0)],
        )
        with MockProxyServer(hmac_secret=DEFAULT_MOCK_SECRET) as server:
            client = ProxyClient(
                ProxyConfig(base_url=server.base_url, hmac_secret=DEFAULT_MOCK_SECRET)
            )
            # Succeeds on 2nd attempt when server returns malformed JSON once
            clips = select_clips(
                transcript,
                client=client,
                max_retries=2,
                extra_headers={"X-Mock-Malformed": "once"},
            )
            self.assertGreaterEqual(len(clips), 1)

            # Fails after retries exhaust when server always returns malformed JSON
            with self.assertRaises(PipelineError) as ctx:
                select_clips(
                    transcript,
                    client=client,
                    max_retries=1,
                    extra_headers={"X-Mock-Malformed": "always"},
                )
            self.assertEqual(ctx.exception.code, "MALFORMED_CLIPS_JSON")

    def test_hmac_invalid_secret_rejected(self) -> None:
        transcript = TranscriptResult(
            dialect="darija",
            duration_sec=30.0,
            text="اختبار",
            words=[WordTimestamp("اختبار", 1.0, 1.5)],
        )
        with MockProxyServer(hmac_secret=DEFAULT_MOCK_SECRET) as server:
            bad_client = ProxyClient(ProxyConfig(base_url=server.base_url, hmac_secret="wrong-secret"))
            with self.assertRaises(PipelineError) as ctx:
                select_clips(transcript, client=bad_client, max_retries=0)
            self.assertEqual(ctx.exception.code, "INVALID_SIGNATURE")

    def test_cli_analyze_end_to_end_with_mock_proxy(self) -> None:
        import io
        from contextlib import redirect_stdout

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            video_path = tmp_dir / "episode_70s.mp4"
            self._create_mp4(video_path, duration_sec=70)

            with MockProxyServer(hmac_secret=DEFAULT_MOCK_SECRET) as server:
                buf = io.StringIO()
                with redirect_stdout(buf):
                    code = cli_main(
                        [
                            "analyze",
                            "--source",
                            str(video_path),
                            "--source-kind",
                            "file",
                            "--plan",
                            "free",
                            "--dialect",
                            "darija",
                            "--proxy-url",
                            server.base_url,
                            "--hmac-secret",
                            DEFAULT_MOCK_SECRET,
                            "--work-dir",
                            str(tmp_dir / "work"),
                            "--chunk-sec",
                            "35",
                            "--overlap-sec",
                            "3",
                        ]
                    )
                self.assertEqual(code, 0)
                events = [json.loads(line) for line in buf.getvalue().strip().splitlines()]
                self.assertEqual(events[-1]["event"], "result")
                data = events[-1]["data"]
                self.assertGreater(len(data["transcript"]["words"]), 30)
                self.assertGreaterEqual(len(data["clips"]), 2)

    def test_darija_eval_script_fixture_and_mock(self) -> None:
        import subprocess
        import sys

        engine_dir = Path(__file__).resolve().parent.parent
        eval_script = engine_dir / "scripts" / "eval_darija.py"
        res_fixture = subprocess.run(
            [sys.executable, str(eval_script), "--mode", "fixture"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res_fixture.returncode, 0, res_fixture.stderr)
        parsed = json.loads(res_fixture.stdout)
        self.assertEqual(parsed["avg_wer"], 0.0)

        with MockProxyServer(hmac_secret=DEFAULT_MOCK_SECRET) as server:
            res_mock = subprocess.run(
                [
                    sys.executable,
                    str(eval_script),
                    "--mode",
                    "proxy",
                    "--proxy-url",
                    server.base_url,
                    "--hmac-secret",
                    DEFAULT_MOCK_SECRET,
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(res_mock.returncode, 0, res_mock.stderr)
            mock_report = json.loads(res_mock.stdout)
            self.assertTrue(mock_report["timestamps_monotonic"])
            self.assertTrue(mock_report["clips_non_overlapping"])
            self.assertGreaterEqual(mock_report["clip_count"], 2)
