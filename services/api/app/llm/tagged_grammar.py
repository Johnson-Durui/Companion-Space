from __future__ import annotations

import json
import re
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from typing import Any, Generic, TypeVar

T = TypeVar("T")
LOCAL_TAGGED_OUTPUT_PARAM = "local_tagged_output"
LLAMA_CPP_QWEN = "llama_cpp_qwen"
LLAMA_CPP_NON_REASONING = "llama_cpp_non_reasoning"

SOURCE_SUPPORT_GRAMMAR = r"""
root ::= "</think>" ws "<support>" ("supported" | "unsupported") "</support>" ws
ws ::= [ \t\r\n]{0,3}
""".strip()


def choice_mapping_grammar(keys: Collection[str], *, multiple: bool) -> str | None:
    if not keys or any(key == "INVALID" or re.fullmatch(r"[\w-]{1,20}", key) is None for key in keys):
        return None
    allowed_keys = " | ".join(json.dumps(key, ensure_ascii=False) for key in sorted(keys))
    selected = f'key ("," key){{0,{len(keys) - 1}}}' if multiple and len(keys) > 1 else "key"
    return "\n".join([
        f'root ::= "<mapping><choice>" ("INVALID" | {selected}) "</choice></mapping>"',
        f"key ::= {allowed_keys}",
    ])

SOURCE_SELECTION_GRAMMAR = r'''
root ::= "</think>" ws (point ws)POINT_COUNT
point ::= ("<kp>" ws
           "<name>" label "</name>" ws
           "<kind>" kind "</kind>" ws
           "<importance>" importance "</importance>" ws
           "<difficulty>" [1-3] "</difficulty>" ws
           "<source>" "s" [1-9] [0-9]{0,3} "</source>" ws
           "</kp>")
kind ::= "concept" | "theorem" | "formula" | "method" | "skill" | "fact"
importance ::= "core" | "important" | "peripheral"
label ::= [^<>\r\n]{1,60}
ws ::= [ \t\r\n]{0,3}
'''.strip()


def source_selection_grammar(excerpts: int) -> str:
    return SOURCE_SELECTION_GRAMMAR.replace("POINT_COUNT", f"{{1,{min(excerpts, 6)}}}")


_JSON_RULES = r'''
colon ::= ws ":" ws
comma ::= ws "," ws
ws ::= [ \t\r\n]{0,3}
str ::= "\"" ([^"\\\x00-\x1F] | "\\" (["\\/bfnrt] | "u" [0-9a-fA-F]{4}))* "\""
number ::= "-"? ("0" | [1-9] [0-9]*) ("." [0-9]+)? ([eE] [-+]? [0-9]+)?
value ::= str | number | object | array | "true" | "false" | "null"
pair ::= str colon value
object ::= "{" ws (pair (comma pair)*)? ws "}"
array ::= "[" ws (value (comma value)*)? ws "]"
objects ::= "[" ws object (comma object)* ws "]"
items ::= "{" ws str colon object (comma str colon object)* ws "}"
'''.strip()

