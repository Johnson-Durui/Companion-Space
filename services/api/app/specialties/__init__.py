"""Track-driven specialty learning modules (G7a, G7b, G7c)."""

from app.specialties.case_template import build_case_template
from app.specialties.dictation import (
    create_dictation_session,
    grade_dictation_session,
    list_dictation_sessions,
)
from app.specialties.error_print import build_printable_error_book, render_qr_svg
from app.specialties.homework_check import (
    check_homework,
    evaluate_teach_back,
    revise_homework_item,
)
from app.specialties.listening_drill import (
    create_listening_drill,
    list_listening_drills,
    update_listening_progress,
)
from app.specialties.oral_exam import (
    finish_oral_exam,
    list_oral_exam_sessions,
    start_oral_exam,
    submit_oral_turn,
)
from app.specialties.recitation import (
    align_recitation_tokens,
    confirm_recitation_result,
    evaluate_recitation,
    get_recitation_model_status,
    list_recitation_results,
)
from app.specialties.retake_advisor import analyze_retake_roi
from app.specialties.rubric_grading import grade_with_rubric, list_essay_reviews
from app.specialties.source_cloze import (
    generate_source_cloze_cards,
    split_source_clauses,
    validate_cloze_verbatim,
)
from app.specialties.syllabus_diff import (
    apply_syllabus_diff_weights,
    compute_syllabus_text_diff,
    create_syllabus_diff,
    list_syllabus_diffs,
)

__all__ = [
    "align_recitation_tokens",
    "analyze_retake_roi",
    "apply_syllabus_diff_weights",
    "build_case_template",
    "build_printable_error_book",
    "check_homework",
    "compute_syllabus_text_diff",
    "confirm_recitation_result",
    "create_dictation_session",
    "create_listening_drill",
    "create_syllabus_diff",
    "evaluate_recitation",
    "evaluate_teach_back",
    "finish_oral_exam",
    "generate_source_cloze_cards",
    "get_recitation_model_status",
    "grade_dictation_session",
    "grade_with_rubric",
    "list_dictation_sessions",
    "list_essay_reviews",
    "list_listening_drills",
    "list_oral_exam_sessions",
    "list_recitation_results",
    "list_syllabus_diffs",
    "render_qr_svg",
    "revise_homework_item",
    "split_source_clauses",
    "start_oral_exam",
    "submit_oral_turn",
    "update_listening_progress",
    "validate_cloze_verbatim",
]
