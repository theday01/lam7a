"""Phase 2 local mocked backend proxy stub.

NOTE: This module is strictly a Phase 2 local test stub so the full pipeline
can be exercised before deploying the real Phase 5 PHP VPS proxy.
"""

from __future__ import annotations

import hashlib
import hmac
import io
import json
import threading
import time
import wave
from email.parser import BytesParser
from email.policy import default as email_default
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from lamha_engine.proxy_client import compute_request_signature

DEFAULT_MOCK_SECRET = "lamha-phase2-local-mock-secret"

DIALECT_SENTENCES: dict[str, list[list[str]]] = {
    "darija": [
        ["السلام", "عليكم", "فهاد", "الحلقة", "ديال", "البودكاست", "غادي", "نهضرو", "على", "صناعة", "المحتوى."],
        ["المشكل", "ماشي", "فالميكروفون", "أو", "الكاميرا", "ولكن", "فالاستمرارية", "كل", "أسبوع."],
        ["إلى", "ما", "شديتيش", "الانتباه", "فأول", "ثانيتين", "المشاهد", "كيدوز", "للفيديو", "الموالي."],
        ["ساعة", "وحدة", "فالسيمانة", "كافية", "باش", "تصاوب", "محتوى", "زوين", "على", "TikTok", "و", "Reels."],
        ["بدا", "بالتيليفون", "ديالك", "دابا", "ف", "2026", "وما", "تسناش", "الستوديو", "المثالي."],
        ["أحسن", "حلقة", "هي", "اللي", "كيخرج", "منها", "المستمع", "بفكرة", "وحدة", "يقدر", "يطبقها."],
    ],
    "msa": [
        ["مرحباً", "بكم", "في", "هذه", "الحلقة", "الجديدة", "حول", "تطوير", "المحتوى", "العربي."],
        ["النجاح", "في", "البودكاست", "يعتمد", "على", "وضوح", "الفكرة", "والاستمرارية", "الأسبوعية."],
        ["الثواني", "الأولى", "في", "المقطع", "العمودي", "تحدد", "نسبة", "المشاهدة", "والتفاعل."],
    ],
    "gulf": [
        ["حياكم", "الله", "في", "بودكاست", "اليوم", "نتكلم", "عن", "أهم", "أدوات", "المونتاج."],
        ["لا", "تنتظر", "المعدات", "الغالية", "ابدأ", "بالفكرة", "القوية", "والرسالة", "الواضحة."],
    ],
    "egyptian": [
        ["أهلاً", "بيكم", "في", "حلقة", "جديدة", "بنتكلم", "فيها", "عن", "سر", "نجاح", "البودكاست."],
        ["أهم", "حاجة", "إنك", "تخطف", "انتباه", "المشاهد", "من", "أول", "ثانية", "في", "الفيديو."],
    ],
    "levantine": [
        ["مرحبا", "فيكن", "بحلقة", "اليوم", "رح", "نحكي", "عن", "تجربة", "البودكاست", "بالعربي."],
        ["السر", "بالمقاطع", "القصيرة", "هو", "فكرة", "مباشرة", "وكابشن", "واضح", "وسريع."],
    ],
}


def _parse_multipart(content_type: str, body: bytes) -> tuple[dict[str, str], bytes | None]:
    raw_msg = (
        f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8") + body
    )
    msg = BytesParser(policy=email_default).parsebytes(raw_msg)
    fields: dict[str, str] = {}
    audio_bytes: bytes | None = None
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        payload = part.get_payload(decode=True)
        if not name or payload is None:
            continue
        if name == "audio":
            audio_bytes = payload
        else:
            fields[name] = payload.decode("utf-8", errors="replace")
    return fields, audio_bytes


def _generate_mock_words(duration_sec: float, dialect: str) -> list[dict[str, Any]]:
    bank = DIALECT_SENTENCES.get(dialect, DIALECT_SENTENCES["darija"])
    words: list[dict[str, Any]] = []
    # ~2.2 words per second with 0.45s pauses at sentence boundaries
    cursor = 0.25
    sentence_idx = 0
    while cursor < max(0.8, duration_sec - 0.4):
        sentence = bank[sentence_idx % len(bank)]
        for token in sentence:
            if cursor + 0.35 >= duration_sec:
                break
            start = round(cursor, 3)
            end = round(min(duration_sec - 0.05, cursor + 0.32), 3)
            words.append({"word": token, "start": start, "end": end, "confidence": 0.96})
            cursor = end + 0.08
        cursor += 0.45  # sentence pause >= 0.35s for boundary snapping
        sentence_idx += 1
    return words


