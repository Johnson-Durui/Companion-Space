import asyncio
import json

import pytest

from app.analysis.retrieval import RetrievedChunk
from app.api.deps import get_container
from app.main import create_app
from app.repositories.mixins.common import utcnow
from app.teaching.runtime import LessonRuntime
from app.teaching.speech_text import clean_speech
from fakes.teaching import LessonTestGateway
from test_teaching_storage import _seed_plan


def test_student_plot_parameter_uses_the_current_scoped_board_without_scoring(isolated_settings):
    app = create_app(settings=isolated_settings, gateway_factory=LessonTestGateway)
    container = app.dependency_overrides[get_container]()
    repository = container.repository
    with repository.connection() as conn:
        _seed_plan(conn, "course", "plan-item")
    repository.save_lesson_plan("course", "plan-item", plan={"title": "Plot", "segments": [], "items": {}})
    state = {"stage": "teaching", "active_ask": {"kind": "open", "purpose": "predict"}}
    lesson = repository.create_or_resume_lesson("course", "plan-item", state=state)
    graph = {
        "op": "add", "id": "b1", "type": "plot",
        "content": json.dumps({"fn": ["x-a"], "params": [{"name": "a", "min": -1, "max": 2, "default": -1}]}),
    }
    repository.append_lesson_events(
        "course", lesson["id"], gen=1, events=[{"type": "board", "data": graph, "t_ms": 1}],
        state=state, board={"b1": graph}, status="active",
    )
    runtime = LessonRuntime(repository, container.gateway, "course", lesson["id"])
    selection = {"gen": 1, "target": "b1", "name": "a", "value": 2}

    async def run():
        for invalid in (
            {"gen": 0}, {"target": "other"}, {"name": "x"}, {"value": 2.1},
            {"value": "2"}, {"value": True}, {"value": float("inf")}, {"value": 10 ** 400},
        ):
            with pytest.raises(ValueError):
                await runtime.save_plot_parameter({**selection, **invalid})
        wrong_course = LessonRuntime(repository, container.gateway, "other", lesson["id"])
        with pytest.raises(ValueError):
            await wrong_course.save_plot_parameter(selection)
        saved, = await runtime.save_plot_parameter({**selection, "purpose": "ignore"})
        assert saved["type"] == "board_param"
        assert saved["data"] == {"target": "b1", "name": "a", "value": 2.0, "source": "student"}
        assert await runtime.save_plot_parameter(selection) == []
        reopened = repository.get_lesson("course", lesson["id"])
        assert reopened["state"] == state
        assert reopened["board"]["b1"]["param_values"] == {"a": 2.0}
        assert repository.list_lesson_events("course", lesson["id"])[1:] == [saved]
        with repository.connection() as conn:
            assert conn.execute("SELECT COUNT(*) FROM evidence WHERE lesson_id = ?", (lesson["id"],)).fetchone()[0] == 0
        assert container.gateway.prompts == []

    try:
        asyncio.run(run())
    finally:
        container.close()


