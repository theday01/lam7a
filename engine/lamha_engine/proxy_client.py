"""HMAC-signed HTTP client for communicating with the Lamha backend proxy."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from .models import PipelineError, PlanTier


@dataclass(frozen=True)
class ProxyConfig:
    base_url: str
    hmac_secret: str
    license_id: str = "dev-free-license"
    hardware_id: str = "dev-hardware-id"
    plan: PlanTier = "free"
    timeout_sec: float = 60.0


def compute_request_signature(
    *,
    secret: str,
    timestamp: str,
    nonce: str,
    method: str,
    path: str,
    body_bytes: bytes,
) -> str:
    """Compute canonical HMAC-SHA256 signature for proxy requests."""
    body_hash = hashlib.sha256(body_bytes).hexdigest()
    canonical = f"{timestamp}\n{nonce}\n{method.upper()}\n{path}\n{body_hash}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), canonical, hashlib.sha256).hexdigest()


class ProxyClient:
    """HTTP client for /transcribe and /select-clips with HMAC signing."""

    def __init__(self, config: ProxyConfig) -> None:
        self.config = config
        self._base = config.base_url.rstrip("/")

    def _signed_headers(
        self,
        *,
        method: str,
        path: str,
        body_bytes: bytes,
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, str]:
        ts = str(int(time.time()))
        nonce = secrets.token_hex(16)
        sig = compute_request_signature(
            secret=self.config.hmac_secret,
            timestamp=ts,
            nonce=nonce,
            method=method,
            path=path,
            body_bytes=body_bytes,
        )
        headers = {
            "X-Lamha-Timestamp": ts,
            "X-Lamha-Nonce": nonce,
            "X-Lamha-Signature": sig,
            "X-Lamha-License-Id": self.config.license_id,
            "X-Lamha-Hardware-Id": self.config.hardware_id,
            "X-Lamha-Plan": self.config.plan,
        }
        if extra_headers:
            headers.update(extra_headers)
        return headers

    def post_transcribe_chunk(
        self,
        *,
        wav_path: Path,
        dialect: str,
        chunk_index: int,
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Upload one audio chunk to POST /transcribe."""
        audio_bytes = wav_path.read_bytes()
        path = "/transcribe"
        headers = self._signed_headers(
            method="POST",
            path=path,
            body_bytes=hashlib.sha256(audio_bytes).digest(),
            extra_headers=extra_headers,
        )
        try:
            with httpx.Client(timeout=self.config.timeout_sec) as client:
                resp = client.post(
                    f"{self._base}{path}",
                    headers=headers,
                    data={"dialect": dialect, "chunk_index": str(chunk_index)},
                    files={"audio": (wav_path.name, audio_bytes, "audio/wav")},
                )
        except httpx.HTTPError as exc:
            raise PipelineError(
                code="PROXY_UNREACHABLE",
                message_en=f"Transcription proxy request failed: {exc}",
                message_ar="تعذر الاتصال بخدمة التفريغ النصي.",
                message_fr=f"Échec de connexion au service de transcription : {exc}",
            ) from exc

        return self._parse_json_response(resp, "TRANSCRIBE_FAILED")

    def post_select_clips(
        self,
        *,
        payload: dict[str, Any],
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Send transcript payload to POST /select-clips."""
        body_bytes = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        path = "/select-clips"
        headers = self._signed_headers(
            method="POST",
            path=path,
            body_bytes=body_bytes,
            extra_headers={"Content-Type": "application/json", **(extra_headers or {})},
        )
        try:
            with httpx.Client(timeout=self.config.timeout_sec) as client:
                resp = client.post(
                    f"{self._base}{path}",
                    headers=headers,
                    content=body_bytes,
                )
        except httpx.HTTPError as exc:
            raise PipelineError(
                code="PROXY_UNREACHABLE",
                message_en=f"Clip selection proxy request failed: {exc}",
                message_ar="تعذر الاتصال بخدمة اختيار المقاطع.",
                message_fr=f"Échec de connexion au service de sélection : {exc}",
            ) from exc

        return self._parse_json_response(resp, "SELECT_CLIPS_FAILED")

    @staticmethod
    def _parse_json_response(resp: httpx.Response, error_code: str) -> dict[str, Any]:
        if resp.status_code >= 400:
            detail: str = resp.text[:300]
            try:
                err_json = resp.json()
                server_code = err_json.get("code") or error_code
                detail = err_json.get("message") or detail
            except ValueError:
                server_code = error_code
            raise PipelineError(
                code=str(server_code),
                message_en=f"Proxy returned HTTP {resp.status_code}: {detail}",
                message_ar="رفض الخادم الطلب أو تعذرت معالجته.",
                message_fr=f"Le proxy a renvoyé HTTP {resp.status_code} : {detail}",
                details={"status_code": resp.status_code, "body": detail},
            )

        try:
            data = resp.json()
        except ValueError as exc:
            raise PipelineError(
                code="MALFORMED_PROXY_RESPONSE",
                message_en="Proxy returned invalid JSON.",
                message_ar="أعاد الخادم استجابة غير صالحة.",
                message_fr="Le proxy a renvoyé un JSON invalide.",
            ) from exc

        if not isinstance(data, dict):
            raise PipelineError(
                code="MALFORMED_PROXY_RESPONSE",
                message_en="Proxy JSON root must be an object.",
                message_ar="تنسيق استجابة الخادم غير صالح.",
                message_fr="La réponse JSON du proxy doit être un objet.",
            )
        return data
