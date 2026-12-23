"""A right answer is right in every usual way of writing it, and a wrong one stays wrong.

The tables hold what students really type: units, thousands separators, percent, fractions, powers
of ten, full-width characters, Chinese and English punctuation, capitals, spaces and "x = 3".
"""

from __future__ import annotations

import asyncio

import pytest

from app.learning.answer_marking import grade_answer, reading_of
from app.providers.errors import ProviderUnavailableError
from app.teaching.understanding import InvalidAnswer, grade_objective

SPEED = "一辆小车 2 s 内走了 10 m，它每秒走多远？（单位：m/s）"
SPEED_EN = "A car covers 10 m in 2 s. What is its speed in m/s?"


def mark(kind: str, stem: str, reference: object, typed: object, **more) -> str:
    item = {"type": kind, "stem": stem, "answer": reference, "verify": {"status": "verified"}, **more}
    try:
        return grade_objective(item, typed)["verdict"]
    except InvalidAnswer:
        return "unreadable"


RIGHT = [
    # physics: units, conversions, full-width characters, a written calculation
    ("numeric", SPEED, "5", "5 m/s"),
    ("numeric", SPEED, "5", "5m/s"),
    ("numeric", SPEED, "5", "５　ｍ／ｓ"),
    ("numeric", SPEED, "5", "5米/秒"),
    ("numeric", SPEED, "5", "5 米每秒"),
    ("numeric", SPEED, "5", "5 m·s⁻¹"),
    ("numeric", SPEED, "5", "5 m s^-1"),
    ("numeric", SPEED, "5", "18 km/h"),
    ("numeric", SPEED, "5", "18千米/小时"),
    ("numeric", SPEED, "5", "v = 5 m/s"),
    ("numeric", SPEED, "5", "v = s/t = 10/2 = 5 m/s"),
    ("numeric", SPEED, "5", "答案是5"),
    ("numeric", SPEED, "5", "约5"),
    ("numeric", SPEED, "5", "5。"),
    ("numeric", SPEED_EN, "5", "5 metres per second"),
    ("numeric", SPEED_EN, "5", "The answer is 5 m/s."),
    ("numeric", SPEED_EN, "5 m/s", "5"),
    ("numeric", "小车每秒走多少米？", "5", "5米/秒"),
    ("numeric", "小车每秒走多少米？", "5", "5 m"),
    ("numeric", "How many metres does the car cover per second?", "5", "5 m/s"),
    ("numeric", "地球到月球约有多少千米？", "380000", "38万千米"),
    ("numeric", "地球到月球约有多少千米？", "380000", "3.8×10⁵ km"),
    ("numeric", "地球到月球约有多少千米？", "380000", "3.8*10^8 m"),
    ("numeric", "2 kg 的物体受到的重力是多少牛？（g 取 9.8 N/kg）", "19.6", "19.6N"),
    ("numeric", "2 kg 的物体受到的重力是多少牛？（g 取 9.8 N/kg）", "19.6", "19.6 牛顿"),
    ("numeric", "2 kg 的物体受到的重力是多少牛？（g 取 9.8 N/kg）", "19.6", "0.0196 kN"),
    ("numeric", "一节课有多少分钟？", "45", "45分钟"),
    ("numeric", "一节课有多少分钟？", "45", "0.75小时"),
    ("numeric", "电影放了多少分钟？", "90", "1小时30分"),
    ("numeric", "电影放了多少分钟？", "90", "1 h 30 min"),
    ("numeric", "室外温度是多少？（单位：℃）", "-5", "—5 ℃"),
    ("numeric", "室外温度是多少？（单位：℃）", "-5", "零下5度"),
    ("numeric", "角 A 是多少度？", "60", "∠A=60°"),
    # mathematics: the same number in other notations
    ("numeric", "解方程 2x = 6。", "3", "x=3"),
    ("numeric", "解方程 2x = 6。", "3", "x = 3"),
    ("numeric", "解方程 2x = 6。", "3", "ｘ＝３"),
    ("numeric", "解方程 2x = 6。", "3", "答：3。"),
    ("numeric", "解方程 2x = 6。", "3", "3.0"),
    ("numeric", "解方程 2x = 6。", "3", "三"),
    ("numeric", "解方程 2x = 6。", "3", "+3"),
    ("numeric", "抛一枚硬币，正面朝上的可能性有多大？", "0.5", "1/2"),
    ("numeric", "抛一枚硬币，正面朝上的可能性有多大？", "0.5", "50%"),
    ("numeric", "抛一枚硬币，正面朝上的可能性有多大？", "0.5", "５０％"),
    ("numeric", "抛一枚硬币，正面朝上的可能性有多大？", "0.5", "½"),
    ("numeric", "抛一枚硬币，正面朝上的可能性有多大？", "0.5", "2/4"),
    ("numeric", "抛一枚硬币，正面朝上的可能性有多大？", "0.5", ".5"),
    ("numeric", "抛一枚硬币，正面朝上的可能性有多大？", "0.5", "0。5"),
    ("numeric", "抛一枚硬币，正面朝上的可能性有多大？", "0.5", "二分之一"),
    ("numeric", "抛一枚硬币，正面朝上的可能性有多大？", "0.5", "百分之五十"),
    ("numeric", "抛一枚硬币，正面朝上的可能性有多大？", "0.5", "$\\frac{1}{2}$"),
    ("numeric", "3 个饼平均分给 2 个人，每人几个？", "1.5", "1½"),
    ("numeric", "3 个饼平均分给 2 个人，每人几个？", "1.5", "1 1/2"),
    ("numeric", "3 个饼平均分给 2 个人，每人几个？", "1.5", "一又二分之一"),
    ("numeric", "3 个饼平均分给 2 个人，每人几个？", "1.5", "1.5个"),
    ("numeric", "2 - 5 = ?", "-3", "－3"),
    ("numeric", "2 - 5 = ?", "-3", "—3"),
    ("numeric", "2 - 5 = ?", "-3", "负3"),
    ("numeric", "2 - 5 = ?", "-3", "minus three"),
    ("numeric", "10 × 100 = ?", "1000", "1,000"),
    ("numeric", "10 × 100 = ?", "1000", "1，000"),
    ("numeric", "10 × 100 = ?", "1000", "one thousand"),
    ("numeric", "30 万写成数字是多少？", "300000", "300 000"),
    ("numeric", "光每秒走多少千米？", "300000", "3e5"),
    ("numeric", "光每秒走多少千米？", "300000", "3×10^5"),
    ("numeric", "光每秒走多少千米？", "300000", "3x10⁵"),
    ("numeric", "光每秒走多少千米？", "300000", "三十万"),
    ("numeric", "1 除以 3 等于多少？", "0.333", "1/3"),
    ("numeric", "1 除以 3 等于多少？", "1/3", "0.333"),
    ("numeric", "把 18 km/h 换算成 m/s。", "5", "5 m/s"),
    ("numeric", "把 0.25 化成分数。", "1/4", "1/4"),
    ("numeric", "把 1/4 化成百分数。", "25%", "25％"),
    ("short", "解方程 2x = 6。", "x=3", "x = 3"),
    ("short", "解方程 2x = 6。", "x=3", "3"),
    ("short", "写出这条直线的方程。", "y=2x+1", "y = 2x + 1"),
    ("short", "写出这条直线的方程。", "y=2x+1", "ｙ＝２ｘ＋１"),
    ("short", "解方程 x² + x = 6。", "x=2或x=-3", "x = -3 或 x = 2"),
    ("short", "解方程 x² + x = 6。", "x=2或x=-3", "x₁=2，x₂=-3"),
    ("short", "边长为 1 的正方形对角线多长？", "√2", "\\sqrt{2}"),
    ("short", "写出面积公式。", "x²", "x^2"),
    ("short", "点 P 的坐标是什么？", "(2,3)", "（2， 3）"),
    ("short", "3 和 5 谁大？填 > 或 <。", "3<5", "3 ＜ 5"),
    # chemistry: subscripts, charges, equations
    ("short", "水的化学式是什么？", "H2O", "Ｈ2O"),
    ("short", "水的化学式是什么？", "H2O", "H₂O"),
    ("short", "水的化学式是什么？", "H2O", "h2o"),
    ("short", "水的化学式是什么？", "H2O", "$H_2O$"),
    ("short", "食盐的主要成分是什么？写化学式。", "NaCl", "NaCl。"),
    ("short", "写出硫酸根离子的符号。", "SO4^2-", "SO₄²⁻"),
    ("short", "写出硫酸根离子的符号。", "SO4^2-", "SO42-"),
    ("short", "写出铁离子的符号。", "Fe^3+", "Fe3+"),
    ("short", "写出氢气燃烧的化学方程式。", "2H2+O2=2H2O", "2H₂ + O₂ → 2H₂O"),
    ("short", "写出氢气燃烧的化学方程式。", "2H2+O2=2H2O", "O2 + 2H2 = 2H2O"),
    ("numeric", "4 g NaOH 配成 0.5 L 溶液，浓度是多少 mol/L？", "0.2", "0.2 mol·L⁻¹"),
    ("numeric", "4 g NaOH 配成 0.5 L 溶液，浓度是多少 mol/L？", "0.2", "200 mmol/L"),
    ("numeric", "标准状况下 1 mol 气体的体积是多少升？", "22.4", "22.4 l"),
    ("numeric", "标准状况下 1 mol 气体的体积是多少升？", "22.4", "22400 mL"),
    # biology
    ("short", "Which organelle releases energy?", "Mitochondria", "mitochondria"),
    ("short", "Which organelle releases energy?", "Mitochondria", "MITOCHONDRIA."),
    ("short", "植物怎样制造有机物？", "光合作用", "光合作用。"),
    ("short", "植物怎样制造有机物？", "光合作用", "光合 作用"),
    ("short", "植物怎样制造有机物？", "光合作用", "“光合作用”"),
    ("short", "Which molecule carries the genes?", "DNA", "dna"),
    ("numeric", "人的体细胞有多少条染色体？", "46", "46条"),
    ("numeric", "人的体细胞有多少条染色体？", "46", "四十六条"),
    ("numeric", "How many chromosomes does a human body cell have?", "46", "46 chromosomes"),
    ("numeric", "Aa 与 Aa 杂交，后代中 aa 占百分之几？", "25", "25%"),
    ("numeric", "Aa 与 Aa 杂交，后代中 aa 占多大比例？", "1/4", "25%"),
    # history
    ("numeric", "中华人民共和国成立于哪一年？", "1949", "1949年"),
    ("short", "中华人民共和国成立于哪一年？", "1949年", "1949"),
    ("short", "中华人民共和国成立于哪一年？", "1949年", "公元1949年"),
    ("short", "中华人民共和国成立于哪一年？", "1949年", "一九四九年"),
    ("short", "中华人民共和国成立于哪一天？", "1949年10月1日", "1949.10.1"),
    ("short", "中华人民共和国成立于哪一天？", "1949年10月1日", "1949-10-01"),
    ("short", "中华人民共和国成立于哪一天？", "1949年10月1日", "一九四九年十月一日"),
    ("short", "When was the republic founded?", "October 1, 1949", "1 Oct 1949"),
    ("short", "秦统一六国是在哪一年？", "公元前221年", "前221年"),
    ("short", "秦统一六国是在哪一年？", "公元前221年", "221 BC"),
    ("short", "Who crowned himself in 1804?", "Napoleon Bonaparte", "napoleon  bonaparte"),
    ("short", "司马迁写了哪部书？", "《史记》", "史记"),
    ("short", "1939 年爆发了什么战争？", "第二次世界大战", "第2次世界大战"),
    # English
    ("short", "She ___ (go) home. Use the present perfect.", "has gone", "has  gone"),
    ("short", "She ___ (go) home. Use the present perfect.", "has gone", "Has gone."),
    ("short", "___ raining. (it is)", "it's", "it’s"),
    ("short", "He ___ like tea. (do not)", "doesn't", "doesn‘t"),
    ("short", "What is F = ma called?", "Newton's second law", "newton's second law"),
    ("short", "What is the capital of France?", "Paris", "Paris."),
    ("short", "What is the capital of France?", "Paris", "paris"),
    ("short", "He ___ a book. (have)", "has", "Has"),
    # true or false
    ("short", "地球绕着太阳转，对吗？", "对", "正确"),
    ("short", "地球绕着太阳转，对吗？", "对", "√"),
    ("short", "The earth is flat. True or false?", "False", "F"),
    ("short", "太阳绕着地球转，对吗？", "错误", "×"),
    # options
    ("choice", "2 + 2 = ?", "B", "ｂ", ),
    ("choice", "2 + 2 = ?", "B", "B."),
    ("choice", "2 + 2 = ?", "B", "（B）"),
    ("choice", "2 + 2 = ?", "B", "选B"),
    ("choice", "2 + 2 = ?", "B", "four"),
    ("multi", "哪些是偶数？", "BC", "C、B"),
    ("multi", "哪些是偶数？", "BC", "b和c"),
]