def test_prediction_reply_preserves_spoken_question_and_reads_verified_blanks(isolated_settings, monkeypatch):
    class PredictionGateway(LessonTestGateway):
        async def stream_text(self, role, system, messages, **options):
            self.prompts.append(messages[0].content)
            yield "<say>漏掉时段限制，读者会怎样理解？</say>"

    app = create_app(settings=isolated_settings, gateway_factory=PredictionGateway)
    container = app.dependency_overrides[get_container]()
    repository = container.repository
    stem = "请补全“To ___ visitors find the entrance, ...”，只填一个英文单词。"
    item = {
        "type": "short", "stem": stem, "answer": "help", "keypoints": [0],
        "kp_id": "kp1", "bank_id": "bank-1", "verify": {"status": "verified"},
    }
    with repository.connection() as conn:
        _seed_plan(conn, "course", "plan-item")
        now = utcnow().isoformat()
        conn.execute(
            """INSERT INTO knowledge_points(id, space_id, name, norm_name, kind, summary, importance,
                                            difficulty, ord, created_at, updated_at)
               VALUES ('kp1', 'course', 'Time qualifier', 'time qualifier', 'concept', 'Qualifier', 'core', 1, 1, ?, ?)""",
            (now, now),
        )
        conn.execute(
            """INSERT INTO item_bank(id, space_id, kp_id, origin, purpose, type, item_json, verify_status, created_at)
               VALUES ('bank-1', 'course', 'kp1', 'generated', 'check', 'short', ?, 'verified', ?)""",
            (json.dumps(item), now),
        )
    plan = {
        "title": "Lesson",
        "segments": [{
            "id": "s1", "kp_id": "kp1", "keypoints": ["Read the time qualifier"], "checks": ["q1"],
            "approaches": [{"kind": "visual", "keypoint": "all", "outline": "Read the source"}],
        }],
        "items": {"q1": item},
    }
    repository.save_lesson_plan("course", "plan-item", plan=plan)
    lesson = repository.create_or_resume_lesson(
        "course", "plan-item", state={"stage": "teaching", "style_id": "guided"},
    )
    monkeypatch.setattr(LessonRuntime, "_learner", lambda _: {"mastery": {"kp1": 0.5}})

    async def run():
        runtime = LessonRuntime(repository, container.gateway, "course", lesson["id"])
        initial = await runtime.step({"type": "beat_done"})
        ask = next(event["data"] for event in initial if event["type"] == "ask")
        question = [event["data"]["text"] for event in initial if event["type"] == "say"]
        assert ask == {"kind": "open", "purpose": "predict"}
        assert question == ["漏掉时段限制，读者会怎样理解？"]
        await runtime.step({"type": "control", "action": "pause"})

        resumed = LessonRuntime(repository, container.gateway, "course", lesson["id"])
        replay = await resumed.step({"type": "lesson_resume"})
        assert next(event["data"] for event in replay if event["type"] == "ask") == ask
        value = "我想先比较两个具体情形。"
        response = await resumed.step({"type": "ask_reply", "purpose": "predict", "value": value})
        assert not any(event["type"] == "judge" for event in response)
        prompt = container.gateway.prompts[-1]
        assert f'"prediction": "{value}"' in prompt
        assert f'"prediction_prompt": {json.dumps(question, ensure_ascii=False)}' in prompt
        assert "点明具体改变了哪个条件" in prompt

        recorded = await resumed.step({"type": "beat_done"})
        check = next(event["data"] for event in recorded if event["type"] == "ask")
        assert check["widget"]["stem"] == stem
        spoken = [event["data"]["text"] for event in recorded if event["type"] == "say"]
        assert spoken[-1] == "请补全“To 空格 visitors find the entrance,”，只填一个英文单词。"
        assert "help" not in json.dumps(recorded)

    try:
        asyncio.run(run())
    finally:
        container.close()


def test_question_speech_keeps_formula_and_markdown_cleanup():
    assert clean_speech(r"**条件**：\(x_{2} = 4\)，空格 ___。", question=True) == "条件：x2等于4，空格。"
    assert clean_speech("To ＿＿＿ the results.", question=True) == "To 空格 the results."


def test_explanation_uses_lesson_sources_and_verified_examples_without_upcoming_checks(monkeypatch):
    chunks = (
        RetrievedChunk("t", "textbook", 1, "Concept and conditions", 2, True),
        RetrievedChunk("q", "textbook", 1, "Exercise: Find  the missing value. Answer: 12", 2, True),
        RetrievedChunk("s", "textbook", 2, "A similar example from a supplementary page", 1, False),
        RetrievedChunk("a", "practice", 1, "Answer key for the next quiz", 0.5, False),
    )
    monkeypatch.setattr("app.teaching.runtime.retrieve_for_kp", lambda *args, **kwargs: chunks)
    monkeypatch.setattr("app.teaching.runtime.build_compact_memory_summary", lambda *args, **kwargs: None)
    runtime = LessonRuntime(None, None, "course", "lesson")
    example = {"stem": "Worked example", "solution": "Worked solution", "verify": {"status": "verified"}}
    plan = {
        "title": "Two cases",
        "segments": [{
            "kp_id": "topic", "sources": [{"material_id": "textbook", "page_start": 1, "page_end": 1}],
            "checks": ["q1"], "examples": [example, {"stem": "Unverified", "verify": {"status": "pending"}}],
        }],
        "items": {"q1": {"stem": "Find the missing value."}},
    }
    context = runtime._context({"board": {}}, plan, {}, {"approach": {"kind": "example"}}, move="EXPLAIN")
    assert [entry["text"] for entry in context["source_excerpts"]] == [chunks[0].content]
    assert [e["stem"] for e in context["verified_examples"]] == [example["stem"]]
    assert context["verified_examples"][0]["solution"] == example["solution"]
    assert "Answer key" not in json.dumps(context)
    assert "Unverified" not in json.dumps(context)


