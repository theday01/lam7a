"""Phase 3 tests: ASS generation, 9:16 render, and caption re-render."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from lamha_engine.binaries import resolve_binaries, run_command_array
from lamha_engine.captions import build_ass_subtitles, _shape_arabic, _has_arabic
from lamha_engine.models import ClipCandidate, PipelineError, TranscriptResult, WordTimestamp
from lamha_engine.renderer import render_clip, rerender_clip_with_new_caption


DARIJA_WORDS = [
    WordTimestamp("بدا", 1.0, 1.4),
    WordTimestamp("البودكاست.", 1.5, 2.1),
    WordTimestamp("واش", 3.1, 3.4),
    WordTimestamp("كاين", 3.5, 3.9),
    WordTimestamp("وقت", 4.0, 4.3),
    WordTimestamp("مزيان؟", 4.4, 5.2),
    WordTimestamp("TikTok", 6.0, 6.5),
    WordTimestamp("و", 6.6, 6.7),
    WordTimestamp("Reels", 6.8, 7.3),
    WordTimestamp("ف", 7.4, 7.5),
    WordTimestamp("2026.", 7.6, 8.1),
]

DARIJA_CLIP = ClipCandidate(
    start=1.0, end=25.0,
    title="بداية البودكاست",
    hook="بدا البودكاست.",
    score=90.0,
    reason="Strong opening.",
)


class TestASSGeneration(unittest.TestCase):
    def test_ass_file_created_with_events(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "clip.ass"
            ass = build_ass_subtitles(
                DARIJA_WORDS, clip_start=1.0, clip_end=25.0, output_path=out
            )
            self.assertTrue(ass.path.is_file())
            content = out.read_text(encoding="utf-8-sig")
            self.assertIn("[Events]", content)
            self.assertIn("Dialogue:", content)
            self.assertGreater(ass.event_count, 0)

    def test_arabic_shaping_applied_to_arabic_tokens(self) -> None:
        # Shaped output must differ (joined forms) or be the same if single char
        shaped = _shape_arabic("بدا")
        self.assertIsInstance(shaped, str)
        self.assertGreater(len(shaped), 0)
        self.assertTrue(_has_arabic("بدا"))
        self.assertFalse(_has_arabic("TikTok2026"))

    def test_mixed_arabic_latin_tokens_handled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "mixed.ass"
            ass = build_ass_subtitles(
                DARIJA_WORDS, clip_start=1.0, clip_end=25.0, output_path=out
            )
            content = out.read_text(encoding="utf-8-sig")
            # Latin tokens must appear verbatim
            self.assertIn("TikTok", content)
            self.assertIn("Reels", content)
            self.assertIn("2026", content)

    def test_highlight_color_tag_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "highlight.ass"
            build_ass_subtitles(
                DARIJA_WORDS, clip_start=1.0, clip_end=25.0, output_path=out
            )
            content = out.read_text(encoding="utf-8-sig")
            # ASS color is stored as BGR: amber #FBB924 → &H00249BFB
            self.assertIn("&H00249BFB", content)

    def test_invalid_clip_bounds_raise(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PipelineError) as ctx:
                build_ass_subtitles(
                    DARIJA_WORDS, clip_start=10.0, clip_end=5.0,
                    output_path=Path(tmp) / "bad.ass"
                )
            self.assertEqual(ctx.exception.code, "INVALID_CLIP_BOUNDS")


class TestRenderPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.binaries = resolve_binaries()

    def _make_video(self, path: Path, duration: int = 30, w: int = 1920, h: int = 1080) -> None:
        run_command_array(
            [
                self.binaries.ffmpeg, "-y",
                "-f", "lavfi", "-i", f"testsrc=size={w}x{h}:rate=25:duration={duration}",
                "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=44100:duration={duration}",
                "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "128k", str(path),
            ],
            timeout_sec=60, error_code="TEST_SETUP_FAILED",
        )

    def _probe_video(self, path: Path) -> dict:
        result = run_command_array(
            [self.binaries.ffprobe, "-v", "error", "-print_format", "json",
             "-show_format", "-show_streams", str(path)],
            timeout_sec=20, error_code="FFPROBE_FAILED",
        )
        return json.loads(result.stdout)

    def test_render_produces_916_mp4_with_audio(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            source = tmp_dir / "podcast.mp4"
            self._make_video(source, duration=30, w=1920, h=1080)

            transcript = TranscriptResult(
                dialect="darija",
                duration_sec=30.0,
                text="بدا البودكاست. واش كاين وقت مزيان؟",
                words=DARIJA_WORDS,
            )
            result = render_clip(
                clip_id="clip_01",
                source_path=source,
                clip=DARIJA_CLIP,
                transcript=transcript,
                output_dir=tmp_dir / "out",
                binaries=self.binaries,
                src_width=1920,
                src_height=1080,
            )

            self.assertTrue(result.output_path.is_file())
            info = self._probe_video(result.output_path)
            streams = {s["codec_type"]: s for s in info["streams"]}

            # Must be exactly 1080×1920 (9:16)
            v = streams["video"]
            self.assertEqual(int(v["width"]), 1080)
            self.assertEqual(int(v["height"]), 1920)
            self.assertEqual(v["codec_name"], "h264")

            # Must have audio
            self.assertIn("audio", streams)
            self.assertEqual(streams["audio"]["codec_name"], "aac")

            # Duration within 1s of requested (24s clip)
            self.assertAlmostEqual(result.duration_sec, 24.0, delta=1.5)

            # ASS file created alongside
            self.assertTrue(result.ass_path.is_file())
            self.assertGreater(result.file_size_bytes, 10_000)

    def test_render_portrait_source_still_916(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            source = tmp_dir / "portrait.mp4"
            self._make_video(source, duration=25, w=720, h=1280)
            transcript = TranscriptResult(
                dialect="darija", duration_sec=25.0,
                text="اختبار", words=[WordTimestamp("اختبار", 1.0, 2.0)],
            )
            clip = ClipCandidate(start=0.5, end=20.5, title="T", hook="H", score=80, reason="R")
            result = render_clip(
                clip_id="clip_portrait",
                source_path=source, clip=clip,
                transcript=transcript,
                output_dir=tmp_dir / "out",
                binaries=self.binaries,
                src_width=720, src_height=1280,
            )
            info = self._probe_video(result.output_path)
            v = {s["codec_type"]: s for s in info["streams"]}["video"]
            self.assertEqual(int(v["width"]), 1080)
            self.assertEqual(int(v["height"]), 1920)

    def test_rerender_with_edited_caption(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            source = tmp_dir / "podcast.mp4"
            self._make_video(source, duration=30)

            new_text = "النص المصحح بعد التعديل"
            clip = ClipCandidate(start=1.0, end=22.0, title="T", hook="H", score=85, reason="R")
            result = rerender_clip_with_new_caption(
                clip_id="clip_edit",
                source_path=source, clip=clip,
                new_caption_text=new_text,
                output_dir=tmp_dir / "rerender",
                binaries=self.binaries,
                src_width=1920, src_height=1080,
            )
            self.assertTrue(result.output_path.is_file())
            ass_content = result.ass_path.read_text(encoding="utf-8-sig")
            # Edited words must appear in ASS
            for word in new_text.split():
                from lamha_engine.captions import _shape_arabic, _has_arabic
                display = _shape_arabic(word) if _has_arabic(word) else word
                self.assertIn(display, ass_content)
