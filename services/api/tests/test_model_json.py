"""Everything the app reads as JSON from a model: formulas, code and line breaks arrive as they were written."""
from __future__ import annotations

import json

import pytest

from app.analysis import retrieval
from app.learning import interview, memory, notes
from app.llm.json_guard import read_json, read_tagged_json
from app.repositories import migrations
from app.services.repository import SQLiteRepository
from app.specialties import _common
from app.teaching import game_world_builder, minigames, planner, slide_decks, solve
from app.teaching.lsp_parser import LspEvent
from app.teaching.validators import validate_board

# Written with one backslash. The first five begin like a legal JSON escape, the others make the JSON illegal.
FORMULAS = [
    r"p = \frac{m}{v}, \theta, \beta, \nu, \rho",
    r"x = \sqrt{2}, \alpha, \sigma",
    r"E = h\nu - W_0",
    r"\tan x",
    r"$x \neq 0$, $y \ne 1$ and $2 \times 3$",
    r"$\text{if } x \to 0$",
    r"\(x\) or \[y\]",
    r"$\begin{pmatrix}1 & 2 \\ 3 & 4\end{pmatrix}$",
    r"\bword\b",
]
TEXTS = [
    "First line\nsecond line", "第一行\n第二行", "Points:\n- one\n- two", "a\tbc", "one\r\ntwo", "no\n\nnext step",
    "u and v:\nu = 3 m/s\nv = 4 m/s", "Rules,\ne.g. 3 + 4,\ni.e. 7", "There\nexists x\nless than 5",
    "$$\ne^{i\\pi} + 1 = 0\n$$", "if x:\n\tan = 1", "$\\frac{1}{2}$ \\\\ $\\nu$", "$\\begin{pmatrix}1 \\\\ 2\\end{pmatrix}$",
    "C:\\new\\table\\bin", "\\bword\\b \\d+", '他说"好"，<b>走</b>。', "a < b > c", "#include <iostream>\nint main() {\n\treturn 0;\n}",
    "}]", "```", "😀 é", "",
]


@pytest.mark.parametrize("text", FORMULAS)
def test_formulas_written_with_one_backslash(text):
    assert read_json('{"t": "' + text + '", "n": [1, "' + text + '"]}') == {"t": text, "n": [1, text]}


@pytest.mark.parametrize("ascii_only", [True, False])
@pytest.mark.parametrize("indent", [None, 2])
def test_ordinary_json_comes_out_unchanged(ascii_only, indent):
    for value in [*({"t": text, "list": [text, {"x": text}]} for text in TEXTS), {"all": TEXTS, "n": [1, -2.5, 1e9, True, None, {}, []]}]:
        assert read_json(json.dumps(value, ensure_ascii=ascii_only, indent=indent)) == value


def test_a_reply_that_doubles_some_backslashes_and_forgets_others():
    assert read_json(r'{"a": "$\\frac{1}{2} \times 3$", "b": "$\sqrt{2}$", "c": "one\ntwo"}') == {
        "a": r"$\frac{1}{2} \times 3$", "b": r"$\sqrt{2}$", "c": "one\ntwo",
    }


@pytest.mark.parametrize("reply, value", [
    ('```json\n{"a": 1}\n```', {"a": 1}),
    ('Here it is [1]:\n{"a": 1}\nTell me {x} if it fits.', {"a": 1}),
    ('{"a": "one\ntwo\tthree"}', {"a": "one\ntwo\tthree"}),
    ('{"a": [1, 2,],}', {"a": [1, 2]}),
    ('{"a": "She said "yes" to me", "b": 2}', {"a": 'She said "yes" to me', "b": 2}),
    ('{"题目"："甲"，"项": [1, 2]}', {"题目": "甲", "项": [1, 2]}),
    ('[{"a": 1}]', {"a": 1}),
    ('{"a": "it\\\'s", "b": "x\\u0000y"}', {"a": "it's", "b": "xy"}),
])
def test_slips_that_do_not_change_the_meaning(reply, value):
    assert read_json(reply) == value