LESSON_PLAN_GRAMMAR = (
    'root ::= "</think>" ws "<lesson_plan>" ws plan ws "</lesson_plan>" ws\n'
    'plan ::= "{" ws "\\"title\\"" colon str comma "\\"est_minutes\\"" colon number comma '
    '"\\"objectives\\"" colon objectives comma "\\"segments\\"" colon segments comma '
    '"\\"practice\\"" colon strarray comma "\\"wrap\\"" colon wrap comma '
    '"\\"items\\"" colon items ws "}"\n'
    'objectives ::= "[" ws objective (comma objective){0,5} ws "]"\n'
    'objective ::= "{" ws "\\"kp_id\\"" colon str comma "\\"text\\"" colon str ws "}"\n'
    'segments ::= "[" ws segment (comma segment){0,3} ws "]"\n'
    'segment ::= "{" ws "\\"id\\"" colon str comma "\\"kp_id\\"" colon str comma '
    '"\\"kind\\"" colon segkind comma "\\"goal\\"" colon str comma '
    '"\\"est_minutes\\"" colon number comma "\\"keypoints\\"" colon strarray comma '
    '"\\"approaches\\"" colon approaches comma "\\"examples\\"" colon examples comma '
    '"\\"misconceptions\\"" colon strarray comma "\\"checks\\"" colon strarray comma '
    '"\\"backfills\\"" colon array ws "}"\n'
    'segkind ::= "\\"concept\\"" | "\\"method\\"" | "\\"skill\\"" | "\\"review\\"" | "\\"practice\\""\n'
    'approaches ::= "[" ws approach (comma approach){3,7} ws "]"\n'
    'approach ::= "{" ws "\\"kind\\"" colon appkind comma "\\"keypoint\\"" colon ("\\"all\\"" | number) '
    'comma "\\"outline\\"" colon str ws "}"\n'
    'appkind ::= "\\"intuition\\"" | "\\"visual\\"" | "\\"example\\"" | "\\"formal\\"" | "\\"analogy\\"" | "\\"contrast\\""\n'
    'examples ::= "[" ws example (comma example){1,4} ws "]"\n'
    'example ::= "{" ws "\\"type\\"" colon str comma "\\"stem\\"" colon str comma '
    '"\\"answer\\"" colon value comma "\\"solution\\"" colon str ws "}"\n'
    'wrap ::= "{" ws "\\"summary_points\\"" colon strarray comma "\\"cards\\"" colon array ws "}"\n'
    'strarray ::= "[" ws (str (comma str)*)? ws "]"\n'
    + _JSON_RULES
)

LESSON_CHECKS_GRAMMAR = (
    'root ::= "</think>" ws "<items>" ws objects ws "</items>" ws\n'
    + _JSON_RULES
)