def _generate_mock_clips(duration_sec: float, dialect: str) -> list[dict[str, Any]]:
    # Produce 5-10 clips when episode >= 140s; fewer if test audio is shorter
    if duration_sec < 20.0:
        return []
    slot_len = min(36.0, max(22.0, duration_sec / 6.0))
    gap = 4.0
    clips: list[dict[str, Any]] = []
    cursor = 1.0
    idx = 1
    while cursor + 20.0 <= duration_sec and len(clips) < 10:
        end = min(duration_sec, cursor + slot_len)
        if end - cursor < 20.0:
            break
        clips.append(
            {
                "start": round(cursor, 3),
                "end": round(end, 3),
                "title": f"لمحة #{idx} — خلاصة مركزة ({dialect})",
                "hook": "الفكرة الأساسية في هذه الفقرة تجذب انتباه المستمع من الثانية الأولى.",
                "score": max(75, 96 - (idx - 1) * 3),
                "reason": "Clear hook and complete thought ending on a sentence pause.",
            }
        )
        cursor = end + gap
        idx += 1
    return clips


class MockProxyState:
    def __init__(self, hmac_secret: str) -> None:
        self.hmac_secret = hmac_secret
        self.seen_nonces: set[str] = set()
        self.lock = threading.Lock()
        self.malformed_once_triggered = False


class MockProxyServer:
    """Context-managed local HTTP stub on 127.0.0.1 simulating Phase 5 VPS endpoints."""

    def __init__(self, host: str = "127.0.0.1", port: int = 0, hmac_secret: str = DEFAULT_MOCK_SECRET) -> None:
        self.state = MockProxyState(hmac_secret=hmac_secret)
        state = self.state

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return None

            def _send_json(self, status: int, payload: Any) -> None:
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _verify_hmac(self, body_for_sig: bytes) -> bool:
                ts = self.headers.get("X-Lamha-Timestamp", "")
                nonce = self.headers.get("X-Lamha-Nonce", "")
                sig = self.headers.get("X-Lamha-Signature", "")
                if not ts or not nonce or not sig:
                    self._send_json(401, {"code": "MISSING_AUTH", "message": "Missing HMAC headers"})
                    return False
                try:
                    ts_int = int(ts)
                except ValueError:
                    self._send_json(401, {"code": "INVALID_TIMESTAMP", "message": "Bad timestamp"})
                    return False
                if abs(int(time.time()) - ts_int) > 300:
                    self._send_json(401, {"code": "STALE_TIMESTAMP", "message": "Expired timestamp"})
                    return False
                with state.lock:
                    if nonce in state.seen_nonces:
                        self._send_json(401, {"code": "REPLAY_DETECTED", "message": "Nonce already used"})
                        return False
                    state.seen_nonces.add(nonce)

                expected = compute_request_signature(
                    secret=state.hmac_secret,
                    timestamp=ts,
                    nonce=nonce,
                    method="POST",
                    path=self.path,
                    body_bytes=body_for_sig,
                )
                if not hmac.compare_digest(expected, sig):
                    self._send_json(401, {"code": "INVALID_SIGNATURE", "message": "HMAC mismatch"})
                    return False
                return True

            def do_POST(self) -> None:
                content_len = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(content_len)

                if self.path == "/transcribe":
                    ctype = self.headers.get("Content-Type", "")
                    fields, audio_bytes = _parse_multipart(ctype, body)
                    if audio_bytes is None:
                        self._send_json(400, {"code": "MISSING_AUDIO", "message": "Missing audio file"})
                        return
                    audio_digest = hashlib.sha256(audio_bytes).digest()
                    if not self._verify_hmac(audio_digest):
                        return
                    with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
                        duration = wf.getnframes() / float(wf.getframerate())
                    dialect = fields.get("dialect", "darija")
                    words = _generate_mock_words(duration, dialect)
                    self._send_json(
                        200,
                        {
                            "dialect": dialect,
                            "duration_sec": round(duration, 3),
                            "words": words,
                        },
                    )
                    return

                if self.path == "/select-clips":
                    if not self._verify_hmac(body):
                        return
                    try:
                        payload = json.loads(body.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        self._send_json(400, {"code": "BAD_JSON", "message": "Invalid JSON body"})
                        return

                    malformed_mode = self.headers.get("X-Mock-Malformed", "")
                    if malformed_mode == "always":
                        self._send_json(200, {"raw_output": "{malformed json"})
                        return
                    if malformed_mode == "once" and int(payload.get("attempt", 1)) == 1:
                        self._send_json(200, {"raw_output": "{malformed json on first try"})
                        return

                    duration_sec = float(payload.get("duration_sec", 0.0))
                    dialect = str(payload.get("dialect", "darija"))
                    clips = _generate_mock_clips(duration_sec, dialect)
                    self._send_json(200, {"clips": clips})
                    return

                self._send_json(404, {"code": "NOT_FOUND", "message": "Unknown endpoint"})

        self._server = ThreadingHTTPServer((host, port), Handler)
        self.port = self._server.server_port
        self.base_url = f"http://{host}:{self.port}"
        self._thread: threading.Thread | None = None

    def start(self) -> MockProxyServer:
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def serve_forever(self) -> None:
        self._server.serve_forever()

    def __enter__(self) -> MockProxyServer:
        return self.start()

    def __exit__(self, *_args: Any) -> None:
        self.stop()
