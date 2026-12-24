"""从 v8.2 的两道换题样例出发，避免只适用于图书题。"""

import pytest
from backend.engine import checks, execution, spec
from backend.model import LocalModel
from backend.planning import plan
from backend.review import ReviewService
from backend.selfcheck import read


def example(name):
    svc = ReviewService(LocalModel())
    task = read(name)
    students = task.pop("students")
    p = svc.plan(task, "cpu")
    body = {
        "task": task,
        "students": students,
        "tools": ["output", *p["selected"]],
        "confirmed": True,
    }
    return svc, body, p


def test_peak_allows_empty_list_and_checks_mutation():
    svc, body, p = example("peak")
    assert set(p["selected"]) == {"loop", "unchanged"}
    assert ["nonempty", 0] not in p["relations"]
    assert spec.compatible(spec.prepare(body["task"]), [[], 3])
    report = svc.scan(body)
    assert report["counts"] == {"clear": 1, "flag": 3, "old": 0, "skip": 0}
    assert report["rows"][-1]["hits"][0]["tool"] == "unchanged"
    assert svc.repair(report["token"], "A01", "manual", body["task"]["reference"])["ok"]


def test_pairs_teacher_resolves_disagreement():
    svc, body, _ = example("pairs")
    report = svc.scan(body)
    assert report["counts"]["flag"] == 0
    assert report["questions"][0]["args"] == ["aaaba"]
    body["task"]["confirmed"] = [{"args": ["aaaba"], "expected": 2}]
    checked = svc.scan(body)
    assert checked["counts"]["flag"] == 2
    assert all(q["args"] != ["aaaba"] for q in checked["questions"])


def test_holdout_state_can_be_checked_independently():
    svc = ReviewService(LocalModel())
    body = {
        "task": {
            "function": "alter",
            "prompt": "在末尾添加元素 3，返回 None",
            "tests": [{"args": [[2]], "expected": None}],
            "reserve": [{"args": [[1]], "expected": None, "after": [1, 3]}],
        },
        "students": {"A": "def alter(a): return 0"},
        "tools": ["output"],
        "confirmed": True,
    }
    report = svc.scan(body)
    fail = svc.repair(report["token"], "A", "manual", "def alter(a): return None")
    assert not fail["ok"] and "留出" in fail["message"]
    passed = svc.repair(report["token"], "A", "manual", "def alter(a): a.append(3)")
    assert passed["ok"]


def test_rule_checks_and_nonbinding_text(batch):
    t = batch["task"]
    t["rubric"] = "不需要显式 for 循环。复杂度由教师检查。"
    p = plan(LocalModel(), t, "cpu")
    assert "loop" not in p["selected"] and "复杂度由教师检查" in p["manual"]
    t["rubric"] = "Must use a for loop."
    assert "loop" in plan(LocalModel(), t, "cpu")["selected"]


def test_multiple_solutions_in_additional_cases_pause_automatic_testing(batch):
    task = batch["task"]
    task["confirmed"] = [{"args": [14], "expected": False, "accepted": [False, True]}]
    s = spec.prepare(task)
    assert s["multiple"]
    visible, hidden = checks.cases(s, [[1]])
    assert len(visible) == 3 and not hidden


def test_mixed_sample_shape_cannot_break_inferred_relations():
    s = spec.prepare(
        {
            "function": "f",
            "prompt": "奇数长度列表或者数值",
            "tests": [{"args": [[1]], "expected": 1}],
            "domain": [{"type": "sample", "forms": ["list", "int"]}],
        }
    )
    assert spec.compatible(s, [[2]])
    assert not spec.compatible(s, [1])


def test_lexical_and_runtime_guards():
    s = spec.prepare(
        {"function": "f", "prompt": "格式化", "tests": [{"args": [3], "expected": "3"}]}
    )
    data = execution.execute(s, 'def f(x): return "{}".format(x)', [[3]])[1]
    assert data[0]["value"]["answer"] == "3"
    for code in [
        'def f(x): return "{0.real}".format(x)',
        "def f(x): return x.real",
        'def f(x): return open("file")',
        "@staticmethod\ndef f(x): return x",
        'def f(x): return eval("x")',
        "def f(x): return f.__name__",
    ]:
        with pytest.raises(ValueError):
            execution.execute(s, code, [[3]])


def test_bounds_and_optional_parameters():
    domain = [
        {
            "type": "int[]",
            "min": 0,
            "max": 8,
            "minLen": 1,
            "maxLen": 12,
            "unique": True,
            "sorted": True,
        },
        {"type": "int", "min": 1, "max": 20, "le_len": 0},
    ]
    spec.validate_domain(domain, 2)
    assert spec.valid(domain, [[3, 4], 2])
    for invalid in [[[4, 3], 1], [[3, 4], 3], [[3, 3], 1], [[True], 1]]:
        assert not spec.valid(domain, invalid)
    s = spec.prepare(
        {
            "function": "cut",
            "prompt": "选择标签。",
            "tests": [{"args": [2], "expected": "off"}, {"args": [4, "on"], "expected": "on"}],
        }
    )
    assert not spec.compatible(s, [2, "n"]) and spec.compatible(s, [2, "on"])


def test_relations_and_duplicates():
    raw = {
        "function": "first",
        "prompt": "Two sorted positive integers in ascending order",
        "tests": [{"args": [1, 2], "expected": 1}, {"args": [2, 3], "expected": 2}],
    }
    s = spec.prepare(raw)
    assert spec.compatible(s, [1, 1])
    assert not spec.compatible(s, [2, 1]) and not spec.compatible(s, [0, 1])
    raw["tests"].append({"args": [2, 3], "expected": 9})
    with pytest.raises(ValueError, match="冲突"):
        spec.prepare(raw)