def lesson_plan_grammar(
    kp_ids: Collection[str],
    bank_ids: Collection[str] = (),
    example_bank_ids: Collection[str] | None = None,
) -> str:
    valid_kps = sorted({str(k).strip() for k in kp_ids if str(k).strip()})
    kpid_rule = (
        " | ".join(json.dumps(json.dumps(k, ensure_ascii=False)) for k in valid_kps)
        if valid_kps
        else "str"
    )
    valid_banks = sorted({str(b).strip() for b in bank_ids if str(b).strip()})
    valid_ex_banks = (
        valid_banks
        if example_bank_ids is None
        else sorted({str(b).strip() for b in example_bank_ids if str(b).strip()})
    )
    bank_rule = (
        'bankref ::= "{" ws "\\"bank_id\\"" colon bankid comma "\\"keypoints\\"" colon intarray '
        'comma "\\"fallback_hints\\"" colon hints ws "}"\n'
        f'bankid ::= {" | ".join(json.dumps(json.dumps(b, ensure_ascii=False)) for b in valid_banks)}\n'
        if valid_banks
        else ""
    )
    ex_bank_rule = (
        'bankex ::= "{" ws "\\"bank_id\\"" colon exbankid ws "}"\n'
        f'exbankid ::= {" | ".join(json.dumps(json.dumps(b, ensure_ascii=False)) for b in valid_ex_banks)}\n'
        if valid_ex_banks
        else ""
    )
    example_def = "bankex | shortex" if valid_ex_banks else "shortex"
    item_def = "bankref | genitem" if valid_banks else "genitem"
    single_kp = len(valid_kps) == 1
    segments_rule = (
        'segments ::= "[" ws segment ws "]"\n'
        'segchecks ::= "[" ws "\\"c1\\"" (comma "\\"c2\\"")? ws "]"\n'
        'planpractice ::= "[" ws "]"\n'
        'planitems ::= "{" ws "\\"c1\\"" colon itemdef comma "\\"c2\\"" colon itemdef '
        '(comma "\\"c3\\"" colon itemdef (comma "\\"c4\\"" colon itemdef (comma "\\"c5\\"" colon itemdef)?)?)? ws "}"\n'
        if single_kp
        else (
            'segments ::= "[" ws segment (comma segment){0,3} ws "]"\n'
            'segchecks ::= strarray\n'
            'planpractice ::= strarray\n'
            'planitems ::= "{" ws nonemptystr colon itemdef (comma nonemptystr colon itemdef){0,12} ws "}"\n'
        )
    )
    return (
        'root ::= "</think>" ws "<lesson_plan>" ws plan ws "</lesson_plan>" ws\n'
        'plan ::= "{" ws "\\"title\\"" colon nonemptystr comma "\\"est_minutes\\"" colon posint comma '
        '"\\"objectives\\"" colon objectives comma "\\"segments\\"" colon segments comma '
        '"\\"practice\\"" colon planpractice comma "\\"wrap\\"" colon wrap comma '
        '"\\"items\\"" colon planitems ws "}"\n'
        'objectives ::= "[" ws objective (comma objective){0,5} ws "]"\n'
        'objective ::= "{" ws "\\"kp_id\\"" colon kpid comma "\\"text\\"" colon nonemptystr ws "}"\n'
        + segments_rule
        + 'segment ::= "{" ws "\\"id\\"" colon nonemptystr comma "\\"kp_id\\"" colon kpid comma '
        '"\\"kind\\"" colon segkind comma "\\"goal\\"" colon nonemptystr comma '
        '"\\"est_minutes\\"" colon posint comma "\\"keypoints\\"" colon keypoints23 comma '
        '"\\"approaches\\"" colon approaches comma "\\"examples\\"" colon examples comma '
        '"\\"misconceptions\\"" colon strarray comma "\\"checks\\"" colon segchecks comma '
        '"\\"backfills\\"" colon array ws "}"\n'
        'segkind ::= "\\"concept\\"" | "\\"method\\"" | "\\"skill\\"" | "\\"review\\"" | "\\"practice\\""\n'
        'keypoints23 ::= "[" ws kpdesc comma kpdesc (comma kpdesc)? ws "]"\n'
        r'kpdesc ::= "\"" ([^"\\\x00-\x1F] | "\\" (["\\/bfnrt] | "u" [0-9a-fA-F]{4})){4,} "\""' + "\n"
        'approaches ::= "[" ws appint comma appvis comma appex comma appfor (comma approach){0,3} ws "]"\n'
        'appint ::= "{" ws "\\"kind\\"" colon "\\"intuition\\"" comma "\\"keypoint\\"" colon "\\"all\\"" comma "\\"outline\\"" colon nonemptystr ws "}"\n'
        'appvis ::= "{" ws "\\"kind\\"" colon "\\"visual\\"" comma "\\"keypoint\\"" colon "\\"all\\"" comma "\\"outline\\"" colon nonemptystr ws "}"\n'
        'appex ::= "{" ws "\\"kind\\"" colon "\\"example\\"" comma "\\"keypoint\\"" colon "\\"all\\"" comma "\\"outline\\"" colon nonemptystr ws "}"\n'
        'appfor ::= "{" ws "\\"kind\\"" colon "\\"formal\\"" comma "\\"keypoint\\"" colon "\\"all\\"" comma "\\"outline\\"" colon nonemptystr ws "}"\n'
        'approach ::= "{" ws "\\"kind\\"" colon appkind comma "\\"keypoint\\"" colon ("\\"all\\"" | [0-2]) '
        'comma "\\"outline\\"" colon nonemptystr ws "}"\n'
        'appkind ::= "\\"intuition\\"" | "\\"visual\\"" | "\\"example\\"" | "\\"formal\\"" | "\\"analogy\\"" | "\\"contrast\\""\n'
        'examples ::= "[" ws example comma example (comma example){0,2} ws "]"\n'
        f'example ::= {example_def}\n'
        + ex_bank_rule
        + 'shortex ::= "{" ws "\\"type\\"" colon "\\"short\\"" comma "\\"stem\\"" colon nonemptystr comma '
        '"\\"answer\\"" colon nonemptystr comma "\\"solution\\"" colon nonemptystr ws "}"\n'
        'numstr ::= "\\"" "-"? [0-9]+ (("." [0-9]+) | ("/" [1-9] [0-9]*))? "\\""\n'
        'wrap ::= "{" ws "\\"summary_points\\"" colon strarray comma "\\"cards\\"" colon array ws "}"\n'
        f'itemdef ::= {item_def}\n'
        + bank_rule
        + 'genitem ::= "{" ws "\\"kp_id\\"" colon kpid comma typedgen comma '
        '"\\"solution\\"" colon nonemptystr comma '
        '"\\"keypoints\\"" colon intarray comma '
        '"\\"variant_of\\"" colon (str | "null") comma '
        '"\\"fallback_hints\\"" colon hints ws "}"\n'
        'typedgen ::= genchoice | genshort | gennum | genrubric\n'
        'genchoice ::= "\\"type\\"" colon "\\"choice\\"" comma "\\"difficulty\\"" colon [1-3] comma '
        '"\\"stem\\"" colon nonemptystr comma "\\"options\\"" colon fourchoices comma "\\"answer\\"" colon choicekey\n'
        'fourchoices ::= "[" ws optA comma optB comma optC comma optD ws "]"\n'
        'optA ::= "{" ws "\\"key\\"" colon "\\"A\\"" comma "\\"text\\"" colon nonemptystr ws "}"\n'
        'optB ::= "{" ws "\\"key\\"" colon "\\"B\\"" comma "\\"text\\"" colon nonemptystr ws "}"\n'
        'optC ::= "{" ws "\\"key\\"" colon "\\"C\\"" comma "\\"text\\"" colon nonemptystr ws "}"\n'
        'optD ::= "{" ws "\\"key\\"" colon "\\"D\\"" comma "\\"text\\"" colon nonemptystr ws "}"\n'
        'choicekey ::= "\\"A\\"" | "\\"B\\"" | "\\"C\\"" | "\\"D\\""\n'
        'genshort ::= "\\"type\\"" colon "\\"short\\"" comma "\\"difficulty\\"" colon [1-3] comma '
        '"\\"stem\\"" colon nonemptystr comma "\\"answer\\"" colon nonemptystr\n'
        'gennum ::= "\\"type\\"" colon "\\"numeric\\"" comma "\\"difficulty\\"" colon [1-3] comma '
        '"\\"stem\\"" colon nonemptystr comma "\\"answer\\"" colon numstr\n'
        'genrubric ::= "\\"type\\"" colon ("\\"explain\\"" | "\\"steps\\"") comma "\\"difficulty\\"" colon [1-3] comma '
        '"\\"stem\\"" colon nonemptystr comma "\\"answer\\"" colon nonemptystr comma "\\"rubric\\"" colon rubriclist\n'
        'rubriclist ::= "[" ws rubricpt (comma rubricpt){0,3} ws "]"\n'
        'rubricpt ::= "{" ws "\\"id\\"" colon nonemptystr comma "\\"text\\"" colon nonemptystr comma "\\"required\\"" colon "true" ws "}"\n'
        'hints ::= "{" ws "\\"1\\"" colon nonemptystr comma "\\"2\\"" colon nonemptystr ws "}"\n'
        'intarray ::= "[" ws [0-2] (comma [0-2]){0,2} ws "]"\n'
        'strarray ::= "[" ws (str (comma str)*)? ws "]"\n'
        'posint ::= [1-9] [0-9]{0,2}\n'
        r'nonemptystr ::= "\"" ([^"\\\x00-\x1F] | "\\" (["\\/bfnrt] | "u" [0-9a-fA-F]{4}))+ "\""' + "\n"
        f'kpid ::= {kpid_rule}\n'
        + _JSON_RULES
    )


