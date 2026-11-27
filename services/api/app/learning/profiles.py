from __future__ import annotations

from datetime import date
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.learning.mastery import SelfLevel
from app.tracks.loader import derive_learner_level, get_track

type LearnerLevel = Literal["primary", "junior", "senior", "undergrad", "postgrad_exam", "self_study"]
type ThemeBand = Literal["primary", "teen", "adult"]
type Approach = Literal["example", "intuition", "visual", "formal", "analogy", "contrast"]
type Weekday = Annotated[int, Field(strict=True, ge=1, le=7)]


class SchoolExam(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    date: date
    name: str = Field(min_length=1, max_length=80)


def _validate_month_day(value: str) -> None:
    month_s, day_s = value.split("-")
    # Leap year 2024 allows 02-29 while rejecting invalid dates such as 02-31 or 04-31.
    date(2024, int(month_s), int(day_s))


class LearnerProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    nickname: str = Field(default="", max_length=80)
    level: LearnerLevel = "self_study"
    track_id: str | None = Field(default=None, min_length=2, max_length=40)
    grade: int | None = Field(default=None, strict=True, ge=1, le=12)
    region: str | None = Field(default=None, max_length=80)
    exam_variant: str | None = Field(default=None, max_length=40)
    theme_band: ThemeBand | None = None
    birthday_md: str | None = Field(
        default=None,
        pattern=r"^(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])$",
    )
    pace: Literal["slow", "normal", "fast"] = "normal"
    encouragement: Literal["more", "normal", "direct"] = "normal"
    preferred_style_id: Literal["guided", "direct", "analogy", "exam", "rigorous"] = "guided"
    interests: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(default_factory=list, max_length=12)
    approach_order: list[Approach] = Field(
        default_factory=lambda: ["example", "intuition", "visual", "formal", "analogy", "contrast"],
        max_length=6,
    )

    @model_validator(mode="after")
    def validate_profile(self) -> Self:
        if len(set(self.approach_order)) != len(self.approach_order):
            raise ValueError("List each teaching approach at most once.")
        if self.birthday_md is not None:
            _validate_month_day(self.birthday_md)
        if self.track_id is not None:
            pack = get_track(self.track_id)
            if pack is None:
                raise ValueError(f"Unknown track_id: {self.track_id!r}.")
            if self.grade is not None and pack.grades is not None and self.grade not in pack.grades:
                raise ValueError(f"Grade {self.grade} is not valid for track {self.track_id!r}.")
            self.level = derive_learner_level(self.track_id, self.grade)
            self.theme_band = pack.theme_band
        return self


class EnrollmentSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    goal_type: Literal["exam", "homework", "interest"] = "interest"
    exam_name: str = Field(default="", max_length=120)
    exam_date: date | None = None
    target_score: float | None = Field(default=None, strict=True, ge=0, allow_inf_nan=False)
    full_score: float = Field(default=100, strict=True, gt=0, allow_inf_nan=False)
    weekly_days: list[Weekday] = Field(default_factory=lambda: list(range(1, 8)), max_length=7)
    session_minutes: int = Field(default=30, strict=True, gt=0, le=1440)
    self_level: SelfLevel = "never"
    hard_units: list[Annotated[str, Field(min_length=1, max_length=128)]] = Field(default_factory=list)
    teacher_hints: str = Field(default="", max_length=2000)
    track_id: str | None = Field(default=None, min_length=2, max_length=40)
    subject_id: str | None = Field(default=None, max_length=40)
    school_exams: list[SchoolExam] = Field(default_factory=list, max_length=24)
    local_reform_year: int | None = Field(default=None, strict=True, ge=2000, le=2100)
    sprint_mode: bool = Field(default_factory=lambda: False)
    preferred_time: str | None = Field(default=None, pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")

    @model_validator(mode="after")
    def validate_settings(self) -> Self:
        if len(set(self.weekly_days)) != len(self.weekly_days):
            raise ValueError("List each weekday at most once.")
        if self.target_score is not None and self.target_score > self.full_score:
            raise ValueError("The target score cannot exceed the full score.")
        if self.track_id is not None and get_track(self.track_id) is None:
            raise ValueError(f"Unknown track_id: {self.track_id!r}.")
        return self


class CourseEnrollment(EnrollmentSettings):
    course_id: str
    interview_status: Literal["todo", "active", "done", "skipped"] = "todo"
    placement_status: Literal["todo", "active", "done", "skipped"] = "todo"


def next_school_exam(school_exams: list[SchoolExam], today: date) -> SchoolExam | None:
    """Return the nearest upcoming school exam on or after today."""
    upcoming = [exam for exam in school_exams if exam.date >= today]
    if not upcoming:
        return None
    return min(upcoming, key=lambda exam: (exam.date, exam.name))


def effective_target_date(
    settings: EnrollmentSettings,
    today: date,
) -> tuple[date | None, str | None, bool]:
    """Resolve the active planning target date, preferring an earlier upcoming school exam."""
    upcoming_school = next_school_exam(settings.school_exams, today)
    course_exam = settings.exam_date
    course_exam_upcoming = course_exam is not None and course_exam >= today

    if upcoming_school is not None and (not course_exam_upcoming or upcoming_school.date <= course_exam):
        return upcoming_school.date, upcoming_school.name, True
    if course_exam is not None:
        label = settings.exam_name.strip() or None
        return course_exam, label, False
    return None, None, False
