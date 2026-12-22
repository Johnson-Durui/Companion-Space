from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

MaterialRole = Literal["textbook", "slides", "notes", "exam", "exercise", "syllabus"]
SourceKind = Literal["past_paper", "practice_exam", "practice", "homework", "error_set", "own_exam"]
Importance = Literal["core", "important", "peripheral"]
RuleStatus = Literal["current", "superseded", "unknown"]
ErrorCategory = Literal["concept", "calculation", "reading", "method", "careless", "time"]

SOURCE_KIND_TO_ROLE: dict[str, MaterialRole | None] = {
    "past_paper": "exam",
    "practice_exam": "exercise",
    "practice": "exercise",
    "homework": "exercise",
    "error_set": "exercise",
    "own_exam": None,
}


def map_source_kind_to_role(source_kind: str | None) -> MaterialRole | None:
    if source_kind is None:
        return None
    if source_kind not in SOURCE_KIND_TO_ROLE:
        raise ValueError(f"Unsupported source_kind: {source_kind!r}")
    return SOURCE_KIND_TO_ROLE[source_kind]


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CourseInput(RequestModel):
    name: str = Field(min_length=1, max_length=120)
    goal: str = Field(default="", max_length=2000)


class CourseCreateInput(CourseInput):
    draft_id: UUID | None = None


class Course(BaseModel):
    id: str
    name: str
    goal: str
    kind: Literal["course", "pages"] = "course"
    brief: dict | None = None
    track_id: str | None = None
    subject_id: str | None = None


class MaterialMetadata(RequestModel):
    role: MaterialRole | None = None
    source_kind: SourceKind | None = None
    year: int | None = Field(default=None, ge=1, le=9999)
    exam_name: str | None = Field(default=None, max_length=120)
    has_answers: bool | None = None
    region: str | None = Field(default=None, max_length=64)
    paper_variant: str | None = Field(default=None, max_length=64)
    sitting: str | None = Field(default=None, max_length=32)
    set_no: str | None = Field(default=None, max_length=32)


class NoteInput(MaterialMetadata):
    title: str = Field(min_length=1, max_length=120)
    content: str = Field(min_length=1)


class CourseMaterial(BaseModel):
    id: str
    filename: str
    title: str
    role: MaterialRole
    source_kind: SourceKind | None = None
    year: int | None = None
    exam_name: str | None = None
    has_answers: bool | None = None
    region: str | None = None
    paper_variant: str | None = None
    sitting: str | None = None
    set_no: str | None = None
    page_count: int = 0
    scanned_pages: int = 0
    parse_status: Literal["pending", "parsed", "needs_vision", "failed"]
    error: str | None = None


class PageData(BaseModel):
    markdown: str
    source: str
    quality: float
    has_image: bool


class SourceRef(BaseModel):
    material_id: str
    page_no: int


class ExamStats(BaseModel):
    n_items: int
    score_share: float
    recency_weight: float
    trend: str
    types: dict[str, int]
    novel_flags: list[str]
    weight: float


class KnowledgePoint(BaseModel):
    id: str
    name: str
    summary: str
    importance: Importance
    difficulty: int
    kind: str
    formula: str | None = None
    source_refs: list[SourceRef] = Field(default_factory=list)
    prerequisite_ids: list[str] = Field(default_factory=list)
    assumed: bool = False
    stats: ExamStats | None = None


class CourseUnit(BaseModel):
    id: str
    title: str
    knowledge_points: list[KnowledgePoint]


class CourseMap(BaseModel):
    units: list[CourseUnit]
    brief: dict | None
    warnings: list[str]
    has_exams: bool


class PointUpdate(RequestModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    importance: Importance | None = None
    prerequisite_ids: list[str] | None = Field(default=None, max_length=200)
    merge_into: str | None = None
    deleted: bool = False


class ExamItem(BaseModel):
    id: str
    no: str
    type: str
    stem: str
    options: dict[str, str]
    answer: str | None = None
    solution: str | None = None
    score: float | None = None
    answer_status: str
    page_refs: list[SourceRef]
    kp_ids: list[str]
    exam_name: str | None = None
    year: int | None = None
    source_kind: str | None = None
    region: str | None = None
    paper_variant: str | None = None
    sitting: str | None = None
    set_no: str | None = None
    rule_refs: list[dict[str, Any]] = Field(default_factory=list)
    rule_status: RuleStatus = "current"


class PaperWeightBreakdown(BaseModel):
    paper_id: str
    name: str
    source_kind: str
    year: int | None = None
    sitting: str | None = None
    set_no: str | None = None
    region: str | None = None
    paper_variant: str | None = None
    time_value: float | None = None
    time_label: str | None = None
    delta: float | None = None
    recency_factor: float = 0.0
    region_factor: float = 1.0
    breakpoint_factor: float = 1.0
    effective_weight: float = 0.0
    unit_key: str | None = None
    unit_size: int = 1
    item_count: int = 0
    included_in_weights: bool = True
    exclusion_reason: str | None = None


class ExamReportKp(BaseModel):
    kp_id: str
    name: str
    importance: Importance
    weight: float
    score_share: float
    recency_weight: float
    n_items: int
    trend: str
    types: dict[str, int] = Field(default_factory=dict)
    novel_flags: list[str] = Field(default_factory=list)
    source_refs: list[SourceRef] = Field(default_factory=list)


class NovelPatternEntry(BaseModel):
    kp_id: str
    kp_name: str
    novel_types: list[str]
    weight: float


class ImprovementItem(BaseModel):
    kp_id: str
    kp_name: str
    weight: float
    mastery: float
    leverage: float
    status: str = "unseen"
    trend: str = "unknown"


class ExamReport(BaseModel):
    course_id: str
    track_id: str | None = None
    subject_id: str | None = None
    weighting_mode: Literal["legacy", "track"]
    prior_share: float = 0.3
    stale_papers: bool = False
    summary_metadata: dict[str, Any] = Field(default_factory=dict)
    formula: dict[str, Any] = Field(default_factory=dict)
    papers: list[PaperWeightBreakdown] = Field(default_factory=list)
    top_kps: list[ExamReportKp] = Field(default_factory=list)
    rising_kps: list[ExamReportKp] = Field(default_factory=list)
    falling_kps: list[ExamReportKp] = Field(default_factory=list)
    novel_patterns: list[NovelPatternEntry] = Field(default_factory=list)
    breakpoint_notes: list[dict[str, Any]] = Field(default_factory=list)
    region_notes: list[dict[str, Any]] = Field(default_factory=list)
    improvement_list: list[ImprovementItem] = Field(default_factory=list)
    source_provenance: list[dict[str, Any]] = Field(default_factory=list)