def lesson_checks_grammar(
    slots: Collection[Mapping[str, Any]],
) -> str:
    slot_list = [dict(slot) for slot in slots if isinstance(slot, Mapping) and str(slot.get("slot") or "").strip()]
    if not slot_list:
        return LESSON_CHECKS_GRAMMAR
    slot_rules: list[str] = []
    refs: list[str] = []
    for idx, slot in enumerate(slot_list):
        rule_name = f"slotitem{idx}"
        refs.append(rule_name)
        slot_lit = json.dumps(json.dumps(str(slot["slot"]), ensure_ascii=False))
        kp_lit = json.dumps(json.dumps(str(slot.get("kp_id") or ""), ensure_ascii=False))
        target_idx = int(slot.get("target_index", 0))
        variant_of = slot.get("variant_of")
        variant_lit = (
            json.dumps(json.dumps(str(variant_of), ensure_ascii=False))
            if isinstance(variant_of, str) and variant_of.strip()
            else '"null"'
        )
        allowed_kps = " | ".join(json.dumps(str(i)) for i in range(max(0, target_idx) + 1))
        kp_arr_rule = (
            f'kparr{idx} ::= "[" ws "0" ws "]"'
            if target_idx <= 0
            else f'kparr{idx} ::= "[" ws ({allowed_kps}) (comma ({allowed_kps})){{0,{target_idx}}} ws "]"'
        )
        slot_rules.append(
            f'{rule_name} ::= "{{" ws "\\"slot\\"" colon {slot_lit} comma "\\"kp_id\\"" colon {kp_lit} comma '
            f'"\\"target_index\\"" colon "{target_idx}" comma "\\"keypoints\\"" colon kparr{idx} comma '
            'typedcheck comma "\\"solution\\"" colon nonemptystr comma '
            f'"\\"variant_of\\"" colon {variant_lit} comma "\\"fallback_hints\\"" colon hints ws "}}"\n'
            f'{kp_arr_rule}'
        )
    seq = " comma ".join(refs)
    return (
        f'root ::= "</think>" ws "<items>" ws "[" ws {seq} ws "]" ws "</items>" ws\n'
        + "\n".join(slot_rules)
        + "\n"
        'typedcheck ::= choicecheck | shortcheck | numcheck\n'
        'choicecheck ::= "\\"type\\"" colon "\\"choice\\"" comma "\\"difficulty\\"" colon [1-3] comma '
        '"\\"stem\\"" colon nonemptystr comma "\\"options\\"" colon fourchoices comma "\\"answer\\"" colon choicekey\n'
        'fourchoices ::= "[" ws optA comma optB comma optC comma optD ws "]"\n'
        'optA ::= "{" ws "\\"key\\"" colon "\\"A\\"" comma "\\"text\\"" colon nonemptystr ws "}"\n'
        'optB ::= "{" ws "\\"key\\"" colon "\\"B\\"" comma "\\"text\\"" colon nonemptystr ws "}"\n'
        'optC ::= "{" ws "\\"key\\"" colon "\\"C\\"" comma "\\"text\\"" colon nonemptystr ws "}"\n'
        'optD ::= "{" ws "\\"key\\"" colon "\\"D\\"" comma "\\"text\\"" colon nonemptystr ws "}"\n'
        'choicekey ::= "\\"A\\"" | "\\"B\\"" | "\\"C\\"" | "\\"D\\""\n'
        'shortcheck ::= "\\"type\\"" colon "\\"short\\"" comma "\\"difficulty\\"" colon [1-3] comma '
        '"\\"stem\\"" colon nonemptystr comma "\\"answer\\"" colon nonemptystr\n'
        'numcheck ::= "\\"type\\"" colon "\\"numeric\\"" comma "\\"difficulty\\"" colon [1-3] comma '
        '"\\"stem\\"" colon nonemptystr comma "\\"answer\\"" colon numstr\n'
        'numstr ::= "\\"" "-"? [0-9]+ (("." [0-9]+) | ("/" [1-9] [0-9]*))? "\\""\n'
        'hints ::= "{" ws "\\"1\\"" colon nonemptystr comma "\\"2\\"" colon nonemptystr ws "}"\n'
        r'nonemptystr ::= "\"" ([^"\\\x00-\x1F] | "\\" (["\\/bfnrt] | "u" [0-9a-fA-F]{4}))+ "\""' + "\n"
        + _JSON_RULES
    )

