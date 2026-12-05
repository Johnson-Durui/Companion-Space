from __future__ import annotations

import asyncio
from io import BytesIO
import json
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from app.analysis.documents import DocumentParser
from app.api.deps import get_container
from app.core.config import Settings
from app.llm.gateway import LLMGateway
from app.main import create_app
from app.providers.base import StreamChunk
from app.repositories.mixins.common import utcnow
from app.services import provider_registry
from app.teaching.lsp_parser import LspEvent, LspParser
from app.teaching.runtime import LessonRuntime
from app.teaching.validators import validate_board
from fakes.fake_llm import Script, ScriptedProvider


def _png_bytes(color: str = "navy") -> bytes:
    buf = BytesIO()
    Image.new("RGB", (64, 48), color).save(buf, format="PNG")
    return buf.getvalue()


def _build_rich_pptx_bytes(tmp_path: Path) -> bytes:
    img_path = tmp_path / "embed.png"
    img_path.write_bytes(_png_bytes("teal"))

    prs = Presentation()
    # Slide 1: concise cover slide (< 50 chars digital text) + speaker notes
    s1 = prs.slides.add_slide(prs.slide_layouts[5])
    s1.shapes.title.text = "Linear Algebra"
    s1_notes = s1.notes_slide.notes_text_frame
    assert s1_notes is not None
    s1_notes.text = "Welcome to eigenvalues and eigenvectors."

    # Slide 2: hierarchical bullets + table + embedded picture + speaker notes
    s2 = prs.slides.add_slide(prs.slide_layouts[1])
    s2.shapes.title.text = "Eigenvalue Equation"
    body_tf = s2.placeholders[1].text_frame
    body_tf.clear()
    p0 = body_tf.paragraphs[0]
    p0.text = "Nonzero vector v satisfies A v = lambda v"
    p0.level = 0
    p1 = body_tf.add_paragraph()
    p1.text = "Characteristic equation det(A - lambda I) = 0"
    p1.level = 1

    # Add a grouped shape containing extra callout text to test recursive group traversal
    group = s2.shapes.add_group_shape()
    grouped_box = group.shapes.add_textbox(Inches(0.8), Inches(3.2), Inches(4.2), Inches(0.8))
    grouped_box.text_frame.text = "Trace equals sum of eigenvalues"

    tbl = s2.shapes.add_table(2, 2, Inches(5.2), Inches(1.8), Inches(3.5), Inches(1.2)).table
    tbl.cell(0, 0).text = "Matrix"
    tbl.cell(0, 1).text = "Determinant"
    tbl.cell(1, 0).text = "Diagonal"
    tbl.cell(1, 1).text = "Product of entries"

    s2.shapes.add_picture(str(img_path), Inches(5.4), Inches(3.4), width=Inches(1.8))
    s2_notes = s2.notes_slide.notes_text_frame
    assert s2_notes is not None
    s2_notes.text = "Emphasize nonzero vector requirement."

    out = BytesIO()
    prs.save(out)
    return out.getvalue()


def _seed_course(repository, *, title: str = "Linear Algebra 101") -> tuple[str, str]:
    space_id = f"sp_{uuid4().hex[:10]}"
    kp_id = f"kp_{uuid4().hex[:10]}"
    mat_id = f"mat_{uuid4().hex[:10]}"
    now = utcnow().isoformat()

    with repository.connection() as conn:
        conn.execute(
            """INSERT INTO study_spaces (id, name, topic, goal, created_at, updated_at)
               VALUES (?, ?, 'Eigenvalues', 'Master spectral decomposition', ?, ?)""",
            (space_id, title, now, now),
        )
        conn.execute(
            """INSERT INTO materials (
                   id, space_id, title, kind, filename, storage_path,
                   role, parse_status, created_at, updated_at
               ) VALUES (?, ?, 'Lecture Notes', 'document', 'notes.md', 'notes.md', 'notes', 'ready', ?, ?)""",
            (mat_id, space_id, now, now),
        )
        conn.execute(
            """INSERT INTO chunks (
                   id, space_id, material_id, page_no, title, locator,
                   sparse_terms, dense_vector, metadata_json, content, created_at
               ) VALUES (?, ?, ?, 1, 'Eigenvalues', 'p.1',
                         'eigenvalue eigenvector determinant trace', '[]', '{}',
                         'An eigenvector v of matrix A is a nonzero vector such that Av = lambda v, where det(A - lambda I) = 0.',
                         ?)""",
            (f"chk_{uuid4().hex[:10]}", space_id, mat_id, now),
        )
        conn.execute(
            """INSERT INTO knowledge_points (
                   id, space_id, name, norm_name, kind, summary, importance, difficulty,
                   ord, source_refs_json, status, created_at, updated_at
               ) VALUES (?, ?, 'Eigenvalues and Eigenvectors', 'eigenvalues and eigenvectors', 'concept',
                         'Definition Av = lambda v and characteristic polynomial det(A - lambda I) = 0.',
                         'core', 2, 1, ?, 'active', ?, ?)""",
            (
                kp_id,
                space_id,
                json.dumps([{"material_id": mat_id, "page_no": 1}]),
                now,
                now,
            ),
        )
        conn.execute(
            """INSERT INTO course_enrollment (space_id, enrollment_json, interview_status, placement_status, updated_at)
               VALUES (?, ?, 'done', 'done', ?)""",
            (space_id, json.dumps({"self_level": "basic", "session_minutes": 25}), now),
        )
    return space_id, kp_id


