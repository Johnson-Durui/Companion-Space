"""One page put down by a learner: how it is taken in, read, shown and thrown away again."""

import asyncio
import io
import json
from datetime import timedelta
from pathlib import Path

import pytest
from docx import Document
from PIL import Image, ImageDraw
from pptx import Presentation

from app.analysis.course_data import PAGE_DESK_ID
from app.api.deps import get_container
from app.core.errors import CodedValueError, ResourceNotFoundError
from app.main import create_app
from app.providers.errors import MissingRoleError, ProviderUnavailableError
from app.repositories.mixins.common import utcnow
from app.teaching.page_desk import lay_out
from fakes.page_lesson import PageModel, connect

PAGES = Path(__file__).resolve().parents[3] / "content" / "pages"
REFRACTION = (PAGES / "refraction.pdf").read_bytes()
QUESTION = "铅笔明明是直的，为什么看着断了？"


@pytest.fixture()
def container(isolated_settings):
    app = create_app(settings=isolated_settings, gateway_factory=PageModel)
    container = app.dependency_overrides[get_container]()
    yield container
    container.close()


def _photo(*, text: str = "a page") -> bytes:
    paper = Image.new("RGB", (900, 1200), "white")
    ImageDraw.Draw(paper).text((120, 200), text, fill="black")
    out = io.BytesIO()
    paper.save(out, format="PNG")
    return out.getvalue()


def _run(work):
    return asyncio.run(work)


def _with_jobs(container, work):
    async def run():
        await container.jobs.start()
        try:
            return await work()
        finally:
            while container.jobs._tasks:
                await asyncio.sleep(0.01)
            await container.jobs.aclose()
    return asyncio.run(run())


def _pages(container) -> dict:
    with container.repository.connection() as conn:
        return {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("materials", "material_pages", "chunks", "slide_decks", "plan_items", "lesson_plans", "lessons",
                          "lesson_events", "knowledge_points", "units", "item_bank", "evidence", "kp_mastery",
                          "misconceptions", "review_cards", "learning_traces", "lesson_feedback_cards")
        }


def test_a_pdf_page_shows_its_passages_and_its_picture(container):
    source = _run(container.pages.take_in("光学讲义.pdf", REFRACTION))
    assert source["kind"] == "pdf" and source["title"] == "光学讲义" and source["page_count"] == 1

    page = container.pages.page(source["material_id"], 1)
    assert page.title == "第五节 光的折射"
    assert page.readable and page.has_picture
    figure = next(passage for passage in page.passages if passage.figure)
    assert "眼睛" in figure.text and len(figure.bbox) == 4

    small = container.pages.picture(source["material_id"], 1, small=True)
    large = container.pages.picture(source["material_id"], 1)
    with Image.open(small) as thumb, Image.open(large) as full:
        assert max(thumb.size) == 360 and max(full.size) == 1600


def test_the_same_file_is_kept_once(container):
    first = _run(container.pages.take_in("a.pdf", REFRACTION))
    second = _run(container.pages.take_in("copy of a.pdf", REFRACTION))
    assert second["material_id"] == first["material_id"]
    assert len(container.analysis.data.material_rows(PAGE_DESK_ID)) == 1


def test_a_long_text_is_laid_out_on_pages_a_teacher_can_point_at():
    paragraph = "这是一句关于电流的话，用来把段落撑长。" * 40
    pages = lay_out(f"# 电流\n\n{paragraph}\n\n## 电阻\n\n{paragraph}\n\n短短一句。")

    assert len(pages) >= 2
    assert all(1 <= len(page) <= 12 for page in pages)
    assert all(len(piece) <= 320 for page in pages for piece in page)
    assert all(piece.endswith("。") or piece.startswith("#") for page in pages for piece in page)
    assert "".join("".join(page) for page in pages).count("这是一句关于电流的话") == 80


def test_lines_without_blank_lines_between_them_are_separate_places():
    assert lay_out("第一行\n第二行\n第三行") == [["第一行", "第二行", "第三行"]]


