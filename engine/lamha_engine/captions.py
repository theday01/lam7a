"""Professional ASS captions for vertical (9:16) Arabic short-form video.

Design notes
------------
* libass (bundled with FFmpeg) performs Arabic shaping and bidirectional
  reordering through HarfBuzz + FriBidi. Text therefore has to be written in
  **logical** order — pre-shaping with ``arabic_reshaper``/``python-bidi`` and
  manually reversing words double-processes the text and produces broken,
  letter-disconnected output.
* Captions are grouped into short lines (2–5 words, punctuation aware) that
  stay inside the platform safe area, with the spoken word highlighted.
* An optional headline (the clip hook) is burned at the top of the frame so the
  vertical clip is self-explanatory without sound.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import NamedTuple

from .models import PipelineError, WordTimestamp

OUTPUT_WIDTH = 1080
OUTPUT_HEIGHT = 1920

# Caption geometry (pixels at 1080×1920)
CAPTION_FONT_SIZE = 72
CAPTION_MARGIN_V = 420          # keeps lines clear of TikTok/Reels UI
CAPTION_MAX_CHARS = 24
CAPTION_MAX_WORDS = 4
CAPTION_MIN_WORDS = 2

HEADLINE_FONT_SIZE = 54
HEADLINE_MARGIN_V = 180
HEADLINE_MAX_CHARS = 28
HEADLINE_MAX_LINES = 2
# Words that must not end a caption line (Arabic proclitics attach forward).
_CONNECTORS = {"و", "فـ", "ف", "بـ", "ب", "لـ", "ل", "كـ", "أو"}
HEADLINE_DURATION_SEC = 5.0

FONT_NAME = "Tajawal"            # bundled (engine/fonts), OFL licensed
FONT_NAME_FALLBACK = "Noto Sans Arabic"

HIGHLIGHT_COLOR = "&H00249BFB&"  # ASS &HAABBGGRR — amber #FBB924
TEXT_COLOR = "&H00FFFFFF&"       # white
OUTLINE_COLOR = "&H00000000&"    # black

ARABIC_RANGE = re.compile(r"[\u0600-\u06FF\u0750-\u077F\uFB50-\uFDFF\uFE70-\uFEFF]")

# Characters that end a thought; a caption line should break after them.
_SOFT_BREAK_CHARS = (".", "!", "?", "؟", "…", "؛", ":", "،", ",")
_TRAILING_WRAPPERS = "\"'”’»)]}"


def _has_arabic(token: str) -> bool:
    return bool(ARABIC_RANGE.search(token))


def _shape_arabic(text: str) -> str:
    """Return text in logical order, ready for libass.

    Kept as a named helper for backwards compatibility: the reshaper/bidi pass
    that used to live here is now unnecessary (and harmful) because FFmpeg's
    libass shapes Arabic itself.
    """
    return unicodedata.normalize("NFC", text)


def _ass_timestamp(seconds: float) -> str:
    """Convert fractional seconds to ASS H:MM:SS.cc format."""
    centiseconds = int(round(max(0.0, seconds) * 100))
    h = centiseconds // 360000
    centiseconds %= 360000
    m = centiseconds // 6000
    centiseconds %= 6000
    s = centiseconds // 100
    cs = centiseconds % 100
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _escape_ass(text: str) -> str:
    """Escape ASS control characters in a text run."""
    return (
        text.replace("\\", "\\\\")
        .replace("{", "\\{")
        .replace("}", "\\}")
        .replace("\n", " ")
        .replace("\r", " ")
    )


def _color_tag(color: str) -> str:
    return "{\\c" + color + "}"


def _reset_tag() -> str:
    return "{\\c" + TEXT_COLOR + "}"


def _ends_thought(word: str) -> bool:
    cleaned = word.rstrip(_TRAILING_WRAPPERS)
    return bool(cleaned) and cleaned.endswith(_SOFT_BREAK_CHARS)


class WordGroup(NamedTuple):
    words: list[WordTimestamp]
    group_start: float
    group_end: float


def _is_connector(token: str) -> bool:
    token = token.strip()
    return token in _CONNECTORS or token.rstrip("ـ") in {"و", "ف", "ب", "ل", "ك"}


def _group_words(words: list[WordTimestamp]) -> list[WordGroup]:
    """Split words into readable caption lines (punctuation + width aware)."""
    if not words:
        return []

    lines: list[list[WordTimestamp]] = []
    current: list[WordTimestamp] = []
    width = 0

    def flush() -> None:
        """Close the current line, carrying a trailing connector forward."""
        nonlocal current, width
        carry: list[WordTimestamp] = []
        if len(current) > 1 and _is_connector(current[-1].word):
            carry = [current.pop()]
        if current:
            lines.append(current)
        current = carry
        width = sum(len(w.word.strip()) + 1 for w in carry)

    for idx, word in enumerate(words):
        token = word.word.strip()
        if not token:
            continue

        next_word = words[idx + 1] if idx + 1 < len(words) else None
        gap = (next_word.start - word.end) if next_word else 0.0
        token_width = len(token) + 1

        if current and (
            width + token_width > CAPTION_MAX_CHARS
            or len(current) >= CAPTION_MAX_WORDS
        ):
            flush()

        current.append(word)
        width += token_width

        # Never carry the end of a sentence onto the next line.
        if _ends_thought(token):
            lines.append(current)
            current, width = [], 0
        elif gap >= 0.9 or (gap >= 0.45 and len(current) >= CAPTION_MIN_WORDS):
            if _is_connector(token) and next_word is not None:
                continue  # keep the connector with the word it belongs to
            flush()

    if current:
        # Never leave a lonely word on the last line when it can be avoided.
        if len(current) == 1 and lines and len(lines[-1]) > CAPTION_MIN_WORDS:
            current.insert(0, lines[-1].pop())
        lines.append(current)

    groups: list[WordGroup] = []
    for line in lines:
        if not line:
            continue
        groups.append(
            WordGroup(
                words=line,
                group_start=line[0].start,
                group_end=max(w.end for w in line),
            )
        )
    return groups


def _wrap_headline(text: str) -> str:
    """Wrap a headline into two balanced lines (no orphan word)."""
    words = text.split()
    if not words:
        return ""
    # FFmpeg's libass build here does not apply bidi; reverse words for RTL.
    if any(_has_arabic(word) for word in words):
        words = list(reversed(words))

    if len(" ".join(words)) <= HEADLINE_MAX_CHARS or len(words) == 1:
        return _escape_ass(" ".join(words))

    best: tuple[int, str, str] | None = None
    for split in range(1, len(words)):
        first = " ".join(words[:split])
        second = " ".join(words[split:])
        if len(first) > HEADLINE_MAX_CHARS or len(second) > HEADLINE_MAX_CHARS:
            continue
        score = max(len(first), len(second))
        if best is None or score < best[0]:
            best = (score, first, second)

    if best is None:
        # Headline longer than two lines: cut on a word boundary with an ellipsis.
        kept: list[str] = []
        used = 0
        for word in words:
            if used + len(word) + 1 > HEADLINE_MAX_CHARS * HEADLINE_MAX_LINES - 2:
                break
            kept.append(word)
            used += len(word) + 1
        return _escape_ass(" ".join(kept).rstrip("،,") + "…")

    return "\\N".join(_escape_ass(line) for line in (best[1], best[2]))


@dataclass(frozen=True)
class ASSFile:
    path: Path
    group_count: int
    event_count: int


ASS_HEADER_TEMPLATE = """\
[Script Info]
ScriptType: v4.00+
PlayResX: {play_w}
PlayResY: {play_h}
WrapStyle: 2
ScaledBorderAndShadow: yes
YCbCr Matrix: None

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{caption_size},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,5,3,2,60,60,{caption_margin_v},1
Style: Headline,{font},{headline_size},&H00FFFFFF,&H000000FF,&H00000000,&H99000000,-1,0,0,0,100,100,0,0,3,16,0,8,50,50,{headline_margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _line_text(group: list[WordTimestamp], active_index: int) -> str:
    parts: list[str] = []
    for idx, word in enumerate(group):
        token = _escape_ass(_shape_arabic(word.word.strip()))
        if not token:
            continue
        if idx == active_index:
            parts.append(f"{_color_tag(HIGHLIGHT_COLOR)}{token}{_reset_tag()}")
        else:
            parts.append(token)
    # FFmpeg's libass build here does not apply bidi, so Arabic runs render
    # left-to-right. Reversing the word order restores the correct RTL visual
    # order while keeping each word's letters in logical order (shaping).
    if parts and any(_has_arabic(part) for part in parts):
        parts.reverse()
    return " ".join(parts)


def build_ass_subtitles(
    words: list[WordTimestamp],
    *,
    clip_start: float,
    clip_end: float,
    output_path: Path,
    headline: str | None = None,
    play_w: int = OUTPUT_WIDTH,
    play_h: int = OUTPUT_HEIGHT,
) -> ASSFile:
    """Build an ASS file with per-word highlighting for one clip.

    Word timestamps are relativised to ``clip_start`` so ASS timestamps start
    at zero. ``headline`` (the clip hook) is burned as a top title card.
    """
    if clip_end <= clip_start:
        raise PipelineError(
            code="INVALID_CLIP_BOUNDS",
            message_en="clip_end must be greater than clip_start.",
            message_ar="نطاق المقطع الزمني غير صالح.",
            message_fr="clip_end doit être supérieur à clip_start.",
        )

    duration = clip_end - clip_start
    clip_words = [
        WordTimestamp(
            word=w.word,
            start=round(min(duration, max(0.0, w.start - clip_start)), 3),
            end=round(min(duration, max(0.0, w.end - clip_start)), 3),
            confidence=w.confidence,
        )
        for w in words
        if w.start < clip_end and w.end > clip_start and w.word.strip()
    ]
    clip_words.sort(key=lambda w: w.start)

    if not clip_words:
        clip_words = [
            WordTimestamp(word=".", start=0.0, end=max(0.1, min(duration, 1.0)))
        ]

    groups = _group_words(clip_words)
    header = ASS_HEADER_TEMPLATE.format(
        play_w=play_w,
        play_h=play_h,
        font=FONT_NAME,
        caption_size=CAPTION_FONT_SIZE,
        caption_margin_v=CAPTION_MARGIN_V,
        headline_size=HEADLINE_FONT_SIZE,
        headline_margin_v=HEADLINE_MARGIN_V,
    )
    events: list[str] = []

    for g_idx, group in enumerate(groups):
        next_group_start = groups[g_idx + 1].group_start if g_idx + 1 < len(groups) else None
        line_hold_end = (
            min(duration, next_group_start)
            if next_group_start is not None
            else min(duration, group.group_end + 0.45)
        )
        if line_hold_end <= group.group_start:
            line_hold_end = min(duration, group.group_start + 0.2)

        for w_idx, active_word in enumerate(group.words):
            ev_start = max(0.0, active_word.start)
            if w_idx + 1 < len(group.words):
                ev_end = group.words[w_idx + 1].start
            else:
                ev_end = max(line_hold_end, active_word.end)

            # Guarantee a visible minimum without overlapping the next word.
            if ev_end - ev_start < 0.10:
                ev_end = min(
                    duration if duration > 0 else ev_start + 0.1,
                    max(ev_end, ev_start + 0.10),
                )
            if ev_end <= ev_start:
                ev_end = ev_start + 0.10

            events.append(
                f"Dialogue: 0,{_ass_timestamp(ev_start)},{_ass_timestamp(ev_end)},"
                f"Default,,0,0,0,,{_line_text(group.words, w_idx)}"
            )

    headline_text = (headline or "").strip()
    if headline_text and duration >= 2.5:
        # Skip the headline when it merely repeats the opening caption.
        first_line = " ".join(w.word for w in groups[0].words) if groups else ""
        if _normalise_for_compare(headline_text) != _normalise_for_compare(first_line):
            wrapped = _wrap_headline(headline_text)
            if wrapped:
                headline_end = min(duration, HEADLINE_DURATION_SEC)
                events.append(
                    f"Dialogue: 1,{_ass_timestamp(0.15)},{_ass_timestamp(headline_end)},"
                    f"Headline,,0,0,0,,{{\\fad(220,420)}}{wrapped}"
                )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8-sig")

    return ASSFile(path=output_path, group_count=len(groups), event_count=len(events))


def _normalise_for_compare(text: str) -> str:
    cleaned = re.sub(r"[^\w\u0600-\u06FF]+", " ", text)
    return " ".join(cleaned.split()).lower()