COURSE_BRIEF_GRAMMAR = r'''
root ::= "</think>" ws "<brief>" ws "<summary>" summary "</summary>" ws (top ws){0,10} (defer ws){0,10} "</brief>" ws
summary ::= [^<>\r\n]{1,140}
top ::= "<top_point>" label "</top_point>"
defer ::= "<defer_point>" label "</defer_point>"
label ::= [^<>\r\n]{1,80}
ws ::= [ \t\r\n]{0,3}
'''.strip()

LESSON_RECAP_GRAMMAR = r'''
root ::= "</think>" ws "<recap>" ws body ws "</recap>" ws
body ::= [^<>]{4,600}
ws ::= [ \t\r\n]{0,3}
'''.strip()

ITEM_EQUIV_GRAMMAR = (
    'root ::= "<comparison><equivalent>" ("true" | "false") "</equivalent></comparison>"'
)


def kp_reduce_grammar(candidate_keys: Collection[str]) -> str | None:
    keys = sorted(dict.fromkeys(candidate_keys))
    if not keys or len(keys) > 64 or any(re.fullmatch(r"c\d{1,4}", key) is None for key in keys):
        return None
    allowed = " | ".join(json.dumps(key) for key in keys)
    max_merges = min(len(keys), 64)
    max_edges = min(len(keys) * 2, 32)
    return "\n".join([
        f'root ::= "</think>" (ws merge){{0,{max_merges}}} (ws edge){{0,{max_edges}}} (ws external){{0,8}} ws',
        'merge ::= "<merge>" ws "<name>" label "</name>" (ws member){1,8} ws "</merge>"',
        'member ::= "<member>" key "</member>"',
        'edge ::= "<edge>" ws "<before>" key "</before>" ws "<after>" key "</after>" ws "</edge>"',
        'external ::= "<external>" ws "<name>" label "</name>" (ws usedby){2,6} ws "</external>"',
        'usedby ::= "<used_by>" key "</used_by>"',
        f"key ::= {allowed}",
        r'label ::= [^<>\r\n]{1,60}',
        r'ws ::= [ \t\r\n]{0,3}',
    ])


