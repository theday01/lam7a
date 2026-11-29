"""Phase 2 clip selection: strict JSON validation, speech-aligned boundaries, retry.

Clips returned by an LLM are *proposals*. This module turns them into ranges
that a viewer would accept:

* start/end snap to a pause or a sentence boundary when one is close by,
* otherwise they snap to the nearest word edge, so a word is never cut in half,
* duration is clamped into the short-form window instead of failing the job,
* overlapping proposals are resolved (or rejected in strict mode).
"""

from __future__ import annotations

import json
from typing import Any, Callable

from .models import ClipCandidate, PipelineError, TranscriptResult, WordTimestamp
from .proxy_client import ProxyClient

MIN_CLIP_SEC = 20.0
MAX_CLIP_SEC = 60.0
MAX_CLIPS_TARGET = 10
SENTENCE_END_CHARS = (".", "؟", "!", "؛", "?", "…")
PAUSE_GAP_SEC = 0.30
BOUNDARY_SHIFT_SEC = 3.0
WORD_EDGE_TOLERANCE_SEC = 2.5

ProgressCallback = Callable[[str, int, str], None]

REQUIRED_FIELDS = ("start", "end", "title", "hook", "score", "reason")


def _find_sentence_boundaries(words: list[WordTimestamp], total_duration: float) -> list[float]:
    """Identify candidate cut points from punctuation and pauses."""
    boundaries: list[float] = [0.0]
    for idx, word in enumerate(words):
        if word.word.rstrip("\"'»)]}”’").endswith(SENTENCE_END_CHARS):
            boundaries.append(word.end)
        if idx + 1 < len(words):
            gap = words[idx + 1].start - word.end
            if gap >= PAUSE_GAP_SEC:
                boundaries.append(round((word.end + words[idx + 1].start) / 2.0, 3))
    boundaries.append(round(total_duration, 3))
    return sorted(set(b for b in boundaries if 0.0 <= b <= total_duration + 0.5))


def _nearest_boundary(
    target: float, boundaries: list[float], max_shift: float = BOUNDARY_SHIFT_SEC
) -> float | None:
    best: float | None = None
    best_dist = max_shift + 1e-6
    for b in boundaries:
        dist = abs(b - target)
        if dist <= max_shift and dist < best_dist:
            best = b
            best_dist = dist
    return round(best, 3) if best is not None else None


def _word_edge_near(
    target: float,
    words: list[WordTimestamp],
    *,
    edge: str,
    tolerance: float = WORD_EDGE_TOLERANCE_SEC,
) -> float | None:
    """Nearest word start (edge='start') or word end (edge='end') to target."""
    best: float | None = None
    best_dist = tolerance
    for word in words:
        value = word.start if edge == "start" else word.end
        dist = abs(value - target)
        if dist <= best_dist:
            best = value
            best_dist = dist
    return round(best, 3) if best is not None else None


def _snap_start(target: float, words: list[WordTimestamp], boundaries: list[float]) -> float:
    snapped = _nearest_boundary(target, boundaries)
    if snapped is None:
        edge = _word_edge_near(target, words, edge="start")
        snapped = edge if edge is not None else round(target, 3)
    return snapped


def _snap_end(target: float, words: list[WordTimestamp], boundaries: list[float]) -> float:
    snapped = _nearest_boundary(target, boundaries)
    if snapped is None:
        edge = _word_edge_near(target, words, edge="end")
        snapped = edge if edge is not None else round(target, 3)
    return snapped


def _avoid_cutting_words(
    start: float,
    end: float,
    words: list[WordTimestamp],
) -> tuple[float, float]:
    """Expand a range so no word is split between its own start and end."""
    for word in words:
        # Start falls inside a spoken word → move back to its beginning.
        if word.start + 0.02 < start < word.end - 0.02:
            start = word.start
        # End falls inside a spoken word → extend to its end.
        if word.start + 0.02 < end < word.end - 0.02:
            end = word.end
    return round(start, 3), round(end, 3)


def _clamp_duration(
    start: float,
    end: float,
    words: list[WordTimestamp],
    boundaries: list[float],
    total_duration: float,
    min_clip_sec: float,
    max_clip_sec: float,
) -> tuple[float, float] | None:
    """Adjust a clip into [min_clip_sec, max_clip_sec] using speech boundaries."""
    start = max(0.0, min(start, total_duration))
    end = max(0.0, min(end, total_duration))
    duration = end - start

    if duration < min_clip_sec:
        candidate_ends = [b for b in boundaries if b - start >= min_clip_sec]
        if candidate_ends:
            end = min(min(candidate_ends), start + max_clip_sec, total_duration)
        else:
            end = min(total_duration, start + min_clip_sec)
        duration = end - start

    if duration > max_clip_sec:
        candidate_ends = [b for b in boundaries if start + min_clip_sec <= b <= start + max_clip_sec]
        if candidate_ends:
            end = max(candidate_ends)
        else:
            end = start + max_clip_sec
        duration = end - start

    if duration < min_clip_sec - 0.01 or duration > max_clip_sec + 0.01:
        return None

    start, end = _avoid_cutting_words(start, end, words)
    end = min(end, total_duration)
    if end - start < min_clip_sec - 0.01 or end - start > max_clip_sec + 0.01:
        return None
    return start, end