def test_pptx_parser_extracts_structured_slides_group_shapes_and_renders_previews(
    tmp_path: Path,
) -> None:
    pptx_file = tmp_path / "algebra.pptx"
    pptx_file.write_bytes(_build_rich_pptx_bytes(tmp_path))
    img_dir = tmp_path / "rendered-pages"

    parsed = DocumentParser().parse(pptx_file, page_image_dir=img_dir)

    # Concise Slide 1 ("Linear Algebra", < 50 chars) must NOT be marked needs_vision or dropped!
    assert len(parsed.pages) == 2
    assert parsed.pages[0].quality > 0
    assert parsed.pages[0].source == "text"
    assert 1 not in parsed.needs_vision_pages

    # Preview images rendered deterministically via PIL for EVERY slide
    for idx, page in enumerate(parsed.pages, start=1):
        preview_path = Path(page.image_path or "")
        assert preview_path.is_file(), f"Missing preview image for slide {idx}"
        assert preview_path.name == f"page-{idx:04d}.jpg"
        with Image.open(preview_path) as im:
            assert im.width <= 1280
            assert im.height > 100

    # Structured slides verify separated speaker_notes, bullet levels, recursive group text, tables & images
    assert len(parsed.slides) == 2
    s1, s2 = parsed.slides[0], parsed.slides[1]
    assert s1.title == "Linear Algebra"
    assert s1.speaker_notes == "Welcome to eigenvalues and eigenvectors."
    assert all("Welcome to eigenvalues" not in b.text for b in s1.bullets)

    assert s2.title == "Eigenvalue Equation"
    assert s2.speaker_notes == "Emphasize nonzero vector requirement."
    bullet_texts = [(b.text, b.level) for b in s2.bullets]
    assert ("Nonzero vector v satisfies A v = lambda v", 0) in bullet_texts
    assert ("Characteristic equation det(A - lambda I) = 0", 1) in bullet_texts
    assert any("Trace equals sum of eigenvalues" in t for t, _ in bullet_texts)
    assert len(s2.tables) == 1
    assert "| Matrix | Determinant |" in s2.tables[0]
    assert len(s2.images) == 1
    assert all(0.0 <= coord <= 1.0 for el in s2.elements for coord in el.bbox)


def test_lsp_parser_and_validators_support_slide_blocks_and_slide_step() -> None:
    parser = LspParser()
    spec_json = json.dumps(
        {
            "slide_no": 2,
            "total_slides": 5,
            "title": "Eigenvalue Equation",
            "bullets": [
                {"text": "Definition A v = lambda v", "level": 0},
                {"text": "Characteristic polynomial", "level": 1},
            ],
            "takeaways": ["Eigenvectors must be nonzero"],
        }
    )
    stream = (
        f'<board id="slide_main" op="add" type="slide" title="Eigenvalue Equation">{spec_json}</board>'
        '<slide_step slide="2" bullet="2" target="slide_main" bbox="0.1,0.2,0.8,0.6"/>'
        '<say seg="1" emotion="warm">Look at the second bullet.</say>'
    )
    events = parser.feed(stream) + parser.finish()
    types = [ev.type for ev in events]
    assert types == ["board", "slide_step", "say"]

    blocks: dict = {}
    assert validate_board(events[0], blocks) is True
    assert "slide_main" in blocks

    assert validate_board(events[1], blocks) is True
    updated_spec = json.loads(blocks["slide_main"]["content"])
    assert updated_spec["slide_no"] == 2
    assert updated_spec["active_bullet"] == 2
    assert updated_spec["spotlight_bbox"] == [0.1, 0.2, 0.8, 0.6]

    assert (
        validate_board(
            LspEvent("board", {"op": "add", "id": "slide_bad", "type": "slide", "content": "not-json"}),
            blocks,
        )
        is False
    )
    assert validate_board(LspEvent("slide_step", {"slide": 0}), blocks) is False


