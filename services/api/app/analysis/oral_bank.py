from __future__ import annotations

import json
import re
import unicodedata
from datetime import date
from typing import Any
from uuid import uuid4

from app.analysis.course_data import CourseData, dumps
from app.analysis.exam_stats import season_index_for_month
from app.repositories.mixins.common import _to_db, utcnow
from app.services.repository import SQLiteRepository
from app.tracks.loader import get_track
from app.tracks.models import RecencyBySubjectParams, RecencyRuleParams

_DEFAULT_SEASON_RANGES: list[tuple[int, int]] = [(1, 4), (5, 8), (9, 12)]
_SEASON_TAG_RE = re.compile(r"(?P<year>(?:19|20)\d{2})\s*[-_/]?\s*[sS](?P<season>[1-9])(?!\d)")
_YM_RE = re.compile(r"(?P<year>(?:19|20)\d{2})\s*[-_/\.]\s*(?P<month>0?[1-9]|1[0-2])(?!\d)")
_PART_HEADER_RE = re.compile(
    r"^\s*(?:#{1,6}\s*)?(?:part|section|stage|p)\s*[-_:]?\s*([1-9]\d?|[a-z][a-z0-9_-]{0,20})\b",
    re.IGNORECASE,
)
_BULLET_RE = re.compile(r"^(?P<indent>[ \t]*)(?:[-*+]|\d+[.)])\s+(?P<body>.+)$")


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value)).strip().casefold()


def resolve_season_ranges(
    track_id: str | None = None,
    subject_id: str | None = None,
) -> list[tuple[int, int]]:
    """Load season ranges dynamically from a track's recency module when unit == 'season'."""
    pack = get_track(track_id) if track_id else None
    if pack is None:
        return list(_DEFAULT_SEASON_RANGES)
    recency = pack.modules.recency
    if isinstance(recency, RecencyBySubjectParams):
        candidates: list[RecencyRuleParams] = []
        if subject_id and subject_id in recency.by_subject:
            candidates.append(recency.by_subject[subject_id])
        candidates.extend(
            rule for key, rule in recency.by_subject.items()
            if key != subject_id and rule.unit == "season"
        )
        for rule in candidates:
            if rule.unit == "season" and rule.season_ranges:
                return [(int(a), int(b)) for a, b in rule.season_ranges]
    elif isinstance(recency, RecencyRuleParams):
        if recency.unit == "season" and recency.season_ranges:
            return [(int(a), int(b)) for a, b in recency.season_ranges]
    return list(_DEFAULT_SEASON_RANGES)


def compute_season_tag(
    target_date: date,
    season_ranges: list[tuple[int, int]] | None = None,
) -> str:
    ranges = season_ranges or _DEFAULT_SEASON_RANGES
    idx = season_index_for_month(target_date.month, ranges)
    return f"{target_date.year}-S{idx + 1}"


def normalize_season_tag(
    raw: str | None,
    *,
    fallback_date: date,
    season_ranges: list[tuple[int, int]] | None = None,
) -> str:
    ranges = season_ranges or _DEFAULT_SEASON_RANGES
    n_seasons = max(1, len(ranges))
    if raw:
        cleaned = raw.strip()
        s_match = _SEASON_TAG_RE.search(cleaned)
        if s_match:
            yr = int(s_match.group("year"))
            s_num = min(max(1, int(s_match.group("season"))), n_seasons)
            return f"{yr}-S{s_num}"
        ym = _YM_RE.search(cleaned)
        if ym:
            yr = int(ym.group("year"))
            month = int(ym.group("month"))
            idx = season_index_for_month(month, ranges)
            return f"{yr}-S{idx + 1}"
    return compute_season_tag(fallback_date, ranges)


def _season_sort_key(tag: str) -> tuple[int, int]:
    match = _SEASON_TAG_RE.search(tag)
    if match:
        return (int(match.group("year")), int(match.group("season")))
    return (0, 0)


def _normalize_part(part: str | None, default: str = "p1") -> str:
    cleaned = (part or "").strip().casefold()
    if not cleaned:
        return default
    if cleaned.isdigit():
        return f"p{cleaned}"
    match = re.fullmatch(r"(?:part|section|stage|p)\s*[-_:]?\s*([1-9]\d?)", cleaned)
    if match:
        return f"p{match.group(1)}"
    return cleaned[:40]


