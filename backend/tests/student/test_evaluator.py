"""没有动态执行路径的六行模板评测。"""

import pytest
from backend.student.catalog import ITEMS
from backend.student.errors import Fault
from backend.student.evaluator import grade, parse, trial

Q = ITEMS["I1"]


@pytest.mark.parametrize(
    "condition,actual",
    [
        ("> 60", 1),
        (">= 61", 1),
        ("> 61", 0),
        ("== 61", 1),
        ("!= 61", 0),
        ("< 61", 0),
        ("<= 61", 1),
        ("% 2 == 1", 1),
    ],
)
def test_behavior_at_61(condition, actual):
    code = Q.starter.replace("> 60", condition)
    assert trial(Q, code, [61])["results"][0]["actual"] == actual


@pytest.mark.parametrize(
    "before,after",
    [
        ("count_pass", "pass"),
        ("scores", "items"),
        ("for s", "for scores"),
        ("n = 0", "n = 01"),
        ("n = 0", "n = -1000001"),
        ("s > 60", "s % 0 > 60"),
        ("s > 60", "s % 0001 >= 60"),
        ("s > 60", "s >= 60 or True"),
        ("n += 1", "n += s * s"),
        ("n += 1", "n += scores"),
        ("n += 1", "n = n + 1"),
        ("return n", "return n()"),
        ("return n", "return n; pass"),
        ("return n", "return -n"),
        ("return n", ""),
        ("    for", "  for"),
        ("s > 60", "scores > 60"),
        ("def", "async def"),
        ("s > 60", "s > " + "9" * 2200),
        ("n = 0", "n = 4.5"),
        ("return n", "return n\x00"),
        ("n = 0", "n = 0\n    print(1)"),
    ],
)
def test_rejected_template(before, after):
    with pytest.raises(Fault, match=".") as issue:
        parse(Q, Q.starter.replace(before, after))
    assert issue.value.code == "UNSUPPORTED_SYNTAX"


@pytest.mark.parametrize("name", ["for", "class", "None", "scores", "__debug__", "s", "2_", "注"])
def test_bad_names(name):
    code = (
        Q.starter.replace("n = ", name + " = ")
        .replace("n +=", name + " +=")
        .replace("return n", "return " + name)
    )
    with pytest.raises(Fault):
        parse(Q, code)


def test_custom_syntax_and_comments():
    template = "def count_pass( scores ):\r\n\tanswer = -1\n\tfor v in scores:\n\t\tif v % 2 != 0:\n\t\t\tanswer -= -2\n\treturn answer"
    code = "# 中文注释\n\n" + template + "  # 解答"
    assert parse(Q, code).calculate([59, 60, 61]) == 3


@pytest.mark.parametrize(
    "key,before,after",
    [
        ("I1", "> 60", ">= 60"),
        ("I2", "+= 1", "+= x"),
        ("I3", "!= 0", "== 0"),
        ("V1", "> 99", ">= 99"),
        ("V2", "+= 1", "+= x"),
        ("V3", "!= 0", "== 0"),
    ],
)
def test_all_six_tasks(key, before, after):
    item = ITEMS[key]
    assert grade(item, "T1", item.starter)[0]["status"] != "passed"
    code = item.starter.replace(before, after)
    result, evidence = grade(item, "T1", code)
    assert (result["provisional_score"], result["probe_status"]) == (100, "clear")
    assert len(result["public_results"]) == 3 and len(evidence["cases"]) == 5
    assert parse(item, code).calculate([item.low, item.high]) == item.reference(
        [item.low, item.high]
    )


def test_probe_all_singletons_and_empty_set():
    # 一个特意能通过 T1 的程序不会仅凭满分获得“通过检查”。
    code = Q.starter.replace("> 60", "% 100 >= 60")
    result, evidence = grade(Q, "T1", code)
    assert (result["provisional_score"], result["status"]) == (100, "review_required")
    assert evidence["conflict"] == {"input": [100], "actual": 0, "expected": 1, "passed": False}
    assert grade(Q, "T2", code)[0]["provisional_score"] == 83
    assert trial(Q, Q.starter, [])["results"][0]["passed"]