def test_wrap_keeps_taught_source_boundaries_after_the_segment_cursor_moves(monkeypatch):
    def retrieve(_repository, *, space_id, kp_id, k):
        assert (space_id, kp_id, k) == ("course", "covered", 4)
        return (
            RetrievedChunk("verified", "material", 2, "旧版7日，新版10日。", 1, True),
            RetrievedChunk("neighbor", "other", 3, "无关规则。", 0.5, False),
        )

    monkeypatch.setattr("app.teaching.runtime.retrieve_for_kp", retrieve)
    monkeypatch.setattr("app.teaching.runtime.build_compact_memory_summary", lambda *args, **kwargs: None)
    monkeypatch.setattr(LessonRuntime, "_next_plan_lesson_title", lambda *_: None)
    runtime = LessonRuntime(None, None, "course", "lesson")
    plan = {
        "title": "规则版本",
        "segments": [
            {"kp_id": "covered", "keypoints": ["适用版本决定借期"], "sources": [{"material_id": "material"}]},
            {"kp_id": "future", "keypoints": ["未开始的内容"], "sources": [{"material_id": "not-covered"}]},
        ],
    }

    result = runtime._context({"board": {}, "plan_item_id": "plan"}, plan, {"seg_idx": 1}, {}, move="WRAP")

    assert result["covered_keypoints"] == ["适用版本决定借期"]
    assert result["source_excerpts"] == [{"material_id": "material", "page": 2, "text": "旧版7日，新版10日。"}]