# What a rule can decide alone: the value is another one.
WRONG = [
    ("numeric", SPEED, "5", "5 km/h"),
    ("numeric", SPEED, "5", "5 m"),
    ("numeric", SPEED, "5", "50 m/s"),
    ("numeric", SPEED, "5", "-5 m/s"),
    ("numeric", SPEED, "5", "5 m/s²"),
    ("numeric", SPEED, "5", "5%"),
    ("numeric", SPEED, "5", "v = 6 m/s"),
    ("numeric", SPEED, "5", "18"),
    ("numeric", "2 kg 的物体受到的重力是多少牛？（g 取 9.8 N/kg）", "19.6", "19.6 kg"),
    ("numeric", "压强是多少千帕？", "100", "100 Pa"),
    ("numeric", "灯泡的功率是多少瓦？", "60", "60 kW"),
    ("numeric", "标准状况下 1 mol 气体的体积是多少升？", "22.4", "22.4 mL"),
    ("numeric", "4 g NaOH 配成 0.5 L 溶液，浓度是多少 mol/L？", "0.2", "0.2 mol"),
    ("numeric", "电影放了多少分钟？", "90", "1小时20分"),
    ("numeric", "汽车每小时行 60 千米，3 小时行多少千米？", "180", "180 km/h"),
    ("numeric", "How many km does a car at 60 km per hour cover in 3 h?", "180", "180 km/h"),
    ("numeric", "解方程 2x = 6。", "3", "x = -3"),
    ("numeric", "解方程 2x = 6。", "3", "4"),
    ("numeric", "抛一枚硬币，正面朝上的可能性有多大？", "0.5", "0.5%"),
    ("numeric", "抛一枚硬币，正面朝上的可能性有多大？", "0.5", "5"),
    ("numeric", "抛一枚硬币，正面朝上的可能性有多大？", "0.5", "1/3"),
    ("numeric", "3 个饼平均分给 2 个人，每人几个？", "1.5", "11/2"),
    ("numeric", "3 个饼平均分给 2 个人，每人几个？", "1.5", "2/3"),
    ("numeric", "2 - 5 = ?", "-3", "3"),
    ("numeric", "一打有几个？", "12", "12.4"),
    ("numeric", "1200 + 34 = ?", "1234", "1230"),
    ("numeric", "光每秒走多少千米？", "300000", "3×10^6"),
    ("numeric", "光每秒走多少千米？", "300000", "3×10^-5"),
    ("numeric", "光每秒走多少千米？", "300000", "3万"),
    ("numeric", "圆的周长大约是多少？", "3.14", "3.15"),
    ("numeric", "圆的周长大约是多少？", "3.14", "314"),
    ("numeric", "人的体细胞有多少条染色体？", "46", "23条"),
    ("numeric", "Aa 与 Aa 杂交，后代中 aa 占多大比例？", "1/4", "75%"),
    # the question's own figure, given back in the old form
    ("numeric", "把 18 km/h 换算成 m/s。", "5", "18 km/h"),
    ("numeric", "18 km/h = ____ m/s", "5", "18 km/h"),
    ("numeric", "把 0.25 化成分数。", "1/4", "0.25"),
    ("numeric", "约分：2/4 = ?", "1/2", "2/4"),
    ("numeric", "Round 3.14159 to two decimal places.", "3.14", "3.14159"),
    ("short", "用科学记数法表示 300000。", "3×10^5", "300000"),
    ("short", "中华人民共和国成立于哪一年？", "1949年", "1948年"),
    ("short", "中华人民共和国成立于哪一天？", "1949年10月1日", "1949.1.10"),
    ("short", "秦统一六国是在哪一年？", "公元前221年", "公元前212年"),
    ("short", "解方程 2x = 6。", "x=3", "x=-3"),
    ("short", "解方程 x² + x = 6。", "x=2或x=-3", "x=2"),
    ("short", "地球绕着太阳转，对吗？", "对", "不对"),
    ("short", "The earth is flat. True or false?", "False", "true"),
    ("choice", "2 + 2 = ?", "B", "A"),
    ("multi", "哪些是偶数？", "BC", "B"),
    ("multi", "哪些是偶数？", "BC", "ABC"),
]