def parse_oral_prompt_text(
    raw_text: str,
    *,
    default_part: str = "p1",
    default_season: str | None = None,
    season_ranges: list[tuple[int, int]] | None = None,
    fallback_date: date | None = None,
) -> list[dict[str, Any]]:
    """Parse structured or bulleted oral prompt lists into normalized entries."""
    current_part = _normalize_part(default_part)
    current_season = default_season
    entries: list[dict[str, Any]] = []
    ref_date = fallback_date or date.today()

    for raw_line in raw_text.replace("\r\n", "\n").split("\n"):
        if not raw_line.strip():
            continue
        stripped = raw_line.strip()
        season_in_line = _SEASON_TAG_RE.search(stripped) or _YM_RE.search(stripped)
        part_match = _PART_HEADER_RE.match(stripped)
        if part_match and not _BULLET_RE.match(raw_line):
            current_part = _normalize_part(part_match.group(1), default=current_part)
            if season_in_line:
                current_season = normalize_season_tag(
                    stripped, fallback_date=ref_date, season_ranges=season_ranges,
                )
            continue
        if stripped.startswith("#") and season_in_line:
            current_season = normalize_season_tag(
                stripped, fallback_date=ref_date, season_ranges=season_ranges,
            )
            continue

        bullet = _BULLET_RE.match(raw_line)
        if bullet:
            indent = len(bullet.group("indent").replace("\t", "  "))
            body = bullet.group("body").strip()
            if indent >= 2 and entries:
                entries[-1]["follow_ups"].append(body)
            elif body:
                entries.append({
                    "part": current_part,
                    "prompt_text": body,
                    "follow_ups": [],
                    "season": current_season,
                })
            continue

        if stripped:
            entries.append({
                "part": current_part,
                "prompt_text": stripped,
                "follow_ups": [],
                "season": current_season,
            })
    return entries