def test_text_lesson_resume_answer_and_finish_are_persistent(isolated_settings):
    app = create_app(settings=isolated_settings, gateway_factory=LessonTestGateway)
    container = app.dependency_overrides[get_container]()
    repository = container.repository
    item = {
        "type": "numeric", "kp_id": "kp1", "bank_id": "bank-1", "keypoints": [0],
        "stem": "What is the next score?", "answer": "314", "verify": {"status": "verified"},
    }
    with repository.connection() as conn:
        _seed_plan(conn, "course", "plan-item")
        now = utcnow().isoformat()
        conn.execute(
            """INSERT INTO knowledge_points(id, space_id, name, norm_name, kind, summary, importance,
                                            difficulty, ord, created_at, updated_at)
               VALUES ('kp1', 'course', 'A procedure', 'procedure', 'concept', 'A procedure', 'core', 1, 1, ?, ?)""",
            (now, now),
        )
        conn.execute(
            """INSERT INTO item_bank(id, space_id, kp_id, origin, purpose, type, item_json, verify_status, created_at)
               VALUES ('bank-1', 'course', 'kp1', 'generated', 'check', 'numeric', ?, 'verified', ?)""",
            (json.dumps(item), now),
        )
    plan = {
        "title": "Lesson",
        "segments": [{
            "id": "s1", "kp_id": "kp1", "keypoints": ["A procedure"], "checks": ["q1"],
            "approaches": [{"kind": "visual", "keypoint": "all", "outline": "Read the source"}],
        }],
        "items": {"q1": item},
    }
    repository.save_lesson_plan("course", "plan-item", plan=plan)
    repository.upsert_course_enrollment("course", {})
    lesson = repository.create_or_resume_lesson("course", "plan-item", state={"stage": "opening"})
    lesson_id = lesson["id"]

    async def run():
        runtime = LessonRuntime(repository, container.gateway, "course", lesson_id)
        await runtime.step({"type": "control", "action": "pause"})
        result = await runtime.step({"type": "lesson_resume"})
        assert any(event["type"] == "board" for event in result)
        assert next(event["data"]["move"] for event in result if event["type"] == "beat.start") == "OPEN"
        prepared = await runtime.prepare_next()
        assert prepared is not None
        prepared_calls = len(container.gateway.prompts)
        await runtime.step({"type": "beat_done"}, prepared=prepared)
        assert len(container.gateway.prompts) == prepared_calls
        call_count = len(container.gateway.prompts)
        replay = await runtime.step({"type": "lesson_resume"})
        assert next(event["data"]["move"] for event in replay if event["type"] == "beat.start") == "EXPLAIN"
        assert len(container.gateway.prompts) == call_count
        result = await runtime.step({"type": "beat_done"})
        ask = next(event["data"] for event in result if event["type"] == "ask")
        assert ask["widget"]["stem"] == item["stem"]
        assert "314" not in json.dumps(ask)
        assert all("314" not in prompt for prompt in container.gateway.prompts)

        resumed = LessonRuntime(repository, container.gateway, "course", lesson_id)
        result = await resumed.step({"type": "silence"}, elapsed_ms=60_000)
        assert next(event["data"]["move"] for event in result if event["type"] == "beat.start") == "NUDGE"
        await resumed.step({"type": "silence"}, elapsed_ms=60_000)
        paused = repository.get_lesson("course", lesson_id)
        assert paused["status"] == "paused" and paused["state"]["active_ms"] == 120_000
        with repository.connection() as conn:
            assert conn.execute("SELECT COUNT(*) FROM evidence WHERE lesson_id = ?", (lesson_id,)).fetchone()[0] == 0
        call_count = len(container.gateway.prompts)
        result = await resumed.step({"type": "lesson_resume"})
        assert next(event["data"] for event in result if event["type"] == "ask") == ask
        assert len(container.gateway.prompts) == call_count
        with repository.connection() as conn:
            conn.execute("DELETE FROM item_bank WHERE id = 'bank-1'")
        answer = {"type": "student_answer", "item_id": "q1", "value": "314", "via": "control"}
        hint = await resumed.step({**answer, "value": "271"})
        assert next(event["data"]["move"] for event in hint if event["type"] == "beat.start") == "HINT"
        assert "314" not in json.dumps([event["data"] for event in hint])
        assert '"current_submission": {"value": "271", "verdict": "incorrect"}' in container.gateway.prompts[-1]
        result = await resumed.step(answer)
        assert next(event["data"] for event in result if event["type"] == "judge") == {
            "item_id": "q1", "verdict": "correct",
        }
        assert '"current_submission": {"value": "314", "verdict": "correct"}' in container.gateway.prompts[-1]
        assert any(event["data"].get("stale") for event in await resumed.step(answer))
        await resumed.step({"type": "control", "action": "end"})
        await resumed.step({"type": "beat_done"})

    try:
        asyncio.run(run())
    finally:
        container.close()
    with repository.connection() as conn:
        evidence = conn.execute(
            "SELECT verdict, retry, p_before, p_after FROM evidence WHERE lesson_id = ? ORDER BY rowid", (lesson_id,),
        ).fetchall()
        cards = conn.execute(
            "SELECT item_ref FROM review_cards WHERE space_id = ? AND source_lesson_id = ?", ("course", lesson_id),
        ).fetchall()
        approach = conn.execute("SELECT n, success FROM approach_stats WHERE kind = 'visual'").fetchone()
    assert [(row["verdict"], row["retry"]) for row in evidence] == [("incorrect", 0), ("correct", 1)]
    assert evidence[0]["p_after"] < evidence[0]["p_before"]
    assert evidence[1]["p_after"] > evidence[1]["p_before"]
    assert [row["item_ref"] for row in cards] == ["bank-1"]
    assert tuple(approach) == (1, 0)
    finished = repository.get_lesson("course", lesson_id)
    assert finished["status"] == "done"
    assert finished["recap"]["items_done"] == {"q1": "correct"}
    assert finished["recap"]["summary"] == "The learner answered the check correctly."
    current_plan = repository.current_plan("course")
    assert current_plan["version"] == 2
    assert current_plan["reason"] == "lesson_finished"