# Texts that look alike. Without a second opinion they are never waved through.
NOT_THE_SAME = [
    ("numeric", "2.5 × 5 = ?", "12.5", "12.54"),
    ("numeric", "1 除以 3 等于多少？", "1/3", "0.3"),
    ("short", "点 P 的坐标是什么？", "(2,3)", "(3,2)"),
    ("short", "写出不等式的解集。", "[1,2)", "(1,2]"),
    ("short", "写出不等式的解集。", "x>3", "x≥3"),
    ("short", "写出不等式的解集。", "x>3", "x<3"),
    ("short", "写出这条直线的方程。", "y=2x+1", "y=2x-1"),
    ("short", "边长为 1 的正方形对角线多长？", "√2", "2"),
    ("short", "把 5 个人排成一排有几种排法？写成阶乘。", "5!", "5"),
    ("short", "x 趋近于什么？", "x→0", "x=0"),
    ("short", "一氧化碳的化学式是什么？", "CO", "Co"),
    ("short", "一氧化碳的化学式是什么？", "CO", "co"),
    ("short", "一氧化碳的化学式是什么？", "CO", "CO2"),
    ("short", "磁铁矿的主要成分是什么？", "Fe3O4", "Fe2O3"),
    ("short", "写出硫酸根离子的符号。", "SO4^2-", "SO3^2-"),
    ("short", "写出铁离子的符号。", "Fe^3+", "Fe2+"),
    ("short", "写出超氧根离子的符号。", "O2^-", "O2-"),
    ("short", "写出氢气燃烧的化学方程式。", "2H2+O2=2H2O", "H2+O2=H2O"),
    ("short", "写出氢气燃烧的化学方程式。", "2H2+O2=2H2O", "2H2+O2=2H2O2"),
    ("short", "生石灰溶于水时放热还是吸热？", "放热", "吸热"),
    ("short", "杂合子的基因型是什么？", "Aa", "aa"),
    ("short", "杂合子的基因型是什么？", "Aa", "AA"),
    ("short", "体细胞怎样分裂？", "有丝分裂", "减数分裂"),
    ("short", "How do body cells divide?", "mitosis", "meiosis"),
    ("short", "Which molecule carries the message?", "RNA", "DNA"),
    ("short", "谁统一了六国？", "秦始皇", "汉武帝"),
    ("short", "Which war began in 1914?", "World War I", "World War II"),
    ("short", "工业革命开始于哪个世纪？", "十八世纪", "十九世纪"),
    ("short", "秦统一六国是在哪一年？", "公元前221年", "221年"),
    ("short", "She ___ (go) to school every day.", "goes", "go"),
    ("short", "She ___ (go) home. Use the present perfect.", "has gone", "have gone"),
    ("short", "The dog wags ___ tail.", "its", "it's"),
    ("short", "___ raining. (it is)", "it's", "its"),
    ("short", "I ___ your advice.", "accept", "except"),
    ("short", "One child, two ___.", "children", "child"),
    ("short", "Write the number 2 in words.", "two", "2"),
    ("short", "He is a ___ writer. (well known)", "well-known", "wellknown"),
    ("short", "水能灭这种火吗？", "不能", "能"),
]