def test_deck_upload_analyze_generate_export_isolation_and_live_lecturing(
    isolated_settings: Settings,
    tmp_path: Path,
    monkeypatch,
) -> None:
    app = create_app()
    client = TestClient(app, base_url="http://127.0.0.1:8000", client=("127.0.0.1", 51000))
    container = get_container()
    container.vault.bootstrap()
    token = container.vault.issue_owner_token()
    headers = {"Authorization": f"Bearer {token}"}

    course_a, kp_a = _seed_course(container.repository, title="Linear Algebra A")
    course_b, kp_b = _seed_course(container.repository, title="Linear Algebra B")

    # 1. Unauthenticated requests rejected (G-I10)
    unauth = client.get(f"/api/v2/courses/{course_a}/decks")
    assert unauth.status_code in {401, 403}

    # 2. Upload .pptx to Course A and verify slide preview image endpoint returns 200 image/jpeg
    pptx_bytes = _build_rich_pptx_bytes(tmp_path)
    upload_res = client.post(
        f"/api/v2/courses/{course_a}/decks/upload",
        files={
            "file": (
                "eigen_ slides.pptx",
                pptx_bytes,
                "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            )
        },
        data={"title": "Eigenvalues Deck"},
        headers=headers,
    )
    assert upload_res.status_code == 201, upload_res.text
    uploaded_deck = upload_res.json()
    deck_id = uploaded_deck["id"]
    material_id = uploaded_deck["material_id"]
    assert uploaded_deck["origin"] == "uploaded"
    assert uploaded_deck["slide_count"] == 2
    assert uploaded_deck["slides"][0]["image_url"] == f"/api/v2/materials/{material_id}/pages/1/image"

    img_res = client.get(f"/api/v2/materials/{material_id}/pages/1/image", headers=headers)
    assert img_res.status_code == 200
    assert img_res.headers["content-type"].startswith("image/jpeg")

    # 3. Cross-space isolation check (Course B cannot read/modify Course A's deck)
    cross_res = client.get(f"/api/v2/courses/{course_b}/decks/{deck_id}", headers=headers)
    assert cross_res.status_code == 404
    assert cross_res.json()["code"] == "deck_not_found"

    # 4. Configure ScriptedProvider for:
    #    - analyze_slide_deck (1 <deck_analysis> + 2 blind verify passes on item 1 [accept] + 2 blind passes on item 2 [reject])
    #    - generate_teaching_deck on Course B (when user has NO PPT!)
    #    - live LessonRuntime.step (beat 1 on slide 1, then EXPLAIN_SLIDE beat 2 on slide 2)
    analysis_payload = json.dumps(
        {
            "overview": "Covers eigenvalue definition, characteristic polynomial, and trace property.",
            "teaching_arc": "Motivation -> Equation -> Check",
            "estimated_minutes": 18,
            "slides": [
                {
                    "slide_no": 1,
                    "kp_ids": [kp_a],
                    "teaching_goal": "Orient the student to spectral ideas.",
                    "narration_points": ["Introduce why A v = lambda v simplifies matrix powers."],
                    "key_takeaways": ["Eigenvectors keep their direction under A."],
                    "misconception_callouts": [],
                    "spotlight_cues": [{"bullet_index": 1, "gesture": "point", "note": "Title focus"}],
                    "check_items": [],
                },
                {
                    "slide_no": 2,
                    "kp_ids": [kp_a],
                    "teaching_goal": "Derive det(A - lambda I) = 0.",
                    "narration_points": [
                        "Rewrite A v = lambda v as (A - lambda I)v = 0.",
                        "Nonzero v requires singular matrix A - lambda I.",
                    ],
                    "key_takeaways": ["Eigenvalues are roots of det(A - lambda I) = 0."],
                    "misconception_callouts": ["The zero vector is never an eigenvector."],
                    "spotlight_cues": [{"bullet_index": 2, "gesture": "point", "note": "Determinant"}],
                    "check_items": [
                        {
                            "type": "choice",
                            "stem": "Can the zero vector be an eigenvector of matrix A?",
                            "options": {"A": "No, eigenvectors must be nonzero", "B": "Yes, for lambda = 0"},
                            "answer": "A",
                            "solution": "By definition v != 0.",
                            "fallback_hints": {
                                "1": "Recall the definition of an eigenvector.",
                                "2": "Check whether a direction is defined at the origin.",
                            },
                        },
                        {
                            "type": "choice",
                            "stem": "Ambiguous unverified question?",
                            "options": {"A": "Option 1", "B": "Option 2"},
                            "answer": "A",
                            "solution": "Contradicted by verifier.",
                            "fallback_hints": {
                                "1": "Think carefully.",
                                "2": "Re-read the question.",
                            },
                        },
                    ],
                },
            ],
        }
    )
    solve_item1 = (
        "<solve><answer>No, eigenvectors must be nonzero</answer>"
        "<confidence>high</confidence><valid>true</valid><reason>Exact</reason></solve>"
    )
    solve_invalid = (
        "<solve><answer>INVALID</answer>"
        "<confidence>low</confidence><valid>false</valid><reason>Ambiguous</reason></solve>"
    )
    solve_gen_item = (
        "<solve><answer>3</answer>"
        "<confidence>high</confidence><valid>true</valid><reason>Exact</reason></solve>"
    )

    generated_deck_payload = json.dumps(
        {
            "title": "AI Generated Spectral Deck",
            "overview": "Structured teaching slides synthesized directly from course notes.",
            "estimated_minutes": 15,
            "slides": [
                {
                    "slide_no": 1,
                    "title": "What Is an Eigenvector?",
                    "subtitle": "Geometric intuition",
                    "layout_kind": "bullet",
                    "kp_ids": [kp_b],
                    "bullets": [
                        {"text": "Matrix A stretches v without rotating its line", "level": 0},
                        {"text": "Scale factor is eigenvalue lambda", "level": 1},
                    ],
                    "tables": [],
                    "speaker_notes": "Use 2D scaling visual analogy.",
                    "narration_points": ["Start from pure stretching along axes."],
                    "key_takeaways": ["Av = lambda v with v != 0."],
                    "misconception_callouts": ["Zero vector is excluded."],
                    "spotlight_cues": [{"bullet_index": 1, "gesture": "point", "note": "Stretch"}],
                    "check_items": [
                        {
                            "type": "choice",
                            "stem": "If A v = 3 v for nonzero v, what is the eigenvalue?",
                            "options": {"A": "3", "B": "0"},
                            "answer": "A",
                            "solution": "The scalar factor multiplying v is 3.",
                            "fallback_hints": {
                                "1": "Compare A v = lambda v with the given equation.",
                                "2": "Identify the scalar factor in front of v.",
                            },
                        }
                    ],
                },
                {
                    "slide_no": 2,
                    "title": "Characteristic Polynomial",
                    "subtitle": "Algebraic criterion",
                    "layout_kind": "two_column",
                    "kp_ids": [kp_b],
                    "bullets": [
                        {"text": "Solve det(A - lambda I) = 0", "level": 0},
                    ],
                    "tables": ["| Size | Degree |\n| --- | --- |\n| 2x2 | Quadratic |"],
                    "speaker_notes": "Show 2x2 determinant formula.",
                    "narration_points": ["Connect singular matrix to determinant zero."],
                    "key_takeaways": ["Roots of det(A - lambda I) give eigenvalues."],
                    "misconception_callouts": [],
                    "spotlight_cues": [],
                    "check_items": [],
                },
            ],
        }
    )

    live_beat_1 = (
        '<slide_step slide="1" bullet="1" target="slide_main"/>'
        '<say seg="1" emotion="warm">Let us start on slide 1 with the core idea of eigenvalues.</say>'
    )
    live_beat_2 = (
        '<slide_step slide="2" bullet="2" target="slide_main"/>'
        '<board id="deriv_1" op="add" type="math" title="Determinant Condition">\\det(A - \\lambda I) = 0</board>'
        '<say seg="1" emotion="focused">Now on slide 2, look at bullet 2 and the determinant equation.</say>'
    )

    provider = ScriptedProvider(
        # analyze_slide_deck (Course A: deck_analysis + item 1 blind solve [accept] + item 2 invalid solve [reject]):
        Script((StreamChunk(text=f"<deck_analysis>{analysis_payload}</deck_analysis>", finish_reason="stop"),)),
        Script((StreamChunk(text=solve_item1, finish_reason="stop"),)),
        Script((StreamChunk(text=solve_invalid, finish_reason="stop"),)),
        # generate_teaching_deck (Course B, no uploaded PPT: generated_deck + item blind solve [accept]):
        Script((StreamChunk(text=f"<generated_deck>{generated_deck_payload}</generated_deck>", finish_reason="stop"),)),
        Script((StreamChunk(text=solve_gen_item, finish_reason="stop"),)),
        # live LessonRuntime.step x2:
        Script((StreamChunk(text=live_beat_1, finish_reason="stop"),)),
        Script((StreamChunk(text=live_beat_2, finish_reason="stop"),)),
    )
    monkeypatch.setattr(provider_registry, "build_provider_adapter", lambda *_a, **_kw: provider)
    container.providers.save_connection(preset_id="bigmodel", api_key="isolated-deck-key")
    container.gateway = LLMGateway(container.providers)

    # Run AI analysis on Course A's uploaded PPT
    analyze_res = client.post(
        f"/api/v2/courses/{course_a}/decks/{deck_id}/analyze",
        json={"background": False},
        headers=headers,
    )
    assert analyze_res.status_code == 200, analyze_res.text
    analyzed = analyze_res.json()
    assert analyzed["status"] == "ready"
    slide2 = analyzed["slides"][1]
    assert slide2["ai_script"]["key_takeaways"] == ["Eigenvalues are roots of det(A - lambda I) = 0."]
    assert slide2["ai_script"]["misconception_callouts"] == ["The zero vector is never an eigenvector."]
    # Item 1 passed dual blind verification; Item 2 disagreed and MUST be excluded!
    assert len(slide2["check_item_ids"]) == 1

    # Run AI deck generation on Course B (where user has NO PPT) + export to downloadable .pptx!
    gen_res = client.post(
        f"/api/v2/courses/{course_b}/decks/generate",
        json={"target_slides": 6},
        headers=headers,
    )
    assert gen_res.status_code == 201, gen_res.text
    gen_deck = gen_res.json()
    gen_deck_id = gen_deck["id"]
    assert gen_deck["origin"] == "generated"
    assert gen_deck["status"] == "ready"
    assert gen_deck["slide_count"] == 2
    assert len(gen_deck["slides"][0]["check_item_ids"]) == 1

    export_res = client.get(
        f"/api/v2/courses/{course_b}/decks/{gen_deck_id}/export.pptx",
        headers=headers,
    )
    assert export_res.status_code == 200
    exported_prs = Presentation(BytesIO(export_res.content))
    assert len(exported_prs.slides) == 2
    slide0_texts = [
        sh.text_frame.text for sh in exported_prs.slides[0].shapes if sh.has_text_frame
    ]
    assert any("What Is an Eigenvector?" in txt for txt in slide0_texts)

    # 5. Open a PPT-driven lesson on Course A and step LessonRuntime through Slide 1 -> Student switches to Slide 2!
    open_res = client.post(
        f"/api/v2/courses/{course_a}/decks/{deck_id}/lesson",
        json={"auto_analyze": False},
        headers=headers,
    )
    assert open_res.status_code == 200, open_res.text
    lesson_view = open_res.json()["lesson"]
    lesson_id = lesson_view["id"]
    assert lesson_view["deck_id"] == deck_id
    assert lesson_view["slide_no"] == 1

    # Cross-course deck attachment onto Course A's lesson MUST be rejected with 404 deck_not_found
    foreign_attach = client.post(
        f"/api/v2/lessons/{lesson_id}/deck",
        json={"deck_id": gen_deck_id, "slide_no": 1},
        headers=headers,
    )
    assert foreign_attach.status_code == 404
    assert foreign_attach.json()["code"] == "deck_not_found"

    runtime = LessonRuntime(container.repository, container.gateway, course_a, lesson_id)
    emitted_1 = asyncio.run(runtime.step({"type": "lesson_resume"}))
    board_events_1 = [e for e in emitted_1 if e["type"] == "board"]
    assert any(e["data"].get("id") == "slide_main" and e["data"].get("type") == "slide" for e in board_events_1)
    step_events_1 = [e for e in emitted_1 if e["type"] == "slide_step"]
    assert len(step_events_1) == 1
    assert step_events_1[0]["data"]["slide"] == 1
    assert step_events_1[0]["data"]["bullet"] == 1

    # Student clicks "Explain Slide 2" (`slide_explain:2`) -> EXPLAIN_SLIDE move updates slide_main to slide 2!
    emitted_2 = asyncio.run(runtime.step({"type": "quick_action", "kind": "slide_explain:2"}))
    updated_lesson = container.repository.get_lesson(course_a, lesson_id)
    assert updated_lesson is not None
    assert updated_lesson["state"]["slide_no"] == 2
    slide_updates_2 = [
        e for e in emitted_2 if e["type"] == "board" and e["data"].get("target") == "slide_main"
    ]
    assert len(slide_updates_2) == 1
    assert json.loads(slide_updates_2[0]["data"]["content"])["slide_no"] == 2
    step_events_2 = [e for e in emitted_2 if e["type"] == "slide_step"]
    assert len(step_events_2) >= 1
    assert step_events_2[-1]["data"]["slide"] == 2
    assert step_events_2[-1]["data"]["bullet"] == 2