def import_oral_bank_items(
    repository: SQLiteRepository,
    space_id: str,
    *,
    items: list[dict[str, Any]] | None = None,
    raw_text: str | None = None,
    season: str | None = None,
    default_part: str = "p1",
    source_label: str | None = None,
    reference_date: date | None = None,
    track_id: str | None = None,
    subject_id: str | None = None,
) -> dict[str, Any]:
    """Import oral exam prompts into oral_bank_items with automatic seasonal tagging."""
    data = CourseData(repository)
    ctx = data.course_weighting_context(space_id)
    eff_track = track_id or ctx.get("track_id")
    eff_subject = subject_id or ctx.get("subject_id")
    ranges = resolve_season_ranges(eff_track, eff_subject)
    ref_date = reference_date or date.today()
    current_season = compute_season_tag(ref_date, ranges)
    default_season = normalize_season_tag(season, fallback_date=ref_date, season_ranges=ranges) if season else None

    candidates: list[dict[str, Any]] = []
    if raw_text and raw_text.strip():
        candidates.extend(
            parse_oral_prompt_text(
                raw_text,
                default_part=default_part,
                default_season=default_season,
                season_ranges=ranges,
                fallback_date=ref_date,
            ),
        )
    for entry in items or ():
        prompt_text = str(entry.get("prompt_text") or "").strip()
        if not prompt_text:
            continue
        follow_ups = [
            str(item).strip()
            for item in (entry.get("follow_ups") or ())
            if str(item).strip()
        ]
        candidates.append({
            "part": _normalize_part(entry.get("part"), default=default_part),
            "prompt_text": prompt_text,
            "follow_ups": follow_ups,
            "season": entry.get("season") or default_season,
            "source_label": entry.get("source_label") or source_label,
        })

    if not candidates:
        raise ValueError("Provide at least one oral prompt item or non-empty prompt text.")

    now = _to_db(utcnow())
    inserted: list[dict[str, Any]] = []
    skipped_duplicates = 0
    with repository.connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing_keys = {
            (row["season"], row["part"], _normalize_text(row["prompt_text"]))
            for row in conn.execute(
                "SELECT season, part, prompt_text FROM oral_bank_items WHERE space_id = ?",
                (space_id,),
            )
        }
        for candidate in candidates:
            resolved_season = normalize_season_tag(
                candidate.get("season"), fallback_date=ref_date, season_ranges=ranges,
            )
            part = _normalize_part(candidate.get("part"), default=default_part)
            prompt_text = str(candidate["prompt_text"]).strip()
            dedup_key = (resolved_season, part, _normalize_text(prompt_text))
            if dedup_key in existing_keys:
                skipped_duplicates += 1
                continue
            existing_keys.add(dedup_key)
            item_id = str(uuid4())
            follow_ups = list(candidate.get("follow_ups") or [])
            item_source = candidate.get("source_label") or source_label
            conn.execute(
                """INSERT INTO oral_bank_items(
                    id, space_id, season, part, prompt_text, follow_ups_json, source_label, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (item_id, space_id, resolved_season, part, prompt_text, dumps(follow_ups), item_source, now),
            )
            inserted.append({
                "id": item_id,
                "course_id": space_id,
                "season": resolved_season,
                "part": part,
                "prompt_text": prompt_text,
                "follow_ups": follow_ups,
                "source_label": item_source,
                "is_current_season": resolved_season == current_season,
                "created_at": now,
            })

    return {
        "course_id": space_id,
        "current_season": current_season,
        "imported_count": len(inserted),
        "skipped_duplicates": skipped_duplicates,
        "items": inserted,
    }


def list_oral_bank_items(
    repository: SQLiteRepository,
    space_id: str,
    *,
    season: str | None = None,
    part: str | None = None,
    prioritize_current_season: bool = True,
    today: date | None = None,
    track_id: str | None = None,
    subject_id: str | None = None,
) -> dict[str, Any]:
    """List and filter oral bank items, prioritizing the active season by default."""
    data = CourseData(repository)
    ctx = data.course_weighting_context(space_id)
    eff_track = track_id or ctx.get("track_id")
    eff_subject = subject_id or ctx.get("subject_id")
    ranges = resolve_season_ranges(eff_track, eff_subject)
    current_season = compute_season_tag(today or date.today(), ranges)

    clauses = ["space_id = ?"]
    params: list[Any] = [space_id]
    if season:
        clauses.append("season = ?")
        params.append(normalize_season_tag(season, fallback_date=today or date.today(), season_ranges=ranges))
    if part:
        clauses.append("part = ?")
        params.append(_normalize_part(part))

    with repository.connection() as conn:
        rows = conn.execute(
            f"""SELECT id, space_id, season, part, prompt_text, follow_ups_json, source_label, created_at
                FROM oral_bank_items WHERE {' AND '.join(clauses)}""",
            params,
        ).fetchall()
        all_seasons = sorted(
            {
                row["season"]
                for row in conn.execute(
                    "SELECT DISTINCT season FROM oral_bank_items WHERE space_id = ?",
                    (space_id,),
                )
            },
            key=_season_sort_key,
            reverse=True,
        )

    items = [
        {
            "id": row["id"],
            "course_id": row["space_id"],
            "season": row["season"],
            "part": row["part"],
            "prompt_text": row["prompt_text"],
            "follow_ups": json.loads(row["follow_ups_json"] or "[]"),
            "source_label": row["source_label"],
            "is_current_season": row["season"] == current_season,
            "created_at": row["created_at"],
        }
        for row in rows
    ]

    if prioritize_current_season:
        items.sort(
            key=lambda item: (
                0 if item["season"] == current_season else 1,
                -_season_sort_key(item["season"])[0],
                -_season_sort_key(item["season"])[1],
                item["part"],
                item["created_at"],
                item["id"],
            ),
        )
    else:
        items.sort(
            key=lambda item: (
                -_season_sort_key(item["season"])[0],
                -_season_sort_key(item["season"])[1],
                item["part"],
                item["created_at"],
                item["id"],
            ),
        )

    return {
        "course_id": space_id,
        "current_season": current_season,
        "total": len(items),
        "seasons": all_seasons,
        "items": items,
    }