def test_geometry_line_selected_barge_in_reexplains_points_waits_next_step_and_protects_answers(
    isolated_settings,
):
    class LineStepGateway(LessonTestGateway):
        async def complete_tagged(self, role, prompt_name, variables, *, parse, **options):
            if prompt_name == "live/understand":
                return parse("<intent>confusion</intent><reason>none</reason>")
            return await super().complete_tagged(role, prompt_name, variables, parse=parse, **options)

        async def stream_text(self, role, system, messages, **options):
            self.prompts.append(messages[0].content)
            # First call on REEXPLAIN tries to leak parked answer "80", second attempt stays clean.
            if len(self.prompts) == 1:
                yield "<say>这一步答案就是 80 度，你直接记下来。</say>"
            elif len(self.prompts) == 2:
                yield "<say>换个角度看：过顶点作平行线后，原角被分成两部分，你试试说出下一步能得到哪组相等的角？</say>"
            else:
                yield "<say>抓得很准，内错角相等这一步把上下两条平行线直接连起来了。</say>"

    app = create_app(settings=isolated_settings, gateway_factory=LineStepGateway)
    container = app.dependency_overrides[get_container]()
    repository = container.repository
    item = {
        "type": "numeric", "kp_id": "kp1", "bank_id": "bank-geom-1", "keypoints": [0],
        "stem": "AB ∥ CD，拐点 E 形成的上下两内错角分别为 35 度与 45 度，则角 AEC 是多少度？", "answer": "80",
        "solution": "过 E 作平行线拆分后，两角之和为 35 + 45 = 80 度。", "verify": {"status": "verified"},
    }
    with repository.connection() as conn:
        _seed_plan(conn, "course", "plan-item")
        now = utcnow().isoformat()
        conn.execute(
            """INSERT INTO knowledge_points(id, space_id, name, norm_name, kind, summary, importance,
                                            difficulty, ord, created_at, updated_at)
               VALUES ('kp1', 'course', 'Parallel Angle Proof', 'parallel angle proof', 'theorem',
                       'Draw an auxiliary parallel line at the vertex.', 'core', 2, 1, ?, ?)""",
            (now, now),
        )
        conn.execute(
            """INSERT INTO item_bank(id, space_id, kp_id, origin, purpose, type, item_json, verify_status, created_at)
               VALUES ('bank-geom-1', 'course', 'kp1', 'generated', 'check', 'numeric', ?, 'verified', ?)""",
            (json.dumps(item), now),
        )
    plan = {
        "title": "平行线中的转角",
        "segments": [{
            "id": "s1", "kp_id": "kp1", "keypoints": ["过转角顶点作平行辅助线"],
            "checks": ["q1"],
            "approaches": [
                {"kind": "formal", "keypoint": "all", "outline": "正式证明步骤"},
                {"kind": "visual", "keypoint": "all", "outline": "画辅助线拆角直观演示"},
            ],
        }],
        "items": {"q1": item},
    }
    repository.save_lesson_plan("course", "plan-item", plan=plan)
    proof_block = {
        "op": "add",
        "id": "b3",
        "type": "steps",
        "title": "几何证明步骤",
        "content": "1. 已知 AB ∥ CD\n2. 过拐点 E 作 EF ∥ AB\n3. 由平行传递性得 EF ∥ CD",
    }
    state = {
        "stage": "teaching",
        "kp_cursor": 1,
        "approaches_used": ["formal"],
        "active_ask": {"kind": "item", "item_id": "q1", "purpose": "check", "nudged": False},
        "item": {"id": "q1", "hint_level": 0, "attempts": 0, "first_verdict": None, "evidence_deferred": False},
    }
    lesson = repository.create_or_resume_lesson("course", "plan-item", state=state, board={"b3": proof_block})
    visual_events = []

    async def on_visual(ev):
        visual_events.append((ev.type, ev.data))

    async def run():
        runtime = LessonRuntime(repository, container.gateway, "course", lesson["id"])
        reexplain_rows = await runtime.step(
            {
                "type": "student_utterance",
                "text": "等一下，这一步为什么",
                "via": "voice",
                "selected_target": {"target": "b3.2", "block_id": "b3", "line": 2, "text": "2. 过拐点 E 作 EF ∥ AB"},
            },
            on_visual=on_visual,
        )
        point_rows = [row for row in reexplain_rows if row["type"] == "point"]
        assert point_rows and point_rows[0]["data"] == {"target": "b3.2"}
        assert ("point", {"target": "b3.2"}) in visual_events
        ask = next(row["data"] for row in reexplain_rows if row["type"] == "ask")
        assert ask == {"kind": "open", "purpose": "next_step", "target": "b3.2"}
        spoken_reexplain = " ".join(row["data"]["text"] for row in reexplain_rows if row["type"] == "say")
        assert "80" not in spoken_reexplain, "Parked item answer must never leak during line-selected REEXPLAIN"
        reexplain_prompt = container.gateway.prompts[0]
        assert '"target": "b3.2"' in reexplain_prompt
        assert '"selected_line": "2. 过拐点 E 作 EF ∥ AB"' in reexplain_prompt
        assert '"previous_line": "1. 已知 AB ∥ CD"' in reexplain_prompt
        assert "3. 由平行传递性得 EF ∥ CD" not in reexplain_prompt.split("selected_step")[1][:300]
        assert '"student_question": "等一下，这一步为什么"' in reexplain_prompt

        # Student supplies next step -> tutor evaluates actual answer, zero evidence recorded!
        next_step_rows = await runtime.step({
            "type": "ask_reply",
            "purpose": "next_step",
            "value": "因为 EF 平行 AB 且 AB 平行 CD，所以 EF 平行 CD，能得到内错角相等。",
        })
        assert next(row["data"]["move"] for row in next_step_rows if row["type"] == "beat.start") == "EXPLAIN"
        assert '"student_next_step": "因为 EF 平行 AB 且 AB 平行 CD，所以 EF 平行 CD，能得到内错角相等。"' in container.gateway.prompts[-1]
        with repository.connection() as conn:
            assert conn.execute("SELECT COUNT(*) FROM evidence WHERE lesson_id = ?", (lesson["id"],)).fetchone()[0] == 0

    try:
        asyncio.run(run())
    finally:
        container.close()