# Perhaps right, perhaps not: a rule may neither accept these nor call them wrong.
OPEN = [
    ("short", "Which organelle releases energy?", "Mitochondria", "the powerhouse of the cell"),
    ("short", "一氧化碳的化学式是什么？", "CO", "一氧化碳"),
    ("short", "谁统一了六国？", "秦始皇", "嬴政"),
    ("short", "What is the capital of the United Kingdom?", "London", "Londn"),
    ("short", "1939 年爆发了什么战争？", "第二次世界大战", "二战"),
    ("numeric", "光每秒走多少米？", "299792458", "3×10^8 m/s"),
    ("numeric", "1 mol 物质含有多少个微粒？", "6.022×10^23", "6.02×10²³"),
    ("numeric", "圆的周长大约是多少？", "3.14", "3.1416"),
    ("numeric", "Round the result to three decimal places.", "3.142", "3.14"),
]

UNREADABLE = [
    "not a number", "√4", "2^3", "1²", "1 2", "3,14", "2,5", "1/0", "5 or 6", "x=5, y=6", "±5", "<5", "小于5", "不是5", "5 bananas",
    "2x=10", "x", "？", "1+4", "a5", "5/6/7", "1e99999", "9" * 5000,
]


@pytest.mark.parametrize(("kind", "stem", "reference", "typed"), RIGHT)
def test_a_right_answer_is_right_in_every_usual_form(kind, stem, reference, typed):
    options = {"A": "three", "B": "four", "C": "six"} if kind in {"choice", "multi"} else None
    assert mark(kind, stem, reference, typed, options=options) == "correct"


