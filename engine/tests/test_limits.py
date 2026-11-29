from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from lamha_engine.limits import (
    enforce_limits,
    validate_local_file_path,
    validate_youtube_url,
)
from lamha_engine.models import PLAN_LIMITS, PipelineError


class TestLimits(unittest.TestCase):
    def test_validate_local_file_rejects_missing_and_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.mp4"
            with self.assertRaises(PipelineError) as ctx:
                validate_local_file_path(str(missing))
            self.assertEqual(ctx.exception.code, "FILE_NOT_FOUND")

            empty = Path(tmp) / "empty.mp4"
            empty.write_bytes(b"")
            with self.assertRaises(PipelineError) as ctx2:
                validate_local_file_path(str(empty))
            self.assertEqual(ctx2.exception.code, "EMPTY_FILE")

            bad_ext = Path(tmp) / "script.exe"
            bad_ext.write_bytes(b"123")
            with self.assertRaises(PipelineError) as ctx3:
                validate_local_file_path(str(bad_ext))
            self.assertEqual(ctx3.exception.code, "UNSUPPORTED_FORMAT")

            valid = Path(tmp) / "podcast.mp4"
            valid.write_bytes(b"dummy")
            self.assertEqual(validate_local_file_path(str(valid)), valid.resolve())

    def test_validate_youtube_url_allowlist(self) -> None:
        self.assertEqual(
            validate_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        )
        self.assertEqual(
            validate_youtube_url("https://youtu.be/dQw4w9WgXcQ"),
            "https://youtu.be/dQw4w9WgXcQ",
        )
        self.assertEqual(
            validate_youtube_url("https://m.youtube.com/shorts/abcdefghijk"),
            "https://m.youtube.com/shorts/abcdefghijk",
        )

        for bad in [
            "http://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://127.0.0.1/watch?v=dQw4w9WgXcQ",
            "https://evil.example.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/channel/UC123",
            "file:///C:/test.mp4",
        ]:
            with self.assertRaises(PipelineError):
                validate_youtube_url(bad)

    def test_enforce_free_limits_mentions_7_minutes(self) -> None:
        free = PLAN_LIMITS["free"]
        enforce_limits("free", duration_sec=free.max_duration_sec, size_bytes=free.max_size_bytes)

        with self.assertRaises(PipelineError) as dur_err:
            enforce_limits("free", duration_sec=421, size_bytes=1024)
        self.assertEqual(dur_err.exception.code, "OVER_DURATION_LIMIT")
        self.assertIn("7 دقائق", dur_err.exception.message_ar)
        self.assertIn("7 minutes", dur_err.exception.message_en)
        self.assertIn("7 minutes", dur_err.exception.message_fr)

        with self.assertRaises(PipelineError) as size_err:
            enforce_limits("free", duration_sec=60, size_bytes=free.max_size_bytes + 1)
        self.assertEqual(size_err.exception.code, "OVER_SIZE_LIMIT")
        self.assertIn("7 دقائق", size_err.exception.message_ar)

    def test_enforce_full_limits(self) -> None:
        full = PLAN_LIMITS["full"]
        enforce_limits("full", duration_sec=full.max_duration_sec, size_bytes=full.max_size_bytes)

        with self.assertRaises(PipelineError) as dur_err:
            enforce_limits("full", duration_sec=full.max_duration_sec + 1, size_bytes=1024)
        self.assertEqual(dur_err.exception.code, "OVER_DURATION_LIMIT")

        with self.assertRaises(PipelineError) as size_err:
            enforce_limits("full", duration_sec=120, size_bytes=full.max_size_bytes + 1)
        self.assertEqual(size_err.exception.code, "OVER_SIZE_LIMIT")