def test_pasted_text_is_a_page_with_a_title(container):
    source = _run(container.pages.take_text("刻舟求剑\n\n楚人有涉江者，其剑自舟中坠于水，遽契其舟，曰：“是吾剑之所从坠。”"))
    page = container.pages.page(source["material_id"], 1)
    assert source["kind"] == "text" and source["title"] == "刻舟求剑"
    assert page.title == "刻舟求剑"
    assert [passage.text[:4] for passage in page.passages] == ["楚人有涉"]
    assert not page.has_picture and page.readable

    with pytest.raises(CodedValueError) as short:
        _run(container.pages.take_text("？"))
    assert short.value.code == "page_text_too_short"


def test_a_slide_keeps_its_words_and_hides_the_notes_of_its_author(container):
    deck = Presentation()
    for title, body in (("电磁感应", "磁通量变化，回路中就有感应电动势"), ("楞次定律", "感应电流总要阻碍磁通量的变化")):
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = title
        slide.placeholders[1].text = body
    deck.slides[1].notes_slide.notes_text_frame.text = "这里停一下，等学生想"
    out = io.BytesIO()
    deck.save(out)

    source = _run(container.pages.take_in("lecture.pptx", out.getvalue()))
    page = container.pages.page(source["material_id"], 2)
    assert source["kind"] == "slides" and source["page_count"] == 2
    assert page.title == "楞次定律"
    assert [passage.text for passage in page.passages] == ["感应电流总要阻碍磁通量的变化"]
    assert "等学生想" not in page.text and page.notes == "这里停一下，等学生想"


def test_a_word_file_is_cut_into_pages(container):
    document = Document()
    document.add_heading("热学", 1)
    for number in range(30):
        document.add_paragraph(f"第{number}段。" + "温度是分子热运动剧烈程度的标志。" * 6)
    out = io.BytesIO()
    document.save(out)
    source = _run(container.pages.take_in("notes.docx", out.getvalue()))
    assert source["kind"] == "document" and source["page_count"] >= 2
    assert container.pages.page(source["material_id"], 1).title == "热学"


@pytest.mark.parametrize(("filename", "data", "code"), [
    ("IMG_0042.HEIC", b"ftypheic", "page_photo_heic"),
    ("page.pdf", b"not a pdf", "material_damaged"),
    ("page.zip", b"PK", "material_type_unsupported"),
    ("page.txt", b"", "material_empty"),
])
def test_what_cannot_be_read_is_refused_with_a_reason_and_leaves_nothing_behind(container, filename, data, code):
    with pytest.raises(CodedValueError) as refused:
        _run(container.pages.take_in(filename, data))
    assert refused.value.code == code
    assert container.repository.get_space(PAGE_DESK_ID) is None or container.analysis.data.material_rows(PAGE_DESK_ID) == []


def test_a_file_that_led_to_no_lesson_leaves_after_a_day(container):
    old = _run(container.pages.take_text("一段很久以前贴进来、却没有开讲的文字。"))
    with container.repository.connection() as conn:
        conn.execute(
            "UPDATE materials SET created_at = ? WHERE id = ?",
            ((utcnow() - timedelta(days=2)).isoformat(), old["material_id"]),
        )
    _run(container.pages.take_in("new.pdf", REFRACTION))
    with pytest.raises(ResourceNotFoundError):
        container.pages.source(old["material_id"])


def test_a_lesson_opens_at_once_on_a_page_with_text(container):
    connect(container, "live", "analysis")
    source = _run(container.pages.take_in("a.pdf", REFRACTION))

    lesson = _run(container.pages.open_lesson(source["material_id"], 1, question=QUESTION, passages=[2]))

    assert lesson["status"] == "ready" and lesson["lesson_id"] and not lesson["started"]
    assert lesson["question"] == QUESTION and lesson["marked"].startswith("把一支铅笔斜插进")
    row = container.repository.get_lesson(PAGE_DESK_ID, lesson["lesson_id"])
    plan = container.repository.get_lesson_plan(PAGE_DESK_ID, row["plan_item_id"])["plan"]
    assert plan["kind"] == "page" and plan["preparing"]
    assert plan["segments"][0]["keypoints"] == [QUESTION] and plan["items"] == {}
    spec = plan["deck_slides"]["1"]["slide_block_spec"]
    assert spec["has_image"] and spec["page_no"] == 1
    assert any(bullet["text"].startswith("图：") for bullet in spec["bullets"])
    # The words may be quoted in class, and the picture hangs on the wall.
    assert "入射角" in container.analysis.data.get_page(source["material_id"], 1)["markdown"]
    assert container.analysis.data.safe_path(
        container.analysis.data.get_page(source["material_id"], 1)["image_path"],
    ).is_file()


