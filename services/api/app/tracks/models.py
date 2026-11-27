from __future__ import annotations

import math
import re
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

type ThemeBand = Literal["primary", "teen", "adult"]
type TrackLearnerLevel = Literal["primary", "junior", "senior", "undergrad", "postgrad_exam"]
type RecencyUnit = Literal["year", "sitting", "season"]
type RuleStatus = Literal["current", "superseded", "unknown"]
type InterviewSlotName = Literal[
    "grade",
    "region",
    "exam_variant",
    "subject_id",
    "school_exams",
    "exam_date",
    "target_score",
    "weekly_days",
    "session_minutes",
    "self_level",
]

SLUG_PATTERN = r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
SUBJECT_ID_PATTERN = r"^[a-z0-9]+(?:[-_][a-z0-9]+)*$"
ISO_DATE_PATTERN = r"^\d{4}-\d{2}-\d{2}$"
YEAR_OR_DATE_PATTERN = r"^\d{4}(?:-\d{2}-\d{2})?$"
SAFE_REL_JSON_PATTERN = r"^[A-Za-z0-9_][A-Za-z0-9_./-]*\.json$"
RUBRIC_REL_PATTERN = r"^rubrics/[a-z0-9-]+\.json$"
TUTOR_ID_PATTERN = r"^tutor-[a-z0-9-]+$"
COPY_KEY_PATTERN = r"^[a-z][a-z0-9_]*$"


def _reject_parent_traversal(value: str) -> str:
    if ".." in value or value.startswith("/"):
        raise ValueError(f"Relative path must not traverse parent directories: {value!r}")
    return value


type SafeRelJsonPath = Annotated[
    str,
    Field(pattern=SAFE_REL_JSON_PATTERN),
    AfterValidator(_reject_parent_traversal),
]

FORBIDDEN_REWARD_KEY_RE = re.compile(
    r"(probab|chance|drop_rate|random|gacha|odds|pity|loot|roll|weight|price|cost|currency|shop|purchase|redeem|buy)",
    re.IGNORECASE,
)


def assert_no_forbidden_reward_keys(payload: Any, path: str = "$") -> None:
    """Enforce G-I8: reject probability, gacha, or purchase fields anywhere in reward data."""
    if isinstance(payload, dict):
        for key, value in payload.items():
            if FORBIDDEN_REWARD_KEY_RE.search(str(key)):
                raise ValueError(f"Forbidden non-deterministic or store reward key at {path}.{key}")
            assert_no_forbidden_reward_keys(value, f"{path}.{key}")
    elif isinstance(payload, list):
        for idx, item in enumerate(payload):
            assert_no_forbidden_reward_keys(item, f"{path}[{idx}]")


class SourceEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    what: str = Field(min_length=1, max_length=80)
    url: str | None = Field(default=None, pattern=r"^https?://.+")
    note: str | None = Field(default=None, max_length=160)
    verified: bool
    checked_at: str = Field(pattern=ISO_DATE_PATTERN)


class RecencyRuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unit: RecencyUnit
    half_life: float = Field(gt=0)
    half_life_in: Literal["unit", "year"] | None = None
    missing_offset: float = Field(default=3, ge=0)
    trend_min_units: int = Field(default=3, ge=2)
    trend_slope: float = Field(default=0.005, gt=0)
    stale_warning_years: float = Field(default=2, gt=0)
    sitting_month_offsets: dict[str, Annotated[float, Field(ge=0, le=1)]] | None = None
    season_ranges: list[tuple[Annotated[int, Field(ge=1, le=12)], Annotated[int, Field(ge=1, le=12)]]] | None = None


class RecencyBySubjectParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    by_subject: dict[str, RecencyRuleParams] = Field(min_length=1)


type RecencyModuleParams = RecencyRuleParams | RecencyBySubjectParams


class RegionMatchModuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["none", "province", "city", "paper_variant"]
    factors: dict[str, Annotated[float, Field(ge=0, le=1)]] = Field(min_length=1)
    zero_factor_behavior: Literal["summary_only", "exclude"] = "summary_only"


class BreakpointItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str | None = Field(default=None, min_length=1, max_length=64)
    before: str = Field(pattern=YEAR_OR_DATE_PATTERN)
    factor: float = Field(ge=0, le=1)
    subjects: list[Annotated[str, Field(min_length=1)]] = Field(min_length=1)
    reason: str | None = Field(default=None, min_length=1, max_length=60)
    verified: bool | None = None

    @model_validator(mode="after")
    def unique_subjects(self) -> BreakpointItem:
        if len(set(self.subjects)) != len(self.subjects):
            raise ValueError("Breakpoint subjects must be unique.")
        return self


class BreakpointsModuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[BreakpointItem]
    allow_enrollment_override: bool = False
    enrollment_override_factor: float = Field(default=0.4, ge=0, le=1)


class MultiSetSittingModuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    merge: Literal["mean"]
    group_keys: list[Annotated[str, Field(min_length=1)]] | None = None
    set_field: str = Field(default="set_no", min_length=1)


class VersionGateModuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    data: SafeRelJsonPath
    unknown_policy: Literal["exclude_from_scoring", "exclude_all"]
    superseded_policy: Literal["exclude_all"] = "exclude_all"
    reverify_with_current_text: bool = True


class OralExamPart(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=40)
    name: str | None = Field(default=None, min_length=1, max_length=40)
    prep_s: int = Field(default=0, ge=0)
    talk_s: int = Field(ge=5)
    follow_up_s: int | None = Field(default=None, ge=0)


class OralExamModuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    parts: list[OralExamPart] = Field(min_length=1)
    rubric: SafeRelJsonPath
    pronunciation_disclaimer: bool = True
    audio_persistence: Literal["never"] = "never"
    question_bank_unit: RecencyUnit | None = None


class RubricGradingModuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rubric: SafeRelJsonPath | None = None
    by_subject: dict[str, SafeRelJsonPath] | None = None
    max_rewrite: Literal["none", "sentence", "full"]
    require_evidence_quotes: bool = True
    support_resubmit_diff: bool = True

    @model_validator(mode="after")
    def require_rubric_source(self) -> RubricGradingModuleParams:
        if self.rubric is None and not self.by_subject:
            raise ValueError("Either rubric or by_subject must be configured.")
        return self


class SourceClozeModuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verbatim_check: Literal[True]
    segment_unit: Literal["article", "paragraph", "sentence", "stanza"] | None = None
    subjects: list[Annotated[str, Field(min_length=1)]] | None = None


class DictationModuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pause_ms: int = Field(ge=500, le=30_000)
    repeat: int = Field(ge=1, le=5)
    photo_grading: bool = True
    confirm_uncertain_chars: bool = True
    subjects: list[Annotated[str, Field(min_length=1)]] | None = None


class RecitationModuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_confidence: float = Field(gt=0, le=1)
    audio_persistence: Literal["never"] = "never"
    low_confidence_policy: Literal["mark_unclear_not_wrong"] = "mark_unclear_not_wrong"
    local_asr_required: bool = True
    subjects: list[Annotated[str, Field(min_length=1)]] | None = None


class ListeningDrillModuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    speeds: list[Annotated[float, Field(ge=0.5, le=2.0)]] = Field(min_length=1)
    sentence_split: bool
    shadowing_audio_persistence: Literal["never"] = "never"
    dictation_mode: bool = True

    @model_validator(mode="after")
    def unique_speeds(self) -> ListeningDrillModuleParams:
        if len(set(self.speeds)) != len(self.speeds):
            raise ValueError("Listening drill speeds must be unique.")
        return self


class SyllabusDiffModuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_boost: float = Field(ge=1.0, le=3.0)
    removed_weight: float = Field(ge=0.0, le=1.0)
    modified_boost: float | None = Field(default=None, ge=1.0, le=2.5)
    diff_first_in_code: Literal[True] = True


class RetakeAdvisorModuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    window_days: int = Field(ge=1, le=365)
    score_step: float | None = Field(default=None, gt=0)
    eligible_sections: list[Annotated[str, Field(min_length=1)]] | None = None
    requires_full_computer_test: bool = True


class CaseTemplateStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=32)
    label: str = Field(min_length=1, max_length=24)
    hint: str | None = Field(default=None, min_length=1, max_length=60)


class CaseTemplateModuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    steps: list[Annotated[str, Field(min_length=1, max_length=40)] | CaseTemplateStep] = Field(
        min_length=2,
        max_length=8,
    )


class SchoolCalendarModuleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    supports_custom_exams: bool = True
    default_exam_kinds: list[Annotated[str, Field(min_length=1, max_length=32)]] | None = None
    replan_on_date_change: bool = True


class TrackModulesConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recency: RecencyModuleParams
    region_match: RegionMatchModuleParams | None = None
    breakpoints: BreakpointsModuleParams | None = None
    multi_set_sitting: MultiSetSittingModuleParams | None = None
    version_gate: VersionGateModuleParams | None = None
    oral_exam: OralExamModuleParams | None = None
    rubric_grading: RubricGradingModuleParams | None = None
    source_cloze: SourceClozeModuleParams | None = None
    dictation: DictationModuleParams | None = None
    recitation: RecitationModuleParams | None = None
    listening_drill: ListeningDrillModuleParams | None = None
    syllabus_diff: SyllabusDiffModuleParams | None = None
    retake_advisor: RetakeAdvisorModuleParams | None = None
    case_template: CaseTemplateModuleParams | None = None
    school_calendar: SchoolCalendarModuleParams | None = None

    def enabled_module_ids(self) -> list[str]:
        return [
            name
            for name in self.__class__.model_fields
            if getattr(self, name) is not None
        ]


class TrackVariant(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=SLUG_PATTERN, max_length=40)
    name: str = Field(min_length=1, max_length=40)
    description: str | None = Field(default=None, min_length=1, max_length=60)
    regions: list[Annotated[str, Field(min_length=1, max_length=24)]] | None = None
    verified: bool | None = None
    sources: list[SourceEntry] | None = None


class TrackSubject(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=SUBJECT_ID_PATTERN, max_length=40)
    name: str = Field(min_length=1, max_length=32)
    full_score: float = Field(gt=0)
    score_step: float | None = Field(default=None, gt=0)
    optional: bool = False
    open_book_varies_by_region: bool = False
    rubric: str | None = Field(default=None, pattern=RUBRIC_REL_PATTERN)
    verified: bool | None = None
    note: str | None = Field(default=None, max_length=60)


class TrackExamSection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=SUBJECT_ID_PATTERN, max_length=40)
    name: str = Field(min_length=1, max_length=40)
    minutes: int = Field(ge=1, le=300)
    weight_ratio: float | None = Field(default=None, gt=0, le=1)
    full_score: float | None = Field(default=None, gt=0)
    word_count_min: int | None = Field(default=None, ge=1)
    verified: bool | None = None
    note: str | None = Field(default=None, max_length=60)