def test_lists():
    assert read_json('[{"a": 1}, {"a": 2}]', list) == [{"a": 1}, {"a": 2}]
    assert read_json('{"items": [{"a": 1}]}', list) == [{"a": 1}]
    assert read_json('{"a": 1, "b": [2]}', list) == [{"a": 1, "b": [2]}]
    assert read_json("[]", list) == []


@pytest.mark.parametrize("reply", [
    '{"a": "cut in the mid', '{"a": [{"b": 1}, {"b": 2}', '{"a": [{"b": 1}', "I cannot do that.", "", "[1, 2]",
    pytest.param("[" * 100_000, id="endless brackets"),
])
def test_a_reply_that_is_cut_off_or_holds_no_object_is_refused(reply):
    with pytest.raises(ValueError):
        read_json(reply)


def test_the_block_around_the_json():
    assert read_tagged_json('Sure. <plan>\n{"code": "List<String> x; </b> <plan"}\n</plan> Done.', "plan") == {
        "code": "List<String> x; </b> <plan",
    }
    assert read_tagged_json('<plan>{"a": 1}', "plan") == read_tagged_json('{"a": 1}', "plan") == {"a": 1}
    with pytest.raises(ValueError):
        read_tagged_json('<plan>{"a": 1}</plan><plan>{"a": 2}</plan>', "plan")


def _on_the_board(raw: str) -> dict:
    event = LspEvent("board", {"op": "add", "id": "b1", "type": "plot", "content": raw})
    blocks: dict = {}
    if not validate_board(event, blocks):
        raise ValueError("refused")
    assert event.data["content"] == blocks["b1"]["content"]
    return json.loads(event.data["content"])  # what the page does


READERS = {
    "lesson plan": (planner._parse_plan, '<lesson_plan>{"title": %s}</lesson_plan>', lambda r: r["title"]),
    "lesson questions": (planner._parse_items, '<items>[{"stem": %s}]</items>', lambda r: r[0]["stem"]),
    "scope of a check": (planner._parse_check_scope, '<check_scope>{"note": %s}</check_scope>', lambda r: r["note"]),
    "solving: key formula": (solve._parse_blueprint, '<blueprint>{"steps": ["s"], "key_formula": %s}</blueprint>', lambda r: r["key_formula"]),
    "solving: feedback": (solve._parse_feedback, '<feedback>{"verdict": "partial", "reply": %s}</feedback>', lambda r: r["reply"]),
    "solving: one step": (solve._parse_step_detail, '<detail>{"summary": %s}</detail>', lambda r: r["summary"]),
    "similar questions": (solve._parse_mimic_items, '<items>[{"type": "numeric", "stem": %s, "answer": "3"}]</items>', lambda r: r[0]["stem"]),
    "slides": (lambda raw: slide_decks._parse_tagged_json(raw, "deck"), '<deck>{"title": %s}</deck>', lambda r: r["title"]),
    "game": (minigames._parse_generated_minigame, '<minigame>{"title": %s}</minigame>', lambda r: r["title"]),
    "solved game": (
        minigames._parse_verification,
        '<verify><valid>true</valid><confidence>high</confidence><solution>{"a": %s}</solution></verify>', lambda r: r["solution"]["a"],
    ),
    "game world": (game_world_builder._parse_game_world, '<game_world>{"title": %s}</game_world>', lambda r: r["title"]),
    "answer while reading": (notes._parse_reader_answer, '<answer>{"explanation": %s}</answer>', lambda r: r["explanation"]),
    "note suggestions": (notes._parse_note_suggestions, '<suggestions>[{"content": %s}]</suggestions>', lambda r: r[0]["content"]),
    "memories": (
        memory._parse_distilled,
        '<memories>[{"kind": "mistake_habit", "statement": %s, "evidence_refs": [{"kind": "evidence", "id": "e1"}]}]</memories>',
        lambda r: r[0]["statement"],
    ),
    "summary of memories": (
        memory._parse_synthesis, '<synthesis>[{"statement": %s, "source_memory_ids": ["m1"]}]</synthesis>', lambda r: r[0]["statement"],
    ),
    "interview": (lambda raw: interview.parse_slots(raw, "identity"), '<slots>{"nickname": %s}</slots>', lambda r: r["nickname"]),
    "special exercises": (_common.parse_json_payload, '{"feedback": %s}', lambda r: r["feedback"]),
    "graph on the board": (_on_the_board, '{"kind": "function", "label": %s}', lambda r: r["label"]),
}