def test_a_double_click_opens_one_lesson_and_another_question_a_second_one(container):
    connect(container, "live")
    source = _run(container.pages.take_in("a.pdf", REFRACTION))

    async def twice():
        return await asyncio.gather(*(
            container.pages.open_lesson(source["material_id"], 1, question=QUESTION) for _ in range(2)
        ))

    first, second = _run(twice())
    third = _run(container.pages.open_lesson(source["material_id"], 1, question="入射角从哪儿量起？"))
    assert first["id"] == second["id"] and third["id"] != first["id"]
    with container.repository.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM knowledge_points").fetchone()[0] == 1


def test_without_a_model_nothing_is_opened(container):
    source = _run(container.pages.take_in("a.pdf", REFRACTION))
    with pytest.raises(MissingRoleError):
        _run(container.pages.open_lesson(source["material_id"], 1))
    assert container.pages.lessons() == []


def test_a_photo_needs_a_model_that_can_see(container):
    connect(container, "live")
    source = _run(container.pages.take_in("IMG_1.png", _photo()))
    assert not container.pages.page(source["material_id"], 1).readable
    with pytest.raises(CodedValueError) as refused:
        _run(container.pages.open_lesson(source["material_id"], 1))
    assert refused.value.code == "vision_model_missing"
    assert container.pages.lessons() == []


def test_a_photo_is_read_first_and_then_taught(container):
    connect(container, "live", "analysis", "vision")
    container.gateway.photo = "# 光的折射\n\n铅笔在水面处好像折断了。\n\n图：一支铅笔斜插在水里。"
    source = _run(container.pages.take_in("IMG_1.png", _photo()))
    assert source["title"] == "一张照片"

    waiting = {}

    async def work():
        waiting.update(await container.pages.open_lesson(
            source["material_id"], 1, question=QUESTION, region=(0.1, 0.1, 0.6, 0.3),
        ))

    _with_jobs(container, work)
    lesson = container.pages.lesson(waiting["id"])
    assert waiting["status"] == "reading" and waiting["lesson_id"] is None
    assert lesson["status"] == "ready" and lesson["lesson_id"]
    assert len(container.gateway.pictures) == 2, "the page and the framed part of it"
    plan = container.repository.get_lesson_plan(PAGE_DESK_ID, lesson["plan_item_id"])["plan"]
    assert plan["request"]["marked"].startswith("# 光的折射")
    assert plan["deck_slides"]["1"]["slide_block_spec"]["has_image"]
    assert container.analysis.data.get_page(source["material_id"], 1)["source"] == "vision"


@pytest.mark.parametrize(("answer", "code"), [
    ("[unreadable] [unreadable]", "page_unreadable"),
    (ProviderUnavailableError(provider="test", public_detail="down"), "page_read_failed"),
])
def test_a_photo_nobody_can_read_says_so_and_can_be_tried_again(container, answer, code):
    connect(container, "live", "vision")
    container.gateway.photo = answer
    source = _run(container.pages.take_in("IMG_1.png", _photo()))
    opened = []

    async def work():
        opened.append(await container.pages.open_lesson(source["material_id"], 1))

    _with_jobs(container, work)
    failed = container.pages.lesson(opened[0]["id"])
    assert (failed["status"], failed["error"], failed["lesson_id"]) == ("failed", code, None)

    container.gateway.photo = "铅笔在水面处好像折断了，抽出来再看还是直的。"
    container.jobs._started = False
    again = _run(container.pages.open_lesson(source["material_id"], 1))
    assert again["id"] != failed["id"] and again["status"] == "reading"
    assert [lesson["id"] for lesson in container.pages.lessons()] == [again["id"]]