def exam_segment_grammar(valid_pages: Collection[int], *, partial: bool = False) -> str | None:
    pages = sorted({int(page) for page in valid_pages if int(page) >= 1})
    if not pages or len(pages) > 64:
        return None
    page_choices = " | ".join(json.dumps(str(page)) for page in pages)
    min_items = 0 if partial else 1
    max_items = 6 if len(pages) <= 2 else 12
    return "\n".join([
        f'root ::= "</think>" ws paper (ws item){{{min_items},{max_items}}} ws',
        'paper ::= "<paper>" ws "<name>" optline "</name>" ws "<year>" optyear "</year>" ws "<full_score>" optnum "</full_score>" ws "</paper>"',
        'item ::= "<item>" ws "<no>" shortline "</no>" ws "<parent_no>" optshort "</parent_no>" ws '
        '(choicebody | openbody) ws '
        '"<answer>" optbody "</answer>" ws "<solution>" optbody "</solution>" ws '
        '"<score>" optnum "</score>" ws "<difficulty>" [1-3] "</difficulty>" ws "<pages>" pagelist "</pages>" ws "</item>"',
        'choicebody ::= "<type>" choicetype "</type>" ws "<stem>" body "</stem>" (ws option){2,6}',
        'openbody ::= "<type>" opentype "</type>" ws "<stem>" body "</stem>"',
        'option ::= "<option>" ws "<key>" optkey "</key>" ws "<text>" line "</text>" ws "</option>"',
        'choicetype ::= "choice" | "multi"',
        'opentype ::= "numeric" | "blank" | "short" | "proof" | "essay" | "steps" | "explain"',
        f"page ::= {page_choices}",
        'pagelist ::= page ("," [ ]? page){0,4}',
        r'optkey ::= [A-Za-z0-9]{1,8}',
        r'shortline ::= [^<>\r\n]{1,32}',
        r'optshort ::= [^<>\r\n]{0,32}',
        r'line ::= [^<>\r\n]{1,320}',
        r'optline ::= [^<>\r\n]{0,160}',
        r'optyear ::= "" | [0-9]{4}',
        r'optnum ::= "" | [0-9]{1,4} ("." [0-9]{1,2})?',
        r'body ::= safechar{1,1600}',
        r'optbody ::= safechar{0,1200}',
        r'safechar ::= [^<>] | "<" [^A-Za-z_/] | ">"',
        r'ws ::= [ \t\r\n]{0,3}',
    ])


