"""原版对照、独立执行与换题测试。只使用本仓库可阅读的合成程序。"""

import pytest
from backend.engine import checks, execution, spec, typed


def task(code="def f(x): return x", tests=None, **extra):
    return spec.prepare(
        dict(
            function="f",
            prompt="传入一个数，原样返回。",
            reference=code,
            tests=tests or [{"args": [2], "expected": 2}],
            **extra,
        )
    )


def test_baseline_and_witnesses(batch):
    s = spec.prepare(batch["task"])
    cases, reserved = checks.cases(s, [])
    assert (len(cases), len(reserved)) == (24, 8)
    assert not {spec.dump(q["args"]) for q in reserved} & {spec.dump(q["args"]) for q in cases}
    report = checks.audit(s, batch["students"], batch["tools"], cases)
    assert report["counts"] == {"clear": 1, "flag": 3, "old": 1, "skip": 1}
    rows = {r["id"]: r for r in report["rows"]}
    assert rows["S02"]["hits"][0] == {
        "tool": "output",
        "args": [14],
        "want": "false",
        "got": "true",
        "source": "补测",
    }
    assert rows["S03"]["hits"][0]["args"] == rows["S04"]["hits"][0]["args"] == [0]
    assert rows["S05"]["hits"][0]["source"] == "原测"
    assert "导入" in rows["S06"]["note"]


def test_unrelated_task_can_observe_mutation_and_sort():
    s = task("def f(x): return sorted(x)", [{"args": [[3, 1]], "expected": [1, 3]}])
    cases, _ = checks.cases(s, [])
    tools = ["output", "fresh", "unchanged", "sort", "loop"]
    r, _ = checks.assess(s, "def f(x):\n    x.sort()\n    return x", tools, cases)
    assert {h["tool"] for h in r["hits"]} == set(tools) - {"output"}
    assert r["old"] == 0
    assert next(h for h in r["hits"] if h["tool"] == "loop")["args"] is None


def test_an_empty_list_is_valid_when_the_prompt_allows_it():
    s = spec.prepare(
        {
            "function": "longest",
            "prompt": "空列表返回 0。",
            "tests": [{"args": [[1, 2]], "expected": 2}],
        }
    )
    assert spec.compatible(s, [[]])


def test_state_and_accepted_outputs():
    s = task(
        "def f(x): x.append(1); return 'ok'",
        [{"args": [[3]], "after": [3, 1], "expected": "OK", "accepted": ["OK", "ok"]}],
    )
    cases, reserve = checks.cases(s, [])
    assert len(cases) == 1 and not reserve
    result, _ = checks.assess(s, "def f(x): return 'ok'", ["output"], cases)
    assert result["hits"][0]["tool"] == "state"
    assert result["old"] == 1


def test_tuple_map_and_float():
    value = [{(1, 2): ("a", 2.8)}, {"$map": False}]
    assert typed.unbox(typed.box(value)) == value
    assert not typed.equal(True, 1)
    assert not typed.equal([1], (1,))
    assert typed.equal("Okay", "OKAY", "lower")
    assert typed.equal([0.123], [0.12], "round2")
    assert typed.equal(0.123, 0.12, "float01")
    assert not typed.equal(0, 0.0, "float01")


def test_optional_parameters_and_large_test_suite():
    f = "def f(x, extra=0): return x + extra"
    s = task(
        f, [{"args": [i], "expected": i} for i in range(270)] + [{"args": [9, 2], "expected": 11}]
    )
    seq = [dict(x, source="原测") for x in s["tests"]]
    r, _ = checks.assess(s, "def f(x,extra=0): return x", ["output"], seq)
    assert r["old"] == 1 and r["hits"][0]["args"] == [9, 2]


def test_unstable_reference_probe_discarded():
    s = task("def f(x): return 4 // x")
    seq, reserve = checks.cases(s, [[0]])
    assert s["dropped"] > 0
    assert all(c["args"] != [0] for c in seq + reserve)


@pytest.mark.parametrize(
    "code",
    [
        "def f(:",
        "import math\ndef f(x): return x",
        "def other(x): return x",
        "def f(x,y): return x+y",
    ],
)
def test_skip_unsupported_source_only(code):
    s = task()
    r = checks.audit(
        s, {"A": code, "B": s["reference"]}, ["output"], [dict(s["tests"][0], source="原测")]
    )
    assert [i["status"] for i in r["rows"]] == ["skip", "clear"]


def test_timeout_does_not_break_following_run(monkeypatch):
    s = task()
    with monkeypatch.context() as mp:
        mp.setattr(execution, "TIMEOUT", 0.6)
        with pytest.raises(ValueError, match="超时"):
            execution.execute(s, "def f(x):\n    while True: pass", [[2]])
    assert execution.execute(s, s["reference"], [[2]])[1][0]["value"]["answer"] == 2