def _parse_clip_item(item: Any, idx: int) -> dict[str, Any]:
    if not isinstance(item, dict):
        raise PipelineError(
            code="MALFORMED_CLIPS_JSON",
            message_en=f"Clip #{idx} is not an object.",
            message_ar="تنسيق أحد المقاطع المختارة غير صالح.",
            message_fr=f"L'extrait #{idx} n'est pas un objet JSON.",
        )

    for req_key in REQUIRED_FIELDS:
        if req_key not in item:
            raise PipelineError(
                code="MALFORMED_CLIPS_JSON",
                message_en=f"Clip #{idx} missing required field '{req_key}'.",
                message_ar=f"المقطع #{idx + 1} يفتقد الحقل المطلوب '{req_key}'.",
                message_fr=f"Champ requis manquant '{req_key}' dans l'extrait #{idx}.",
            )

    try:
        raw_start = float(item["start"])
        raw_end = float(item["end"])
        score = float(item["score"])
    except (TypeError, ValueError) as exc:
        raise PipelineError(
            code="MALFORMED_CLIPS_JSON",
            message_en=f"Clip #{idx} has non-numeric start/end/score.",
            message_ar="أوقات أو تقييم المقطع المختار غير رقمية.",
            message_fr=f"Valeurs numériques invalides dans l'extrait #{idx}.",
        ) from exc

    title = str(item["title"]).strip()
    hook = str(item["hook"]).strip()
    reason = str(item["reason"]).strip()
    if not title or not hook:
        raise PipelineError(
            code="MALFORMED_CLIPS_JSON",
            message_en=f"Clip #{idx} has an empty title or hook.",
            message_ar="عنوان أو خطاف أحد المقاطع فارغ.",
            message_fr=f"Titre ou accroche vide pour l'extrait #{idx}.",
        )

    return {
        "start": raw_start,
        "end": raw_end,
        "score": max(0.0, min(100.0, score)),
        "title": title,
        "hook": hook,
        "reason": reason or title,
    }


def _resolve_overlaps(clips: list[ClipCandidate]) -> list[ClipCandidate]:
    """Drop lower-scored clips that overlap an already accepted one."""
    ordered = sorted(clips, key=lambda c: (-c.score, c.start))
    accepted: list[ClipCandidate] = []
    for clip in ordered:
        if any(clip.start < other.end and clip.end > other.start for other in accepted):
            continue
        accepted.append(clip)
    accepted.sort(key=lambda c: c.start)
    return accepted


