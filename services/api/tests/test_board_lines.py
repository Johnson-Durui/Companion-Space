import asyncio
import json

import pytest

from app.api.deps import get_container
from app.main import create_app
from app.teaching.lsp_parser import LspEvent
from app.teaching.runtime import LessonRuntime
from app.teaching.validators import board_lines, validate_board
from fakes.teaching import LessonTestGateway
from test_teaching_storage import _seed_plan

SLIDE = {
    "id": "slide_main", "type": "slide", "title": "水里的铅笔",
    "content": json.dumps({
        "slide_no": 1, "title": "水里的铅笔",
        "bullets": [{"text": "光从水里进入空气时改变方向"}, {"text": "眼睛沿直线往回找"}],
    }, ensure_ascii=False),
}


def _points_at(block: dict, line: int) -> bool:
    return validate_board(LspEvent("point", {"target": f"b1.{line}"}), {"b1": dict(block)})


@pytest.mark.parametrize(("block", "lines"), [
    ({"type": "text", "content": "第一行\n\n第二行\n   \n第三行"}, ["第一行", "第二行", "第三行"]),
    ({"type": "code", "content": "a = 1\n\nprint(a)"}, ["a = 1", "", "print(a)"]),
    (SLIDE, ["光从水里进入空气时改变方向", "眼睛沿直线往回找"]),
    ({"type": "slide", "content": "not json"}, []),
])
def test_a_line_number_means_the_line_that_the_page_shows(block, lines):
    assert board_lines(block) == lines
    for number in range(1, len(lines) + 1):
        assert _points_at(block, number)
    assert not _points_at(block, max(len(lines), 1) + 1)


def test_the_tutor_can_explain_the_second_point_of_a_page_again(isolated_settings):
    app = create_app(settings=isolated_settings, gateway_factory=LessonTestGateway)
    container = app.dependency_overrides[get_container]()
    repository = container.repository
    with repository.connection() as conn:
        _seed_plan(conn, "course", "plan-item")
    repository.save_lesson_plan("course", "plan-item", plan={
        "title": "水里的铅笔", "items": {},
        "segments": [{
            "id": "s1", "kp_id": "kp1", "keypoints": ["光在水面改变方向"], "checks": [],
            "approaches": [{"kind": "visual", "keypoint": "all", "outline": "画出光线"}],
        }],
    })
    lesson = repository.create_or_resume_lesson(
        "course", "plan-item", state={"stage": "teaching", "kp_cursor": 1}, board={"slide_main": dict(SLIDE)},
    )

    async def run():
        runtime = LessonRuntime(repository, container.gateway, "course", lesson["id"])
        return await runtime.step({
            "type": "quick_action", "kind": "confused", "selected_target": {"block_id": "slide_main", "line": 2},
        })

    try:
        recorded = asyncio.run(run())
    finally:
        container.close()
    assert [row["data"] for row in recorded if row["type"] == "point"] == [{"target": "slide_main.2"}]
    assert '"selected_passage": "眼睛沿直线往回找"' in container.gateway.prompts[0]