@pytest.mark.parametrize("name", READERS)
def test_every_reader_keeps_formulas_line_breaks_and_code(name):
    parse, template, get = READERS[name]
    opening = template.index(">") + 1 if template.startswith("<") else 0
    for text in [FORMULAS[0], FORMULAS[1], "first\nsecond", "If a <b> then c"]:
        for written in {json.dumps(text), '"' + text.replace("\\", "\\") + '"'}:
            assert get(parse(template.replace("%s", written))) == text
    end = template.rindex("</") if opening else len(template)
    if name != "solved game":
        fenced = f"{template[:opening]}\n```json\n{template[opening:end]}\n```\n{template[end:]}"
        assert get(parse(fenced.replace("%s", '"plain"'))) == "plain"


def test_formulas_that_an_older_version_stored_damaged_come_back(isolated_settings, monkeypatch):
    written = r"Evaluate $\frac{F}{m}$ with $\theta$, $\beta$, $\nu$ and $\rho$."
    damaged = json.loads(f'"{written}"')  # how versions up to now read it
    typed = "My list:\nu = 3 m/s\n\ttan is not a word"
    with monkeypatch.context() as patch:
        patch.setattr("app.repositories.mixins.infrastructure.CURRENT_SCHEMA_VERSION", 17)
        patch.setattr(migrations, "MIGRATIONS", tuple(step for step in migrations.MIGRATIONS if step.target_version <= 17))
        with SQLiteRepository(isolated_settings).connection() as conn:
            conn.executescript("""
                INSERT INTO study_spaces(id, name, topic, goal, created_at, updated_at)
                    VALUES ('c', 'Physics', '', '', '2026-12-01', '2026-12-01');
                INSERT INTO knowledge_points(id, space_id, name, norm_name, kind, summary, importance, difficulty, ord, created_at, updated_at)
                    VALUES ('k', 'c', 'Force', 'force', 'concept', '', 'core', 1, 0, '2026-12-01', '2026-12-01');
            """)
            conn.execute(
                """INSERT INTO item_bank(id, space_id, kp_id, origin, purpose, type, item_json, verify_status, created_at)
                   VALUES ('q', 'c', 'k', 'generated', 'check', 'short', ?, 'verified', '2026-12-01')""",
                (json.dumps({"stem": damaged, "answer": "a", "hints": [typed]}, ensure_ascii=False),),
            )
            conn.execute(
                """INSERT INTO review_cards(id, space_id, kp_id, kind, front, back, item_ref, state, due_at, created_at, updated_at)
                   VALUES ('r', 'c', 'k', 'item', ?, ?, 'q', 'review', '2026-12-01', '2026-12-01', '2026-12-01')""",
                (damaged, typed),
            )

    with SQLiteRepository(isolated_settings).connection() as conn:
        item = json.loads(conn.execute("SELECT item_json FROM item_bank").fetchone()[0])
        card = conn.execute("SELECT front, back FROM review_cards").fetchone()
    assert item == {"stem": written, "answer": "a", "hints": [typed]}
    assert tuple(card) == (written, typed)


def test_pages_that_a_model_picks_from_the_contents():
    raw = '<pages>\n```json\n[{"material_id": "m1", "page_no": 3},]\n```\n</pages>'
    assert retrieval._parse_toc_route(raw) == [("m1", 3)]