def test_throwing_a_page_away_leaves_nothing(container):
    connect(container, "live", "analysis")
    source = _run(container.pages.take_in("a.pdf", REFRACTION))
    before = _pages(container)
    lesson = _run(container.pages.open_lesson(source["material_id"], 1, question=QUESTION))
    kp_id = container.repository.get_lesson_plan(PAGE_DESK_ID, lesson["plan_item_id"])["plan"]["segments"][0]["kp_id"]
    now = utcnow().isoformat()
    with container.repository.connection() as conn:
        conn.execute(
            """INSERT INTO evidence(id, space_id, kp_id, lesson_id, source, verdict, p_before, p_after, created_at)
               VALUES ('e', ?, ?, ?, 'lesson', 'incorrect', 0.2, 0.1, ?)""", (PAGE_DESK_ID, kp_id, lesson["lesson_id"], now),
        )
        conn.execute(
            "INSERT INTO kp_mastery(space_id, kp_id, p, status) VALUES (?, ?, 0.1, 'learning')", (PAGE_DESK_ID, kp_id),
        )
        conn.execute(
            """INSERT INTO misconceptions(id, space_id, kp_id, text, first_seen_at, last_seen_at)
               VALUES ('m', ?, ?, '水把铅笔压弯了', ?, ?)""", (PAGE_DESK_ID, kp_id, now, now),
        )
    folder = container.analysis.data.images_dir(PAGE_DESK_ID, source["material_id"])
    assert folder.is_dir()

    container.pages.discard(lesson["id"])

    assert container.pages.lessons() == [] and not folder.exists()
    assert _pages(container) == {**dict.fromkeys(before, 0)}


def test_throwing_one_lesson_away_keeps_the_other_lesson_on_the_same_page(container):
    connect(container, "live")
    source = _run(container.pages.take_in("a.pdf", REFRACTION))
    first = _run(container.pages.open_lesson(source["material_id"], 1, question=QUESTION))
    second = _run(container.pages.open_lesson(source["material_id"], 1, question="入射角从哪儿量起？"))
    container.pages.discard(first["id"])
    assert [lesson["id"] for lesson in container.pages.lessons()] == [second["id"]]
    assert container.pages.page(source["material_id"], 1).title


def test_a_page_can_become_a_course(container):
    connect(container, "live")
    source = _run(container.pages.take_in("光学讲义.pdf", REFRACTION))
    lesson = _run(container.pages.open_lesson(source["material_id"], 1, question=QUESTION))
    course = _run(container.pages.as_course(lesson["id"]))
    assert course.name == "光学讲义" and course.kind == "course"
    assert [entry.id for entry in container.analysis.data.courses()] == [course.id]
    material, = container.analysis.data.material_rows(course.id)
    assert container.analysis.data.original(material).read_bytes() == REFRACTION


def test_the_desk_is_reached_through_the_app(client, owner_token):
    headers = {"Authorization": f"Bearer {owner_token}"}
    sent = client.post("/api/v2/pages", headers=headers, files={"file": ("a.pdf", REFRACTION, "application/pdf")})
    assert sent.status_code == 201, sent.text
    material_id = sent.json()["material_id"]

    page = client.get(f"/api/v2/pages/{material_id}/1", headers=headers).json()
    assert page["title"] == "第五节 光的折射" and page["passages"][0]["number"] == 1
    picture = client.get(f"/api/v2/pages/{material_id}/1/picture?size=small", headers=headers)
    assert picture.headers["content-type"] == "image/jpeg" and picture.content[:2] == b"\xff\xd8"

    refused = client.post(f"/api/v2/pages/{material_id}/1/lesson", headers=headers, json={"question": QUESTION})
    assert refused.status_code == 424 and refused.json()["code"] == "model_role_missing"
    assert client.get("/api/v2/page-lessons", headers=headers).json()["lessons"] == []

    for path in (f"/api/v2/pages/{material_id}/2", "/api/v2/pages/elsewhere/1", "/api/v2/page-lessons/none"):
        assert client.get(path, headers=headers).status_code == 404
    assert client.post("/api/v2/pages/text", json={"text": "没有登录也想放一页进来"}).status_code == 401
    assert client.post(
        f"/api/v2/pages/{material_id}/1/lesson", headers=headers, json={"region": [0.5, 0.5, 0.4, 0.9]},
    ).status_code == 422
    assert client.get("/api/v2/courses", headers=headers).json() == []