@pytest.mark.parametrize(("kind", "stem", "reference", "typed"), WRONG)
def test_another_value_is_wrong(kind, stem, reference, typed):
    options = {"A": "three", "B": "four", "C": "six"} if kind in {"choice", "multi"} else None
    assert mark(kind, stem, reference, typed, options=options) == "incorrect"


@pytest.mark.parametrize(("kind", "stem", "reference", "typed"), NOT_THE_SAME)
def test_a_similar_looking_answer_is_not_waved_through(kind, stem, reference, typed):
    assert mark(kind, stem, reference, typed) in {"incorrect", "unjudged"}


@pytest.mark.parametrize(("kind", "stem", "reference", "typed"), OPEN)
def test_what_a_rule_cannot_decide_stays_open(kind, stem, reference, typed):
    assert mark(kind, stem, reference, typed) == "unjudged"


@pytest.mark.parametrize("typed", UNREADABLE)
def test_what_is_not_one_number_is_not_marked(typed):
    assert mark("numeric", SPEED, "5", typed) == "unreadable"


def _item(kind, stem, answer, **more):
    return {"type": kind, "stem": stem, "answer": answer, "verify": {"status": "verified"}, **more}


def test_the_student_learns_what_is_expected_but_not_more_than_the_question_says():
    numeric = _item("numeric", SPEED, "5")
    assert reading_of(numeric, "5 m/s") == {"status": "ok"}
    assert reading_of(numeric, " ") == reading_of(numeric, None) == {"status": "empty"}
    assert reading_of(numeric, "√25") == {
        "status": "unreadable", "reason": "calculation", "expected": {"kind": "number", "unit": "m/s"},
    }
    silent = _item("numeric", "How heavy is it?", "5 kg")  # the unit is part of the answer
    assert reading_of(silent, "heavy")["expected"] == {"kind": "number", "unit": None}
    assert reading_of(_item("short", "Capital of France?", "Paris"), "I am not sure") == {"status": "ok"}