def diagnostic_generate_grammar(kp_ids: Collection[str], *, max_items: int = 6) -> str | None:
    ids = sorted(dict.fromkeys(str(k).strip() for k in kp_ids if str(k).strip()))
    if not ids or len(ids) > 32:
        return None
    kp_choices = " | ".join(json.dumps(k, ensure_ascii=False) for k in ids)
    cap = max(1, min(int(max_items), 6))
    return "\n".join([
        f'root ::= "</think>" ws (("<none></none>") | (item (ws item){{0,{cap - 1}}})) ws',
        'item ::= "<item>" ws "<kp>" kpid "</kp>" ws (choicebody | numbody) ws '
        '"<solution>" body "</solution>" ws "<difficulty>" [1-3] "</difficulty>" ws "</item>"',
        'choicebody ::= "<type>choice</type>" ws "<stem>" body "</stem>" ws '
        'optA ws optB ws optC ws optD ws "<answer>" choicekey "</answer>"',
        'numbody ::= "<type>numeric</type>" ws "<stem>" body "</stem>" ws "<answer>" numval "</answer>"',
        'optA ::= "<option><key>A</key><text>" line "</text></option>"',
        'optB ::= "<option><key>B</key><text>" line "</text></option>"',
        'optC ::= "<option><key>C</key><text>" line "</text></option>"',
        'optD ::= "<option><key>D</key><text>" line "</text></option>"',
        'choicekey ::= "A" | "B" | "C" | "D"',
        'numval ::= "-"? [0-9]+ (("." [0-9]+) | ("/" [1-9] [0-9]*))?',
        f"kpid ::= {kp_choices}",
        r'line ::= [^<>\r\n]{1,220}',
        r'body ::= [^<>\r\n]{4,600}',
        r'ws ::= [ \t\r\n]{0,3}',
    ])


def rubric_cover_grammar(rubric_ids: Collection[str]) -> str | None:
    keys = sorted(dict.fromkeys(str(k).strip() for k in rubric_ids if str(k).strip()))
    if not keys or len(keys) > 32 or any(re.fullmatch(r"[\w.-]{1,40}", key) is None for key in keys):
        return None
    allowed = " | ".join(json.dumps(key, ensure_ascii=False) for key in keys)
    return "\n".join([
        f'root ::= "<coverage>" ws (covered ws){{0,{len(keys)}}} "</coverage>"',
        'covered ::= "<covered>" rid "</covered>"',
        f"rid ::= {allowed}",
        r'ws ::= [ \t\r\n]{0,3}',
    ])


def lesson_check_scope_grammar(*, has_variant: bool) -> str:
    variant_part = (
        'ws "<variant_base_asked>" shortline "</variant_base_asked>" ws '
        '"<variant_compare>" reason "</variant_compare>" ws '
        '"<same_pattern>" ("false" | "true") "</same_pattern>" '
        if has_variant
        else ""
    )
    return (
        'root ::= "<scope>" ws '
        '"<asked>" shortline "</asked>" ws '
        '"<steps>" reason "</steps>" ws '
        '"<target_compare>" reason "</target_compare>" ws '
        '"<requires_target>" ("false" | "true") "</requires_target>" ws '
        '"<later_compare>" reason "</later_compare>" ws '
        '"<uses_later>" ("true" | "false") "</uses_later>" '
        f'{variant_part}ws "</scope>" ws\n'
        'shortline ::= [^<>\\r\\n]{4,200}\n'
        'reason ::= [^<>\\r\\n]{16,300}\n'
        'ws ::= [ \\t\\r\\n]{0,2}'
    )


@dataclass(frozen=True)
class LocalTaggedVariant(Generic[T]):
    prompt_name: str
    variables: Mapping[str, str]
    grammar: str
    parse: Callable[[str], T]
    protocol: str = LLAMA_CPP_QWEN
    max_tokens: int = 1024
