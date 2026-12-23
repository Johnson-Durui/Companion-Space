import random

import pytest

from app.teaching.lsp_parser import LspParser
from app.teaching.validators import answer_leaks, build_forbidden, clean_speech, validate_board


def parse(parts):
    parser = LspParser()
    events = [event for part in parts for event in parser.feed(part)]
    events.extend(parser.finish())
    return events, parser.stray_text, parser.stray_ask


def test_random_stream_boundaries_preserve_math_and_order():
    source = (
        '客套话\n```xml\n<board op=add id=work type=math title=“x > y”>'
        r'0<|x-a|<\delta' '\nf(x)<g(x) <br></board>'
        '<say>当 x<1 时，继续。现在试试！</say><mark target=work.2/>'
        '<board id=work type=text>new</board><point target=work/>'
        '<ask>private</ask><say>没有结束'
    )
    expected = parse([source])
    events, stray, stray_ask = expected
    assert events[0].data['content'] == r'0<|x-a|<\delta' + '\nf(x)<g(x) <br>'
    assert events[0].data['title'] == 'x > y'
    assert [event.type for event in events] == ['board', 'say', 'say', 'mark', 'board', 'point', 'say']
    assert events[3].data['target'] == 'work.2'
    assert events[4].data['id'] != 'work' and events[5].data['target'] == events[4].data['id']
    assert stray > 0 and stray_ask == 1
    assert parse(list(source)) == expected
    rng = random.Random(43)
    for _ in range(60):
        cuts = [0, *sorted(rng.sample(range(1, len(source)), 12)), len(source)]
        assert parse([source[a:b] for a, b in zip(cuts, cuts[1:])]) == expected


def test_unstructured_reply_falls_back_to_speech_but_ask_is_never_exposed():
    assert parse(['Check x<1.'])[0][0].data['text'] == 'Check x<1.'
    assert parse(['<ask>', 'answer', '</ask>'])[0] == []


def test_board_decodes_xml_entities_once_after_reading_the_entire_block():
    source = '<board type="steps">a &lt; b\nc &gt; d\n&amp;lt;\n&lt;ask&gt;</board>'
    event, = parse(list(source))[0]
    assert event.type == 'board'
    assert event.data['content'].splitlines() == ['a < b', 'c > d', '&lt;', '<ask>']


def test_quoted_title_can_contain_a_complete_tag_at_a_chunk_boundary():
    beginning = '<board title="x <say>'
    end = ' y">content</board>'
    assert parse([beginning, end]) == parse([beginning + end])
    assert parse([beginning, end])[0][0].data["title"] == "x <say> y"


def test_answer_leakage_respects_question_and_visible_board():
    item = {'type': 'choice', 'stem': 'Pick one.', 'answer': 'B', 'options': [{'key': 'B', 'text': 'blue car'}]}
    assert answer_leaks('选 B', build_forbidden(item))
    assert answer_leaks('the BLUE CAR', build_forbidden(item))
    assert not answer_leaks('compare option B with the rest', build_forbidden(item))
    numeric = {'type': 'numeric', 'stem': 'Use 10.', 'answer': '3.0'}
    forbidden = build_forbidden(numeric)
    assert answer_leaks('等于 3', forbidden)
    assert answer_leaks('= 3.00', forbidden)
    assert not answer_leaks('See step 3.', forbidden)
    assert not answer_leaks('等于 3', forbidden, visible_text='The board already shows 3.')
    assert not answer_leaks('= 3', build_forbidden({**numeric, 'stem': 'Use 3.'}))


def test_speech_is_clean_and_board_only_addresses_existing_lines():
    assert clean_speech('**Think** $x+y$ # `inline code`') == 'Think x加y'


@pytest.mark.parametrize('sentence', [
    '对，你抓的正是出水后进眼睛的那一段，直着往回推，这步站得住。',
    '你说得对，笔没弯，是光出水拐了弯，眼睛当它直着来，就看浅了。',
    '有个同学跟你说“是水把铅笔弄弯了一点，抽出来它才又变直。”你怎么讲给他听？',
    '嗯…好。先看左边、右边、上边和下边，再看中间，最后看它们连起来像不像一把尺子。',
])
def test_a_long_sentence_is_said_in_parts_and_loses_nothing_on_the_way(sentence):
    parser = LspParser()
    parts = [
        clean_speech(event.data['text']) for event in [*parser.feed(f'<say>{sentence}</say>'), *parser.finish()]
    ]
    assert len(parts) > 1 and ''.join(parts) == sentence
    assert all(len(part) <= 28 for part in parts)
    # Neither a single word nor a closing quotation mark is a line of its own.
    assert all(len(part) > 3 for part in parts)
    events, _, _ = parse(['<board id=b type=steps>one\ntwo</board><mark target=b.2/><point target=b.3/>'])
    board = {}
    assert [validate_board(event, board) for event in events] == [True, True, False]


def test_board_param_parses_resolves_alias_and_validates_plot_bounds():
    plot_json = (
        '{"fn":["a*x^2+b"],"x":[-4,4],'
        '"params":['
        '{"name":"a","label":"a","min":-3,"max":3,"step":0.5,"default":1},'
        '{"name":"b","label":"b","min":-2,"max":2,"step":0.5,"default":0}'
        ']}'
    )
    source = (
        f'<board op=add id=txt type=text>hello</board>'
        f'<board op=add id=g type=plot>{plot_json}</board>'
        f'<board_param target=g name=a value=-1.5/>'
        f'<board_param target=g name=a value=99/>'
        f'<board_param target=g name=c value=1/>'
        f'<board_param target=txt name=a value=1/>'
        f'<board op=add id=g type=plot>{plot_json}</board>'
        f'<board_param target=g name=b value=1.5/>'
    )
    events, stray, _ = parse([source])
    assert stray == 0
    assert parse(list(source))[0] == events
    assert [event.type for event in events] == [
        'board', 'board', 'board_param', 'board_param', 'board_param', 'board_param', 'board', 'board_param',
    ]
    remapped_id = events[6].data['id']
    assert remapped_id != 'g' and events[7].data['target'] == remapped_id

    board = {}
    results = [validate_board(event, board) for event in events]
    assert results == [True, True, True, False, False, False, True, True]
    assert board['g']['param_values'] == {'a': -1.5}
    assert events[2].data['value'] == -1.5
    assert board[remapped_id]['param_values'] == {'b': 1.5}
