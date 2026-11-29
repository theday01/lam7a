"""Core data models, plan limits, and structured errors for the Lamha pipeline."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Literal

PlanTier = Literal["free", "full"]
SourceKind = Literal["file", "youtube"]
DialectId = Literal["darija", "msa", "gulf", "egyptian", "levantine"]


@dataclass(frozen=True)
class PlanLimits:
    max_duration_sec: int
    max_size_bytes: int


PLAN_LIMITS: dict[PlanTier, PlanLimits] = {
    "free": PlanLimits(
        max_duration_sec=7 * 60,  # 420s
        max_size_bytes=500 * 1024 * 1024,  # 500 MiB
    ),
    "full": PlanLimits(
        max_duration_sec=120 * 60,  # 7200s
        max_size_bytes=2 * 1024 * 1024 * 1024,  # 2 GiB
    ),
}


@dataclass(frozen=True)
class MediaInfo:
    path: str
    source_kind: SourceKind
    size_bytes: int
    duration_sec: float
    video_codec: str | None
    audio_codec: str | None
    width: int | None
    height: int | None
    has_audio: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class IngestResult:
    media: MediaInfo
    audio_wav_path: str
    work_dir: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "media": self.media.to_dict(),
            "audio_wav_path": self.audio_wav_path,
            "work_dir": self.work_dir,
        }


@dataclass(frozen=True)
class WordTimestamp:
    word: str
    start: float
    end: float
    confidence: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TranscriptResult:
    dialect: DialectId
    duration_sec: float
    text: str
    words: list[WordTimestamp]

    def to_dict(self) -> dict[str, Any]:
        return {
            "dialect": self.dialect,
            "duration_sec": self.duration_sec,
            "text": self.text,
            "words": [w.to_dict() for w in self.words],
        }


@dataclass(frozen=True)
class ClipCandidate:
    start: float
    end: float
    title: str
    hook: str
    score: float
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class PipelineError(Exception):
    """Structured pipeline error with localized AR/EN/FR messages."""

    def __init__(
        self,
        code: str,
        message_en: str,
        message_ar: str,
        message_fr: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message_en)
        self.code = code
        self.message_en = message_en
        self.message_ar = message_ar
        self.message_fr = message_fr
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": {
                "en": self.message_en,
                "ar": self.message_ar,
                "fr": self.message_fr,
            },
            "details": self.details,
        }