def validate_and_snap_clips(
    raw_clips: Any,
    *,
    words: list[WordTimestamp],
    total_duration: float,
    min_clip_sec: float = MIN_CLIP_SEC,
    max_clip_sec: float = MAX_CLIP_SEC,
    strict: bool = True,
) -> list[ClipCandidate]:
    """Validate clip JSON, snap to speech boundaries, and keep ranges usable.

    In ``strict`` mode any invalid/overlapping proposal raises (used by tests
    and callers that want to repair via a retry). In resilient mode invalid
    proposals are skipped and overlaps resolved, so one bad LLM line does not
    destroy an otherwise good episode.
    """
    if isinstance(raw_clips, str):
        try:
            raw_clips = json.loads(raw_clips)
        except json.JSONDecodeError as exc:
            raise PipelineError(
                code="MALFORMED_CLIPS_JSON",
                message_en=f"LLM returned invalid JSON: {exc}",
                message_ar="أعاد النموذج مخرجات JSON غير صالحة لاختيار المقاطع.",
                message_fr=f"JSON invalide retourné par le modèle : {exc}",
            ) from exc

    if isinstance(raw_clips, dict):
        raw_clips = raw_clips.get("clips") or raw_clips.get("data")
    if not isinstance(raw_clips, list) or not raw_clips:
        raise PipelineError(
            code="MALFORMED_CLIPS_JSON",
            message_en="Clip selection output must be a non-empty JSON array.",
            message_ar="يجب أن تكون قائمة المقاطع المختارة غير فارغة.",
            message_fr="La liste d'extraits doit être un tableau JSON non vide.",
        )

    boundaries = _find_sentence_boundaries(words, total_duration)
    parsed: list[ClipCandidate] = []
    skipped: list[str] = []

    for idx, item in enumerate(raw_clips[:MAX_CLIPS_TARGET]):
        try:
            data = _parse_clip_item(item, idx)
        except PipelineError as exc:
            if strict:
                raise
            skipped.append(exc.message_en)
            continue

        raw_start, raw_end = data["start"], data["end"]
        if raw_end <= raw_start or raw_end > total_duration + 0.5:
            error = PipelineError(
                code="INVALID_CLIP_BOUNDS",
                message_en=(
                    f"Clip #{idx} timestamps ({raw_start}..{raw_end}) "
                    f"are outside 0..{total_duration:.1f}s."
                ),
                message_ar="النطاق الزمني لأحد المقاطع خارج حدود الفيديو.",
                message_fr=f"Bornes temporelles invalides pour l'extrait #{idx}.",
            )
            if strict:
                raise error
            skipped.append(error.message_en)
            continue

        snapped_start = _snap_start(raw_start, words, boundaries)
        snapped_end = _snap_end(min(raw_end, total_duration), words, boundaries)

        if snapped_end - snapped_start < min_clip_sec or snapped_end - snapped_start > max_clip_sec:
            # Snapping pushed the clip out of the allowed window → keep raw bounds.
            snapped_start = round(max(0.0, raw_start), 3)
            snapped_end = round(min(raw_end, total_duration), 3)

        clamped = _clamp_duration(
            snapped_start,
            snapped_end,
            words,
            boundaries,
            total_duration,
            min_clip_sec,
            max_clip_sec,
        )
        if clamped is None:
            error = PipelineError(
                code="INVALID_CLIP_DURATION",
                message_en=(
                    f"Clip #{idx} duration is outside "
                    f"[{min_clip_sec:.0f}s, {max_clip_sec:.0f}s] and could not be adjusted."
                ),
                message_ar="مدة أحد المقاطع خارج النطاق المسموح (20 إلى 60 ثانية).",
                message_fr=f"Durée de l'extrait #{idx} hors limites (20 à 60s).",
            )
            if strict:
                raise error
            skipped.append(error.message_en)
            continue

        final_start, final_end = clamped
        parsed.append(
            ClipCandidate(
                start=final_start,
                end=final_end,
                title=data["title"],
                hook=data["hook"],
                score=data["score"],
                reason=data["reason"],
            )
        )

    if not parsed:
        raise PipelineError(
            code="NO_VALID_CLIPS",
            message_en="No valid clip could be produced from the model output.",
            message_ar="لم يتمكن النموذج من إنتاج أي مقطع صالح.",
            message_fr="Aucun extrait valide n'a pu être produit.",
            details={"skipped": skipped[:5]},
        )

    parsed.sort(key=lambda c: c.start)

    if strict:
        for idx in range(len(parsed) - 1):
            if parsed[idx].end > parsed[idx + 1].start:
                raise PipelineError(
                    code="OVERLAPPING_CLIPS",
                    message_en=f"Clips #{idx} and #{idx + 1} overlap after boundary snapping.",
                    message_ar="تم رصد تداخل زمني بين مقطعين مختارين.",
                    message_fr="Chevauchement détecté entre deux extraits.",
                )
        return parsed

    resolved = _resolve_overlaps(parsed)
    if not resolved:
        raise PipelineError(
            code="NO_VALID_CLIPS",
            message_en="All selected clips overlapped and were discarded.",
            message_ar="كل المقاطع المختارة كانت متداخلة وتم استبعادها.",
            message_fr="Tous les extraits se chevauchaient et ont été écartés.",
        )
    return resolved[:MAX_CLIPS_TARGET]


def select_clips(
    transcript: TranscriptResult,
    *,
    client: ProxyClient,
    max_retries: int = 2,
    on_progress: ProgressCallback | None = None,
    extra_headers: dict[str, str] | None = None,
    strict: bool = False,
) -> list[ClipCandidate]:
    """Call /select-clips through the proxy with schema validation and retries."""
    emit = on_progress or (lambda _s, _p, _d: None)
    last_error: PipelineError | None = None
    previous_error_hint: str | None = None

    for attempt in range(max_retries + 1):
        pct = 20 + attempt * 25
        emit("select_clips", min(pct, 85), f"Selecting clips (attempt {attempt + 1}/{max_retries + 1})")

        payload: dict[str, Any] = {
            "dialect": transcript.dialect,
            "duration_sec": transcript.duration_sec,
            "text": transcript.text,
            "words": [w.to_dict() for w in transcript.words],
            "min_clips": 5,
            "max_clips": MAX_CLIPS_TARGET,
            "min_duration_sec": MIN_CLIP_SEC,
            "max_duration_sec": MAX_CLIP_SEC,
            "attempt": attempt + 1,
        }
        if previous_error_hint:
            payload["repair_hint"] = previous_error_hint

        response = client.post_select_clips(payload=payload, extra_headers=extra_headers)
        raw_clips = response.get("clips", response.get("raw_output"))
        try:
            clips = validate_and_snap_clips(
                raw_clips,
                words=transcript.words,
                total_duration=transcript.duration_sec,
                strict=strict,
            )
            emit("select_clips", 100, f"Selected {len(clips)} non-overlapping clips")
            return clips
        except PipelineError as exc:
            last_error = exc
            previous_error_hint = exc.message_en

    assert last_error is not None
    raise last_error