def test_a_page_of_another_course_is_not_on_the_desk(container):
    from app.analysis.models import CourseInput, MaterialMetadata

    course = container.analysis.data.create_course(CourseInput(name="物理"))
    stored, = container.analysis.data.store_uploads(
        course.id, [("a.pdf", REFRACTION, MaterialMetadata(role="textbook"), "", 1)],
    )
    _run(container.pages.take_text("桌上只有这一段文字，别的课的东西不在这里。"))
    with pytest.raises(ResourceNotFoundError):
        container.pages.page(stored.id, 1)


def test_the_words_the_learner_framed_are_found(container):
    connect(container, "live")
    source = _run(container.pages.take_in("a.pdf", REFRACTION))
    page = container.pages.page(source["material_id"], 1)
    formula = next(passage for passage in page.passages if "sin" in passage.text)
    left, top, right, bottom = formula.bbox
    lesson = _run(container.pages.open_lesson(
        source["material_id"], 1, region=(left - 0.02, top - 0.005, right + 0.02, bottom + 0.005),
    ))
    assert "sin" in lesson["marked"]
    assert json.loads(json.dumps(lesson))["question"] == ""


def test_the_same_text_and_the_same_photo_are_kept_once(container):
    text = "刻舟求剑的人在船上刻了记号，船走了，剑没有走。"
    assert _run(container.pages.take_text(text)) == _run(container.pages.take_text(text))
    photo = _photo()
    first = _run(container.pages.take_in("IMG_1.png", photo))
    assert _run(container.pages.take_in("IMG_2.png", photo))["material_id"] == first["material_id"]


def test_the_desk_stays_out_of_the_courses_and_their_dashboard(client, owner_token):
    headers = {"Authorization": f"Bearer {owner_token}"}
    created = client.post("/api/v2/courses", headers=headers, json={"name": "物理"}).json()
    client.post("/api/v2/pages/text", headers=headers, json={"text": "一段文字，放在桌上，不属于任何一门课。"})

    assert [course["id"] for course in client.get("/api/v2/courses", headers=headers).json()] == [created["id"]]
    dashboard = client.get("/api/v2/courses/dashboard", headers=headers)
    assert dashboard.status_code == 200
    assert "随手一页" not in dashboard.text and PAGE_DESK_ID not in dashboard.text


@pytest.mark.parametrize(
    ("name", "title"),
    [("refraction", "光的折射"), ("conditional-probability", "条件概率"), ("carving-the-boat", "刻舟求剑")],
)
def test_the_three_pages_that_come_with_the_app_can_be_opened(container, name, title) -> None:
    assert (name, title) in [(page["name"], page["title"]) for page in container.pages.samples()]
    source = _run(container.pages.take_sample(name))
    assert (source["kind"], source["title"], source["page_count"]) == ("pdf", title, 1)
    assert container.pages.page(source["material_id"], 1).readable
    assert _run(container.pages.take_sample(name))["material_id"] == source["material_id"]


def test_only_pages_that_come_with_the_app_can_be_asked_for(container) -> None:
    for name in ("unknown", "../pages/refraction"):
        with pytest.raises(ResourceNotFoundError):
            _run(container.pages.take_sample(name))


def test_a_short_first_sentence_can_be_marked_and_a_heading_is_left_out(container) -> None:
    second = "所以水里的东西看起来比实际的浅，铅笔像在水面处折断了。"
    for first, passages in (("光从水中斜射入空气时，折射角大于入射角。", 2), ("光的折射", 1)):
        source = _run(container.pages.take_text(f"{first}\n\n{second}"))
        assert len(container.pages.page(source["material_id"], 1).passages) == passages
