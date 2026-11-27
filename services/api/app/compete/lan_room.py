"""In-memory LAN competition rooms backed by GuestTokenManager (G6, G3b)."""

from __future__ import annotations

import json
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import RLock
from typing import Any, Literal
from weakref import WeakKeyDictionary

from pydantic import BaseModel, Field

from app.compete.challenges import generate_neutral_nickname, render_qr_svg
from app.core.errors import CodedValueError, ResourceNotFoundError
from app.services.guest_tokens import DEFAULT_GUEST_ROOM_TTL_SECONDS, GuestTokenManager
from app.services.qr_svg import encode_qr_modules
from app.teaching.understanding import InvalidAnswer, grade_objective

OBJECTIVE_TYPES = ("choice", "multi", "numeric", "short")
RoomStatus = Literal["lobby", "active", "finished"]


class LanRoomItemPrompt(BaseModel):
    item_id: str
    index: int
    type: str
    stem: str
    options: list[dict[str, str]] | dict[str, str] | None = None


class LanScoreboardEntry(BaseModel):
    rank: int
    participant_id: str
    nickname: str
    correct_count: int
    answered_count: int
    total_ms: int


class LanSelfProgress(BaseModel):
    participant_id: str
    nickname: str
    correct_count: int
    answered_count: int
    total_ms: int


class LanScoreboard(BaseModel):
    ranking_basis: Literal["correct_count"] = "correct_count"
    ranks_by_study_time: Literal[False] = False
    bottom_rank_hidden: bool = False
    total_participants: int = 0
    entries: list[LanScoreboardEntry] = Field(default_factory=list)
    self_progress: LanSelfProgress | None = None


class LanRoomState(BaseModel):
    room_id: str
    space_id: str
    title: str
    status: RoomStatus
    current_index: int
    total_items: int
    current_item: LanRoomItemPrompt | None
    participant_count: int
    scoreboard: LanScoreboard
    created_at: str


class LanRoomCreated(BaseModel):
    room_id: str
    room_token: str
    join_code: str
    qr_uri: str
    qr_modules: list[str]
    qr_svg: str
    expires_at: float
    state: LanRoomState


class LanJoinResponse(BaseModel):
    room_id: str
    role: str
    participant_id: str
    nickname: str
    guest_token: str
    state: LanRoomState


class LanAnswerResult(BaseModel):
    room_id: str
    item_id: str
    participant_id: str
    verdict: Literal["correct", "incorrect", "dont_know"]
    correct_count: int
    answered_count: int


class LanRoomClosed(BaseModel):
    room_id: str
    closed: Literal[True] = True
    purged_participants: int
    revoked_tokens: int


@dataclass
class _Participant:
    participant_id: str
    nickname: str
    correct_count: int = 0
    answered_count: int = 0
    total_ms: int = 0
    answers: dict[str, str] = field(default_factory=dict)


@dataclass
class _RoomRecord:
    room_id: str
    space_id: str
    title: str
    items: list[dict[str, Any]]
    created_at: str
    status: RoomStatus = "lobby"
    current_index: int = 0
    participants: dict[str, _Participant] = field(default_factory=dict)