class TrackExam(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_score: float = Field(gt=0)
    score_unit: str = Field(min_length=1, max_length=40)
    passing_reference: float | None = Field(default=None, ge=0)
    norm_referenced: bool = False
    official_note: str | None = Field(default=None, max_length=60)
    verified: bool | None = None
    sections: list[TrackExamSection] = Field(min_length=1)


class TrackCalendarDate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: str = Field(pattern=ISO_DATE_PATTERN)
    end_date: str | None = Field(default=None, pattern=ISO_DATE_PATTERN)
    what: str = Field(min_length=1, max_length=60)
    region: str | None = Field(default=None, max_length=32)
    verified: bool
    source: str | None = Field(default=None, min_length=1, max_length=240)


class TrackCalendar(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["school_term", "fixed_annual", "fixed_biannual", "rolling"]
    next_cycle_hint: str | None = Field(default=None, max_length=60)
    known_dates: list[TrackCalendarDate]


class TrackUiExperience(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gamification_default: bool = True
    show_streak_breaks: bool = True
    weekly_goal_days_default: int = Field(default=4, ge=1, le=7)
    voice_first: bool = False
    read_aloud_default: bool = False
    pomodoro_work_minutes: int = Field(default=25, ge=5, le=90)
    pomodoro_break_minutes: int = Field(default=5, ge=1, le=30)
    sprint_window_days: int | None = Field(default=None, ge=7, le=90)
    peer_leaderboard_default: bool = True


class TrackPack(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str = Field(pattern=SLUG_PATTERN, min_length=2, max_length=40)
    schema_version: Literal[1]
    name: str = Field(min_length=1, max_length=40)
    subtitle: str | None = Field(default=None, min_length=1, max_length=60)
    description: str | None = Field(default=None, min_length=1, max_length=60)
    theme_band: ThemeBand
    learner_level: TrackLearnerLevel
    reserved_terms: list[Annotated[str, Field(min_length=2, max_length=40)]] = Field(min_length=1)
    grades: list[Annotated[int, Field(ge=1, le=12)]] | None
    variants: list[TrackVariant] | None
    subjects: list[TrackSubject] = Field(min_length=1)
    exam: TrackExam
    calendar: TrackCalendar
    modules: TrackModulesConfig
    interview_slots: list[InterviewSlotName] = Field(min_length=1)
    session_minutes_default: int = Field(ge=5, le=180)
    micro_check_minutes: int = Field(ge=1, le=30)
    suggested_tutors: list[Annotated[str, Field(pattern=TUTOR_ID_PATTERN)]] = Field(min_length=1)
    ui_experience: TrackUiExperience | None = None
    copy_entries: dict[
        Annotated[str, Field(pattern=COPY_KEY_PATTERN)],
        Annotated[str, Field(min_length=1, max_length=60)],
    ] = Field(alias="copy", serialization_alias="copy", min_length=1)
    sources: list[SourceEntry] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_uniqueness(self) -> TrackPack:
        if len(set(self.reserved_terms)) != len(self.reserved_terms):
            raise ValueError("reserved_terms must be unique.")
        if self.grades is not None and len(set(self.grades)) != len(self.grades):
            raise ValueError("grades must be unique.")
        if len(set(self.interview_slots)) != len(self.interview_slots):
            raise ValueError("interview_slots must be unique.")
        if len(set(self.suggested_tutors)) != len(self.suggested_tutors):
            raise ValueError("suggested_tutors must be unique.")
        return self

    def referenced_rubric_paths(self) -> list[str]:
        paths: list[str] = []
        for subject in self.subjects:
            if subject.rubric and subject.rubric not in paths:
                paths.append(subject.rubric)
        if self.modules.rubric_grading is not None:
            if self.modules.rubric_grading.rubric and self.modules.rubric_grading.rubric not in paths:
                paths.append(self.modules.rubric_grading.rubric)
            if self.modules.rubric_grading.by_subject:
                for rel in self.modules.rubric_grading.by_subject.values():
                    if rel not in paths:
                        paths.append(rel)
        if self.modules.oral_exam is not None and self.modules.oral_exam.rubric not in paths:
            paths.append(self.modules.oral_exam.rubric)
        return paths


class TrackModuleDescriptor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=80)
    category: str = Field(min_length=1, max_length=40)
    description: str = Field(min_length=1, max_length=320)
    params_schema: dict[str, Any]


class TrackModuleRegistry(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    schema_id: str | None = Field(default=None, alias="$id")
    schema_version: Literal[1]
    title: str
    description: str
    modules: dict[str, TrackModuleDescriptor] = Field(min_length=1)

    @model_validator(mode="after")
    def verify_keys_match_ids(self) -> TrackModuleRegistry:
        for key, descriptor in self.modules.items():
            if descriptor.id != key:
                raise ValueError(f"Module descriptor id {descriptor.id!r} != key {key!r}.")
        return self


class RubricScale(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min: float
    max: float
    step: float = Field(gt=0)
    unit: str = Field(min_length=1, max_length=60)


class RubricLevel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    band: str = Field(min_length=1, max_length=40)
    summary: str = Field(min_length=1, max_length=160)


class RubricDimension(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=40)
    weight_ratio: float = Field(gt=0, le=1)
    focus: str = Field(min_length=1, max_length=160)
    levels: list[RubricLevel] = Field(min_length=1)


class TrackRubric(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    id: str = Field(pattern=SLUG_PATTERN, max_length=64)
    track_id: str = Field(pattern=SLUG_PATTERN, max_length=40)
    subject_id: str = Field(min_length=1, max_length=40)
    title: str = Field(min_length=1, max_length=80)
    is_estimate: Literal[True]
    original_paraphrase: Literal[True]
    max_rewrite: Literal["none", "sentence", "full"]
    scale: RubricScale
    coaching_rules: list[Annotated[str, Field(min_length=1, max_length=160)]] = Field(min_length=1)
    dimensions: list[RubricDimension] = Field(min_length=1)
    sources: list[SourceEntry] = Field(min_length=1)

    @model_validator(mode="after")
    def verify_weights_sum_to_one(self) -> TrackRubric:
        total = sum(dim.weight_ratio for dim in self.dimensions)
        if not math.isclose(total, 1.0, abs_tol=1e-6):
            raise ValueError(f"Rubric {self.id!r} dimension weight_ratio sum is {total}, expected 1.0.")
        return self


class RuleVersionEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=SLUG_PATTERN, max_length=80)
    name: str = Field(min_length=1, max_length=120)
    aliases: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(min_length=1)
    subject_ids: list[Annotated[str, Field(min_length=1, max_length=40)]] = Field(min_length=1)
    status: RuleStatus
    effective_from: str | None = Field(default=None, pattern=ISO_DATE_PATTERN)
    effective_until: str | None = Field(default=None, pattern=ISO_DATE_PATTERN)
    replaced_by: str | None = Field(default=None, max_length=120)
    summary: str = Field(min_length=1, max_length=320)
    verified: bool
    sources: list[SourceEntry] = Field(min_length=1)


class RuleVersionTable(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    id: str = Field(pattern=SLUG_PATTERN, max_length=80)
    track_id: str = Field(pattern=SLUG_PATTERN, max_length=40)
    updated_at: str = Field(pattern=ISO_DATE_PATTERN)
    description: str = Field(min_length=1, max_length=240)
    policy: dict[RuleStatus, str]
    entries: list[RuleVersionEntry] = Field(min_length=1)


class LevelFormula(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["linear_cumulative"]
    step_xp: int = Field(gt=0)
    expression: str = Field(min_length=1)


class LevelMilestone(BaseModel):
    model_config = ConfigDict(extra="forbid")

    level: int = Field(ge=1)
    cumulative_xp: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=24)
    badge_icon: str = Field(min_length=1, max_length=40)
    milestone_unlock: str | None = None


class LevelsCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    deterministic_only: Literal[True]
    milestone_unlocked_only: Literal[True]
    formula: LevelFormula
    xp_rules: dict[str, Any]
    weekly_goal: dict[str, Any]
    streak_rules: dict[str, Any]
    levels: list[LevelMilestone] = Field(min_length=1)

    @model_validator(mode="after")
    def verify_linear_xp(self) -> LevelsCatalog:
        step = self.formula.step_xp
        for idx, item in enumerate(self.levels, start=1):
            if item.level != idx:
                raise ValueError(f"Expected sequential level {idx}, got {item.level}.")
            if item.cumulative_xp != step * item.level:
                raise ValueError(f"Level {item.level} cumulative_xp must equal {step * item.level}.")
        return self


class AchievementCondition(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric: str = Field(min_length=1, max_length=64)
    threshold: int = Field(ge=1)


class AchievementEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=SLUG_PATTERN, max_length=64)
    category: str = Field(min_length=1, max_length=32)
    title: str = Field(min_length=1, max_length=32)
    description: str = Field(min_length=1, max_length=80)
    icon: str = Field(min_length=1, max_length=40)
    collectible: bool
    theme_bands: list[ThemeBand] = Field(min_length=1)
    condition: AchievementCondition


class AchievementsCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    deterministic_only: Literal[True]
    milestone_unlocked_only: Literal[True]
    achievements: list[AchievementEntry] = Field(min_length=1)


class StickerUnlockRule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric: str = Field(min_length=1, max_length=64)
    threshold: int = Field(ge=1)
    tutor_scoped: bool


class StickerEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=SLUG_PATTERN, max_length=64)
    slot: int = Field(ge=1, le=12)
    title: str = Field(min_length=1, max_length=24)
    caption: str = Field(min_length=1, max_length=60)
    motif: str = Field(min_length=1, max_length=160)
    unlock: StickerUnlockRule


class StickersCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    deterministic_only: Literal[True]
    milestone_unlocked_only: Literal[True]
    stickers_per_tutor: int = Field(ge=1)
    milestone_ladder: list[dict[str, Any]] = Field(min_length=1)
    tutors: dict[Annotated[str, Field(pattern=TUTOR_ID_PATTERN)], list[StickerEntry]] = Field(min_length=1)

    @model_validator(mode="after")
    def verify_per_tutor_slots(self) -> StickersCatalog:
        expected_slots = list(range(1, self.stickers_per_tutor + 1))
        for tutor_id, entries in self.tutors.items():
            if len(entries) != self.stickers_per_tutor:
                raise ValueError(f"Tutor {tutor_id!r} must define {self.stickers_per_tutor} stickers.")
            if [entry.slot for entry in entries] != expected_slots:
                raise ValueError(f"Tutor {tutor_id!r} sticker slots must be 1..{self.stickers_per_tutor}.")
        return self


class FocusGrowthStage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: int = Field(ge=1)
    min_focus_blocks: int = Field(ge=0)
    label: str = Field(min_length=1, max_length=24)
    visual_state: str = Field(min_length=1, max_length=40)
    caption: str = Field(min_length=1, max_length=60)


class TutorFocusGrowth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tutor_id: str = Field(pattern=TUTOR_ID_PATTERN)
    tutor_name: str = Field(min_length=1, max_length=24)
    object_id: str = Field(pattern=SLUG_PATTERN, max_length=64)
    title: str = Field(min_length=1, max_length=32)
    visual_kind: str = Field(min_length=1, max_length=40)
    theme_token_ref: str = Field(min_length=1, max_length=32)
    stages: list[FocusGrowthStage] = Field(min_length=2)

    @model_validator(mode="after")
    def verify_monotonic_stages(self) -> TutorFocusGrowth:
        blocks = [s.min_focus_blocks for s in self.stages]
        if blocks != sorted(set(blocks)):
            raise ValueError(f"Focus growth stages for {self.tutor_id!r} must strictly increase.")
        return self


class FocusGrowthCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    deterministic_only: Literal[True]
    grants_xp: Literal[False]
    description: str = Field(min_length=1, max_length=160)
    tutors: list[TutorFocusGrowth] = Field(min_length=1)


class FestivalEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=SLUG_PATTERN, max_length=64)
    kind: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=32)
    trigger: dict[str, Any]
    collectible: Literal[False]
    grants_xp: Literal[False]
    ambient_effect: str = Field(min_length=1, max_length=48)
    ui_badge: str = Field(min_length=1, max_length=24)
    prompt_context_hint: str = Field(min_length=1, max_length=160)


class WeatherOverlay(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=SLUG_PATTERN, max_length=64)
    name: str = Field(min_length=1, max_length=32)
    collectible: Literal[False]
    grants_xp: Literal[False]
    ambient_effect: str = Field(min_length=1, max_length=48)
    prefers_reduced_motion_fallback: str = Field(min_length=1, max_length=48)
    ui_badge: str = Field(min_length=1, max_length=24)


class FestivalsCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    deterministic_only: Literal[True]
    collectible: Literal[False]
    counts_toward_collection: Literal[False]
    grants_xp: Literal[False]
    description: str = Field(min_length=1, max_length=160)
    calendar_events: list[FestivalEvent] = Field(min_length=1)
    weather_overlays: list[WeatherOverlay] = Field(min_length=1)


class RewardsCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    levels: LevelsCatalog
    achievements: AchievementsCatalog
    stickers: StickersCatalog
    focus_growth: FocusGrowthCatalog
    festivals: FestivalsCatalog


class RubricSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    path: str
    subject_id: str
    title: str
    is_estimate: bool
    max_rewrite: Literal["none", "sentence", "full"]
    scale: RubricScale
    dimension_names: list[str]


class TrackSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str
    name: str
    subtitle: str | None = None
    description: str | None = None
    theme_band: ThemeBand
    learner_level: TrackLearnerLevel
    grades: list[int] | None = None
    variants: list[TrackVariant] | None = None
    subjects: list[TrackSubject]
    calendar: TrackCalendar
    modules: list[str]
    interview_slots: list[InterviewSlotName]
    session_minutes_default: int
    micro_check_minutes: int
    suggested_tutors: list[str]
    ui_experience: TrackUiExperience | None = None
    copy_entries: dict[str, str] = Field(alias="copy", serialization_alias="copy")


class TrackListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tracks: list[TrackSummary]


class TrackDetailResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    track: TrackPack
    enabled_modules: list[str]
    rubrics: list[RubricSummary]
    has_rule_versions: bool