def test_very_long_answers_are_handled_at_once():
    for text in ("BC" * 20000, "1" * 20000, "(" * 20000, "a.b " * 20000):
        assert mark("short", "写出硫酸根离子的符号。", "SO4^2-", text) == "unjudged"
        assert mark("numeric", SPEED, "5", text) == "unreadable"


class Judge:
    def __init__(self, opinion):
        self.opinion, self.calls = opinion, 0

    async def complete_tagged(self, role, prompt_name, variables, *, parse, **_options):
        self.calls += 1
        if isinstance(self.opinion, Exception):
            raise self.opinion
        return parse(f"<check><verdict>{self.opinion}</verdict><reason>why</reason></check>")


def _judged(item, typed, opinion):
    judge = Judge(opinion)
    result = asyncio.run(grade_answer(judge, item, typed))
    return result["verdict"], result["judged_by"], judge.calls


def test_the_model_only_decides_what_the_rules_leave_open():
    capital = _item("short", "What is the capital of France?", "Paris")
    assert _judged(capital, "paris", "incorrect") == ("correct", "exact", 0)
    assert _judged(capital, "the city of Paris", "correct") == ("correct", "model", 1)
    assert _judged(capital, "Lyon", "incorrect") == ("incorrect", "model", 1)
    assert _judged(capital, "Lyon", "unclear") == ("unjudged", "exact", 1)
    offline = ProviderUnavailableError(provider="test", public_detail="offline")
    assert _judged(capital, "Lyon", offline) == ("unjudged", "exact", 1)


def test_a_unit_that_nothing_explains_is_looked_at_but_never_blocks_a_right_number():
    length = _item("numeric", "How long is it?", "5")
    offline = ProviderUnavailableError(provider="test", public_detail="offline")
    assert _judged(length, "5 kg", "incorrect") == ("incorrect", "model", 1)
    assert _judged(length, "5 m", "correct") == ("correct", "exact", 1)
    assert _judged(length, "5 m", offline) == ("correct", "exact", 1)