class LanCompetitionRoomManager:
    """Pure in-memory LAN competition room state coupled to GuestTokenManager."""

    def __init__(self, guest_tokens: GuestTokenManager) -> None:
        self.guest_tokens = guest_tokens
        self._mutex = RLock()
        self._rooms: dict[str, _RoomRecord] = {}

    def _get_live_room_locked(self, room_id: str) -> _RoomRecord:
        room = self._rooms.get(room_id)
        if room is None:
            raise ResourceNotFoundError("Competition room is closed or not found.", code="room_not_found")
        if not self.guest_tokens.is_room_open(room_id):
            self._purge_room_locked(room_id)
            raise ResourceNotFoundError("Competition room has expired.", code="room_not_found")
        return room

    def _purge_room_locked(self, room_id: str) -> int:
        room = self._rooms.pop(room_id, None)
        if room is None:
            return 0
        purged = len(room.participants)
        room.participants.clear()
        room.items.clear()
        return purged

    @staticmethod
    def _public_item(room: _RoomRecord) -> LanRoomItemPrompt | None:
        if room.status != "active" or not (0 <= room.current_index < len(room.items)):
            return None
        item = room.items[room.current_index]
        return LanRoomItemPrompt(
            item_id=item["id"],
            index=room.current_index,
            type=item["type"],
            stem=str(item.get("stem") or ""),
            options=item.get("options"),
        )

    @staticmethod
    def _build_scoreboard(room: _RoomRecord, *, viewer_participant_id: str | None = None) -> LanScoreboard:
        ranked = sorted(
            room.participants.values(),
            key=lambda p: (-p.correct_count, p.total_ms, p.participant_id),
        )
        total = len(ranked)
        bottom_hidden = False
        visible = ranked
        if total >= 2:
            # Never publicly expose last-place shaming: hide the bottom-ranked tier.
            bottom_key = (ranked[-1].correct_count, -ranked[-1].total_ms)
            filtered = [p for p in ranked if (p.correct_count, -p.total_ms) != bottom_key]
            visible = filtered if filtered else ranked[:1]
            bottom_hidden = len(visible) < total

        entries = [
            LanScoreboardEntry(
                rank=idx,
                participant_id=p.participant_id,
                nickname=p.nickname,
                correct_count=p.correct_count,
                answered_count=p.answered_count,
                total_ms=p.total_ms,
            )
            for idx, p in enumerate(visible, start=1)
        ]

        self_progress: LanSelfProgress | None = None
        if viewer_participant_id and viewer_participant_id in room.participants:
            me = room.participants[viewer_participant_id]
            self_progress = LanSelfProgress(
                participant_id=me.participant_id,
                nickname=me.nickname,
                correct_count=me.correct_count,
                answered_count=me.answered_count,
                total_ms=me.total_ms,
            )

        return LanScoreboard(
            ranking_basis="correct_count",
            ranks_by_study_time=False,
            bottom_rank_hidden=bottom_hidden,
            total_participants=total,
            entries=entries,
            self_progress=self_progress,
        )

    def _to_state(self, room: _RoomRecord, *, viewer_participant_id: str | None = None) -> LanRoomState:
        return LanRoomState(
            room_id=room.room_id,
            space_id=room.space_id,
            title=room.title,
            status=room.status,
            current_index=room.current_index,
            total_items=len(room.items),
            current_item=self._public_item(room),
            participant_count=len(room.participants),
            scoreboard=self._build_scoreboard(room, viewer_participant_id=viewer_participant_id),
            created_at=room.created_at,
        )

    def create_room(
        self,
        repository,
        *,
        space_id: str,
        title: str = "LAN Quiz Room",
        item_ids: list[str] | None = None,
        max_items: int = 10,
        ttl_seconds: float = DEFAULT_GUEST_ROOM_TTL_SECONDS,
        max_requests_per_window: int = 60,
    ) -> LanRoomCreated:
        cleaned_title = title.strip()[:60] or "LAN Quiz Room"
        capped = max(1, min(30, int(max_items)))
        with repository.connection() as conn:
            space = conn.execute("SELECT id FROM study_spaces WHERE id = ?", (space_id,)).fetchone()
            if space is None:
                raise ResourceNotFoundError("Course not found.", code="course_not_found")
            if item_ids:
                unique_ids = list(dict.fromkeys(i.strip() for i in item_ids if i and i.strip()))
                if not unique_ids:
                    raise CodedValueError("room_items_required", "Provide at least one verified objective item.")
                placeholders = ",".join("?" for _ in unique_ids)
                rows = conn.execute(
                    f"""SELECT id, kp_id, type, item_json, verify_status
                        FROM item_bank
                        WHERE space_id = ? AND id IN ({placeholders})
                          AND verify_status = 'verified' AND type IN (?, ?, ?, ?)""",
                    (space_id, *unique_ids, *OBJECTIVE_TYPES),
                ).fetchall()
                by_id = {row["id"]: row for row in rows}
                ordered_rows = [by_id[i] for i in unique_ids if i in by_id]
                if len(ordered_rows) != len(unique_ids):
                    raise CodedValueError(
                        "room_items_unverified",
                        "Competition rooms may only use verified objective items.",
                    )
            else:
                ordered_rows = conn.execute(
                    """SELECT id, kp_id, type, item_json, verify_status
                       FROM item_bank
                       WHERE space_id = ? AND verify_status = 'verified'
                         AND reserved = 0 AND type IN (?, ?, ?, ?)
                       ORDER BY difficulty, id LIMIT ?""",
                    (space_id, *OBJECTIVE_TYPES, capped),
                ).fetchall()

        if not ordered_rows:
            raise CodedValueError(
                "room_items_required",
                "No verified objective items are available for this competition room.",
            )

        items: list[dict[str, Any]] = []
        for row in ordered_rows:
            parsed = json.loads(row["item_json"])
            parsed.update(id=row["id"], kp_id=row["kp_id"], type=row["type"], verify={"status": "verified"})
            items.append(parsed)

        room_id = f"room-{secrets.token_hex(4)}"
        access = self.guest_tokens.open_room(
            room_id,
            ttl_seconds=ttl_seconds,
            max_requests_per_window=max_requests_per_window,
        )
        now = datetime.now(timezone.utc).isoformat()
        record = _RoomRecord(
            room_id=room_id,
            space_id=space_id,
            title=cleaned_title,
            items=items,
            created_at=now,
        )
        with self._mutex:
            self._rooms[room_id] = record
            state = self._to_state(record)

        qr_uri = f"companion:room:v1:{room_id}:{access.join_code}"
        qr_modules = encode_qr_modules(qr_uri)
        return LanRoomCreated(
            room_id=room_id,
            room_token=access.token,
            join_code=access.join_code,
            qr_uri=qr_uri,
            qr_modules=qr_modules,
            qr_svg=render_qr_svg(qr_modules),
            expires_at=access.expires_at,
            state=state,
        )

    def register_participant(
        self,
        *,
        room_id: str,
        participant_id: str,
        nickname: str = "",
        guest_token: str = "",
    ) -> LanJoinResponse:
        clean_nick = nickname.strip()[:32] or generate_neutral_nickname()
        with self._mutex:
            room = self._get_live_room_locked(room_id)
            if participant_id not in room.participants:
                room.participants[participant_id] = _Participant(
                    participant_id=participant_id,
                    nickname=clean_nick,
                )
            elif nickname.strip():
                room.participants[participant_id].nickname = clean_nick
            participant = room.participants[participant_id]
            state = self._to_state(room, viewer_participant_id=participant.participant_id)
        return LanJoinResponse(
            room_id=room_id,
            role=f"guest:{room_id}",
            participant_id=participant.participant_id,
            nickname=participant.nickname,
            guest_token=guest_token,
            state=state,
        )

    def start_room(self, room_id: str) -> LanRoomState:
        with self._mutex:
            room = self._get_live_room_locked(room_id)
            if room.status == "finished":
                raise CodedValueError("room_already_finished", "Competition room has already finished.", status_code=409)
            room.status = "active"
            room.current_index = 0
            return self._to_state(room)

    def advance_room(self, room_id: str) -> LanRoomState:
        with self._mutex:
            room = self._get_live_room_locked(room_id)
            if room.status == "lobby":
                room.status = "active"
                room.current_index = 0
            elif room.status == "active":
                if room.current_index + 1 >= len(room.items):
                    room.status = "finished"
                else:
                    room.current_index += 1
            return self._to_state(room)

    def get_state(self, room_id: str, *, viewer_participant_id: str | None = None) -> LanRoomState:
        with self._mutex:
            room = self._get_live_room_locked(room_id)
            return self._to_state(room, viewer_participant_id=viewer_participant_id)

    def submit_answer(
        self,
        *,
        room_id: str,
        participant_id: str,
        item_id: str,
        answer: Any,
        elapsed_ms: int = 0,
        dont_know: bool = False,
        nickname: str = "",
    ) -> LanAnswerResult:
        with self._mutex:
            room = self._get_live_room_locked(room_id)
            if room.status != "active":
                raise CodedValueError("room_not_active", "Competition room is not accepting answers right now.", status_code=409)
            current = room.items[room.current_index]
            if current["id"] != item_id:
                raise CodedValueError("room_item_mismatch", "Submitted item does not match the active question.", status_code=409)

            participant = room.participants.get(participant_id)
            if participant is None:
                participant = _Participant(
                    participant_id=participant_id,
                    nickname=nickname.strip()[:32] or generate_neutral_nickname(),
                )
                room.participants[participant_id] = participant

            if item_id in participant.answers:
                raise CodedValueError("room_already_answered", "Answer already recorded for this question.", status_code=409)

            try:
                graded = grade_objective(current, answer, dont_know=dont_know)
            except InvalidAnswer as exc:
                raise CodedValueError("invalid_answer", str(exc), status_code=400) from None

            verdict = graded["verdict"]
            participant.answers[item_id] = verdict
            participant.answered_count += 1
            participant.total_ms += max(0, int(elapsed_ms))
            if verdict == "correct":
                participant.correct_count += 1

            return LanAnswerResult(
                room_id=room_id,
                item_id=item_id,
                participant_id=participant.participant_id,
                verdict=verdict,
                correct_count=participant.correct_count,
                answered_count=participant.answered_count,
            )

    def close_room(self, room_id: str) -> LanRoomClosed:
        with self._mutex:
            purged = self._purge_room_locked(room_id)
            revoked = self.guest_tokens.close_room(room_id)
        return LanRoomClosed(
            room_id=room_id,
            closed=True,
            purged_participants=purged,
            revoked_tokens=revoked,
        )

    def has_room(self, room_id: str) -> bool:
        with self._mutex:
            return room_id in self._rooms


_MANAGERS: WeakKeyDictionary[GuestTokenManager, LanCompetitionRoomManager] = WeakKeyDictionary()
_MANAGERS_LOCK = RLock()


def get_room_manager(guest_tokens: GuestTokenManager) -> LanCompetitionRoomManager:
    with _MANAGERS_LOCK:
        manager = _MANAGERS.get(guest_tokens)
        if manager is None:
            manager = LanCompetitionRoomManager(guest_tokens)
            _MANAGERS[guest_tokens] = manager
        return manager