def test_plot_parameter_adjustment_grounds_subsequent_tutor_question(isolated_settings, monkeypatch):
    app = create_app(settings=isolated_settings, gateway_factory=LessonTestGateway)
    container = app.dependency_overrides[get_container]()
    repository = container.repository
    with repository.connection() as conn:
        _seed_plan(conn, "course", "plan-item")
    plan = {
        "title": "抛物线的对称轴与零点",
        "segments": [{
            "id": "s1", "kp_id": "kp1", "keypoints": ["改变参数 a 观察开口与对称轴"],
            "checks": [], "approaches": [{"kind": "visual", "keypoint": "all", "outline": "观察图像变化"}],
        }],
        "items": {},
    }
    repository.save_lesson_plan("course", "plan-item", plan=plan)
    graph = {
        "op": "add", "id": "b1", "type": "plot", "title": "二次函数图像",
        "content": json.dumps({"fn": ["a*x^2 - 2*x"], "params": [{"name": "a", "min": -2, "max": 3, "default": 1}]}),
    }
    state = {"stage": "teaching", "style_id": "guided", "predicted_kp": True, "active_ask": {"kind": "open", "purpose": "predict"}}
    lesson = repository.create_or_resume_lesson("course", "plan-item", state=state)
    repository.append_lesson_events(
        "course", lesson["id"], gen=1, events=[{"type": "board", "data": graph, "t_ms": 1}],
        state=state, board={"b1": graph}, status="active",
    )
    monkeypatch.setattr(LessonRuntime, "_learner", lambda _: {"mastery": {"kp1": 0.5}})

    async def run():
        runtime = LessonRuntime(repository, container.gateway, "course", lesson["id"])
        await runtime.save_plot_parameter({"gen": 1, "target": "b1", "name": "a", "value": -1})
        await runtime.step({"type": "ask_reply", "purpose": "predict", "value": "把 a 调成负数后开口朝下了"})
        prompt = container.gateway.prompts[-1]
        assert '"student_plot_state"' in prompt
        assert '"adjusted_params": {"a": {"default": 1.0, "current": -1.0}}' in prompt
        assert "student_plot_state" in prompt

    try:
        asyncio.run(run())
    finally:
        container.close()


