"""Drawings a model writes on the board: what is kept, what is left out, and how a step is pointed at."""

import json

import pytest

from app.teaching.lsp_parser import LspEvent, LspParser
from app.teaching.sketch import MOST_STROKES, read_sketch, sketch_lines
from app.teaching.validators import answer_leaks, board_words, build_forbidden, validate_board

DRAWING = {
    "alt": "笔尖的光在水面拐弯",
    "steps": [
        {"note": "水面和铅笔", "draw": [
            {"rect": [0, 30, 100, 30], "fill": "blue", "color": "none"},
            {"line": [[30, 6], [70, 50]], "label": "铅笔"},
        ]},
        {"note": "光在水面拐弯", "draw": [
            {"arrow": [[70, 50], [48, 30], [20, 14]], "color": "red"},
            {"angle": [[48, 10], [48, 30], [20, 14]], "label": "$θ_2$"},
        ]},
    ],
}


def _event(content: object, **data) -> LspEvent:
    text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    return LspEvent("board", {"op": "add", "id": "b1", "type": "sketch", "content": text, **data})


def test_a_drawing_comes_through_whole():
    sketch = read_sketch(json.dumps(DRAWING, ensure_ascii=False))
    assert [step["note"] for step in sketch["steps"]] == ["水面和铅笔", "光在水面拐弯"]
    assert sketch["steps"][0]["draw"][0] == {"rect": [0, 30, 100, 30], "color": "none", "fill": "blue"}
    # The dollar signs of a formula would be drawn as they are.
    assert sketch["steps"][1]["draw"][1]["label"] == "θ_2"


@pytest.mark.parametrize("stroke", [
    {"line": [[0, 0]]}, {"line": [[5, 5], [5, 5]]}, {"line": [[0, "x"], [1, 1]]}, {"line": [[0, 0], [1, True]]},
    {"circle": [10, 10, 0]}, {"circle": [10, 10]}, {"rect": [0, 0, 1e400, 3]}, {"text": [3, 3]}, {"dot": None},
    {"line": [[0, 0], [1, 1]], "dot": [3, 3]}, {"script": "alert(1)"}, "line", {},
])
def test_a_stroke_that_cannot_be_drawn_is_left_out_and_the_rest_stays(stroke):
    good = {"dot": [10, 10], "label": "A"}
    raw = json.dumps({"steps": [{"draw": [stroke, good]}, {"draw": [stroke]}]})
    assert read_sketch(raw)["steps"] == [{"draw": [good]}]
    assert read_sketch(json.dumps({"steps": [{"draw": [stroke]}]})) is None


def test_a_drawing_stays_on_the_board_and_within_bounds():
    wild = read_sketch(json.dumps({"draw": [{"line": [[-500, 9], [900, 900]], "color": "url(#x)", "label": "长" * 90}]}))
    line = wild["steps"][0]["draw"][0]
    assert line["line"] == [[-10, 9], [110, 68]] and "color" not in line and len(line["label"]) == 24
    crowded = read_sketch(json.dumps({"steps": [{"draw": [{"dot": [1, 1]}] * 30}] * 6}))
    assert sum(len(step["draw"]) for step in crowded["steps"]) == MOST_STROKES


def test_the_board_takes_the_cleaned_drawing_and_a_step_can_be_pointed_at():
    board: dict = {}
    event = _event("```json\n" + json.dumps(DRAWING, ensure_ascii=False) + "\n```")
    assert validate_board(event, board)
    assert json.loads(event.data["content"])["alt"] == DRAWING["alt"]
    assert sketch_lines(board["b1"]["content"]) == ["水面和铅笔", "光在水面拐弯"]
    assert validate_board(LspEvent("point", {"target": "b1.2"}), board)
    assert not validate_board(LspEvent("point", {"target": "b1.3"}), board)

    assert not validate_board(LspEvent("board", {"op": "append", "target": "b1", "content": "{}"}), board)
    assert not validate_board(LspEvent("board", {"op": "update", "target": "b1", "content": "later"}), board)
    again = LspEvent("board", {"op": "update", "target": "b1", "content": '{"draw":[{"dot":[1,2],"label":"A"}]}'})
    assert validate_board(again, board) and sketch_lines(board["b1"]["content"]) == ["A"]


@pytest.mark.parametrize("content", ["", "[]", "a pencil in water", '{"steps":[]}'])
def test_a_drawing_without_a_stroke_is_not_put_up(content):
    board: dict = {}
    assert not validate_board(_event(content), board) and board == {}


def test_a_drawing_arrives_in_pieces_like_any_other_board_block():
    parser = LspParser()
    text = f'<board op="add" id="b1" type="sketch" title="拐弯的光">{json.dumps(DRAWING, ensure_ascii=False)}</board>'
    events = [event for start in range(0, len(text), 7) for event in parser.feed(text[start:start + 7])]
    events += list(parser.close()) if hasattr(parser, "close") else []
    board = next(event for event in events if event.type == "board")
    assert validate_board(board, {}) and json.loads(board.data["content"])["steps"][1]["note"] == "光在水面拐弯"


def test_the_place_of_a_stroke_is_neither_an_answer_nor_a_word_the_learner_has_read():
    question = {"type": "numeric", "stem": "How deep is it?", "answer": "30"}
    forbidden = build_forbidden(question)
    harmless = {"title": "", "content": json.dumps({"draw": [{"line": [[0, 30], [100, 30]], "label": "水面"}]})}
    telling = {"title": "", "content": json.dumps({"draw": [{"dot": [5, 5], "label": "深 30"}]})}

    assert not answer_leaks(board_words(harmless), forbidden)
    assert answer_leaks(board_words(telling), forbidden)
    # A coordinate drawn earlier must not make it look as if the learner had already seen the number.
    assert answer_leaks("the depth is 30", forbidden, visible_text=board_words(harmless))

    slide = {"content": json.dumps({"title": "T", "bullets": [{"text": "word", "bbox": [0.3, 0.1, 0.9, 0.2]}]})}
    assert "word" in board_words(slide) and "0.3" not in board_words(slide)
    assert board_words({"title": "a", "content": "b"}) == "a\nb"
