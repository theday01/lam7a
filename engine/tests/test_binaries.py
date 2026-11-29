from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lamha_engine.binaries import compute_sha256, run_command_array, verify_manifest_checksum
from lamha_engine.models import PipelineError


class TestBinaries(unittest.TestCase):
    def test_manifest_checksum_verification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bin_path = Path(tmp) / "ffmpeg.exe"
            bin_path.write_bytes(b"pinned-binary-bytes")
            digest = compute_sha256(bin_path)

            manifest_path = Path(tmp) / "manifest.json"
            manifest_path.write_text(
                json.dumps({"sha256": {"ffmpeg.exe": digest}}),
                encoding="utf-8",
            )
            verify_manifest_checksum(bin_path, manifest_path)

            manifest_path.write_text(
                json.dumps({"sha256": {"ffmpeg.exe": "0" * 64}}),
                encoding="utf-8",
            )
            with self.assertRaises(PipelineError) as ctx:
                verify_manifest_checksum(bin_path, manifest_path)
            self.assertEqual(ctx.exception.code, "BINARY_INTEGRITY_ERROR")

    def test_run_command_array_enforces_shell_false_and_timeout(self) -> None:
        with patch("lamha_engine.binaries.subprocess.run") as mock_run:
            mock_run.side_effect = subprocess.TimeoutExpired(cmd=["ffprobe"], timeout=5)
            with self.assertRaises(PipelineError) as ctx:
                run_command_array(["ffprobe", "-version"], timeout_sec=5, error_code="FFPROBE_FAILED")
            self.assertEqual(ctx.exception.code, "SUBPROCESS_TIMEOUT")
            self.assertFalse(mock_run.call_args.kwargs["shell"])