@pytest.mark.parametrize("trigger", [
    {"type": "control", "action": "end"},
    {"type": "time_up"},
])
def test_lesson_finishes_cleanly_when_model_is_unreachable_on_end_or_time_up(isolated_settings, trigger):
    from app.providers.errors import ProviderRateLimitError

    class OfflineOnWrapGateway(LessonTestGateway):
        dead = False

        async def stream_text(self, role, system, messages, **options):
            if self.dead:
                raise ProviderRateLimitError(provider="test", public_detail="quota exhausted")
            async for chunk in super().stream_text(role, system, messages, **options):
                yield chunk

        async def complete_tagged(self, role, prompt_name, variables, *, parse, **options):
            if self.dead:
                raise ProviderRateLimitError(provider="test", public_detail="quota exhausted")
            return await super().complete_tagged(role, prompt_name, variables, parse=parse, **options)

    app = create_app(settings=isolated_settings, gateway_factory=OfflineOnWrapGateway)
    container = app.dependency_overrides[get_container]()
    repository = container.repository
    item = {
        "type": "numeric", "kp_id": "kp1", "bank_id": "bank-offline-1", "keypoints": [0],
        "stem": "2 + 3 = ?", "answer": "5", "solution": "2 + 3 = 5", "verify": {"status": "verified"},
    }
    with repository.connection() as conn:
        _seed_plan(conn, "course", "plan-item")
        now = utcnow().isoformat()
        conn.execute(
            """INSERT INTO knowledge_points(id, space_id, name, norm_name, kind, summary, importance,
                                            difficulty, ord, created_at, updated_at)
               VALUES ('kp1', 'course', 'Addition', 'addition', 'skill', 'Add two integers', 'core', 1, 1, ?, ?)""",
            (now, now),
        )
        conn.execute(
            """INSERT INTO item_bank(id, space_id, kp_id, origin, purpose, type, item_json, verify_status, created_at)
               VALUES ('bank-offline-1', 'course', 'kp1', 'generated', 'check', 'numeric', ?, 'verified', ?)""",
            (json.dumps(item), now),
        )
    plan = {
        "title": "Offline End",
        "segments": [{
            "id": "s1", "kp_id": "kp1", "keypoints": ["Add two integers"], "checks": ["q1"],
            "approaches": [{"kind": "visual", "keypoint": "all", "outline": "Count forward"}],
        }],
        "items": {"q1": item},
    }
    repository.save_lesson_plan("course", "plan-item", plan=plan)
    repository.upsert_course_enrollment("course", {})
    initial_state = {
        "stage": "teaching",
        "kp_cursor": 1,
        **(
            {
                "active_ask": {"kind": "item", "item_id": "q1", "purpose": "check", "nudged": False},
                "item": {"id": "q1", "hint_level": 0, "attempts": 0, "first_verdict": None, "evidence_deferred": False},
            }
            if trigger["type"] == "control"
            else {}
        ),
    }
    lesson = repository.create_or_resume_lesson("course", "plan-item", state=initial_state)

    async def run():
        runtime = LessonRuntime(repository, container.gateway, "course", lesson["id"])
        container.gateway.dead = True
        recorded = await runtime.step(trigger)
        assert not any(row["type"] == "beat.start" for row in recorded)
        assert any(row["type"] == "state" and row["data"]["stage"] == "done" for row in recorded)

    try:
        asyncio.run(run())
    finally:
        container.close()

    finished = repository.get_lesson("course", lesson["id"])
    assert finished["status"] == "done"
    assert finished["recap"] is not None
    assert finished["recap"]["summary"] == ""
