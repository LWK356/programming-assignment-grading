"""通过真实回环 TCP 测试。contract 目录为统一文档第 5、6 节样例，去除动态令牌。"""

import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from backend.app import create_app
from backend.selfcheck import read

PLAN = "/api/new/plan"
SCAN = "/api/new/scan"
REPAIR = "/api/new/repair"
ORIGIN = "请从本机同一端口打开网页"
EXPIRED = "报告已过期，请重新复查"
DENIED = "仅能试改有明确证据的提交"


def success(resp):
    assert resp.status_code == 200, resp.text[:160]
    assert resp.headers["cache-control"] == "no-store"
    return resp.json()


def rejected(resp, status=400, reason=None):
    assert resp.status_code == status
    assert set(resp.json()) == {"error"}
    if reason:
        assert resp.json()["error"] == reason


def manual(token, code, sid="S02"):
    return {"token": token, "id": sid, "mode": "manual", "code": code}


def test_teacher_routes_and_proxy(api, batch, expected):
    doc = success(api.get("/openapi.json"))
    teacher = {p for p in doc["paths"] if not p.startswith("/api/v1/")}
    books = {
        "/api/book/" + name
        for name in (
            "list",
            "get",
            "create",
            "grade",
            "scan",
            "suggest",
            "save",
            "publish",
            "release",
            "withdraw",
            "result",
            "csv",
        )
    }
    assert teacher == {"/api/tasks", PLAN, SCAN, REPAIR, "/api/teacher/status"} | books
    assert all("422" not in doc["paths"][path]["post"]["responses"] for path in books)
    assert "422" not in doc["paths"][SCAN]["post"]["responses"]
    headers = {"host": "127.0.0.1:5173", "origin": "http://127.0.0.1:5173"}
    result = success(api.get("/api/tasks", headers=headers))
    assert len(result["tasks"]) == 5
    assert result["protocol"] == "review-v5"
    assert not result["model"]["ok"] and result["model"]["why"]
    p = read("plan-cpu")
    assert p == {"task": batch["task"], "mode": "cpu"}
    assert success(api.post(PLAN, json=p, headers=headers)) == expected("plan-cpu")
    for route in ["/api/decision", "/api/class/send", "/api/recheck/publish", "/api/new/preview"]:
        rejected(api.post(route, json={}), 404, "没有这个地址")
    rejected(api.get(SCAN), 404, "没有这个地址")
    rejected(api.post(SCAN + "/", json=batch), 404, "没有这个地址")


def test_full_contract_and_history(api, batch, expected):
    assert read("teacher-demo") == {**batch["task"], "students": batch["students"]}
    excluded = read("scan-exclude-0")
    assert excluded == {**batch, "exclude": [[0]]}
    tokens = set()
    first = None
    for body, label in [(batch, "scan-first"), (excluded, "scan-excluded")] * 2:
        doc = success(api.post(SCAN, json=body))
        token = doc.pop("token")
        assert token and token not in tokens
        tokens.add(token)
        first = first or token
        assert doc == expected(label)
    for code, label in [
        (batch["task"]["reference"], "repair-manual"),
        (batch["students"]["S02"], "repair-failure"),
    ]:
        assert success(api.post(REPAIR, json=manual(token, code))) == expected(label)
    # 试改后原始状态不变。旧报告的 S03 仍然可复验，搁置后的 S03 不再有此证据。
    for sid in ["S01", "S03", "S06", "absent"]:
        rejected(api.post(REPAIR, json=manual(token, code, sid)), 400, DENIED)
    ref = batch["task"]["reference"]
    assert success(api.post(REPAIR, json=manual(first, ref, "S03")))["ok"]
    assert success(api.post(REPAIR, json=manual(token, ref, "S05")))["ok"]


def test_unknown_outputs_are_not_votes(api, batch, expected):
    task = batch["task"]
    ref = task.pop("reference")
    doc = success(api.post(SCAN, json=batch))
    for key, value in expected("no-reference-fields").items():
        assert doc[key] == value
    rejected(
        api.post(REPAIR, json=manual(doc["token"], ref, "S05")),
        400,
        "没有独立留出输入。先提供参考解或补充教师保留测试并重新运行",
    )
    task["confirmed"] = [{"args": [14], "expected": False}]
    doc = success(api.post(SCAN, json=batch))
    assert doc["counts"]["flag"] == 1 and doc["known"] == 3
    assert doc["rows"][1]["hits"][0]["source"] == "教师补测"
    rejected(api.post(SCAN, json={**batch, "exclude": [[14]]}), 400, "只能搁置本轮自动补测")
    task["reserve"] = [{"args": [31], "expected": True}]
    doc = success(api.post(SCAN, json=batch))
    assert doc["holdout"] == 1
    bad = manual(doc["token"], "def is_overdue(days): return 14 < days < 31")
    out = success(api.post(REPAIR, json=bad))
    assert not out["ok"] and "留出" in out["message"]
    assert out["trace"][-1]["issue"] == []
    assert set(out) == {"ok", "trace", "message"} and "31" not in str(out)
    assert success(api.post(REPAIR, json=manual(doc["token"], ref)))["ok"]


def test_fresh_task_and_seventh_submission(api, batch):
    batch["students"]["new"] = batch["students"]["S02"]
    r = success(api.post(SCAN, json=batch))
    assert len(r["rows"]) == 7 and r["counts"]["flag"] == 4
    second = {
        "task": {
            "prompt": "请将数加一",
            "function": "add_one",
            "tests": [{"args": [4], "expected": 5}],
            "reference": "def add_one(n): return n+1",
        },
        "students": {"B": "def add_one(n): return 5", "C": "def add_one(n): return n+1"},
        "confirmed": True,
        "tools": ["output"],
    }
    r2 = success(api.post(SCAN, json=second))
    assert r2["token"] != r["token"]
    assert [(x["id"], x["status"]) for x in r2["rows"]] == [("B", "flag"), ("C", "clear")]
    rejected(api.post(REPAIR, json=manual(r2["token"], "pass")), 400, DENIED)


def test_expiry_eviction_and_restart(open_client):
    app = create_app()
    now = [12.0]
    app.state.review._clock = lambda: now[0]
    code = "def single(n): return n"
    body = {
        "task": {
            "prompt": "原样返回",
            "tests": [{"args": [0], "expected": 0}],
            "reserve": [{"args": [1], "expected": 1}],
            "function": "single",
        },
        "students": {"S02": "def single(n): return -1"},
        "confirmed": True,
        "tools": ["output"],
    }
    with open_client(app) as api:
        tokens = [success(api.post(SCAN, json=body))["token"] for _ in range(6)]
        rejected(api.post(REPAIR, json=manual(tokens[0], code)), 400, EXPIRED)
        now[0] += 1799
        assert success(api.post(REPAIR, json=manual(tokens[1], code)))["ok"]
        now[0] += 1
        rejected(api.post(REPAIR, json=manual(tokens[1], code)), 400, EXPIRED)
        current = success(api.post(SCAN, json=body))["token"]
    with open_client(create_app()) as restarted:
        rejected(restarted.post(REPAIR, json=manual(current, code)), 400, EXPIRED)


def test_busy_rejects_other_post_but_status_works(open_client, batch, monkeypatch):
    app = create_app()
    entered, resume = threading.Event(), threading.Event()
    actual = app.state.review._scan

    def wait_for_second_request(data):
        entered.set()
        assert resume.wait(10)
        return actual(data)

    monkeypatch.setattr(app.state.review, "_scan", wait_for_second_request)
    with open_client(app) as api, ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(api.post, SCAN, json=batch)
        try:
            assert entered.wait(10)
            for path, body in [
                (PLAN, read("plan-cpu")),
                (SCAN, batch),
                (REPAIR, manual("abc", "pass")),
            ]:
                rejected(api.post(path, json=body), 400, "已有操作在执行，请稍候")
            assert success(api.get("/api/tasks"))["model"]["ok"] is False
        finally:
            resume.set()
        assert success(first.result())["counts"]["flag"] == 3
        assert success(api.post(PLAN, json=read("plan-cpu")))["mode"] == "cpu"


def test_error_contract_and_recovery(api, batch):
    for name, reason in [
        ("scan-unconfirmed", "请确认可信来源、工具和输入域"),
        ("scan-invalid-exclude", "只能搁置本轮自动补测"),
    ]:
        rejected(api.post(SCAN, json=read(name)), 400, reason)
    invalid = {**batch["task"], "reference": "def is_overdue(days): return True"}
    rejected(
        api.post(SCAN, json={**batch, "task": invalid}),
        400,
        "参考解与教师预期冲突，已停止。请核对第 1 条用例",
    )
    rejected(api.post(REPAIR, json=manual("missing", "pass")), 400, EXPIRED)
    rejected(api.post(PLAN, json={"task": batch["task"], "mode": "model"}), 502)
    doc = success(api.post(SCAN, json=batch))
    rejected(api.post(REPAIR, json={"mode": "model", "token": doc["token"], "id": "S02"}), 502)
    assert success(api.post(PLAN, json=read("plan-cpu")))["metric"] is None


def test_request_guards(api, batch):
    for update in [
        {"confirmed": 1},
        {"confirmed": "true"},
        {"confirmed": False},
        {"students": {}},
        {"students": {" ": "pass"}},
        {"students": {"x": "A" * 10001}},
        {"students": {str(i): "pass" for i in range(201)}},
        {"students": {"a": 55}},
        {"tools": ["boolean"]},
        {"tools": ["output", "fresh"]},
        {"tools": ["output", "unknown"]},
        {"probes": [[-1]]},
        {"probes": [[1]] * 9},
        {"exclude": [[0]] * 97},
        {"model_url": "http://localhost"},
        {"task": {**batch["task"], "function": "not a name"}},
        {"task": {**batch["task"], "domain": [{"type": "int", "min": 0, "max": 10}]}},
    ]:
        rejected(api.post(SCAN, json={**batch, **update}))
    for headers in [
        {"origin": "http://127.0.0.1:5173"},
        {"origin": "null"},
        {"host": "other.local"},
        {"host": "127.0.0.1:6006", "origin": "http://localhost:6006"},
    ]:
        rejected(api.post(PLAN, json=read("plan-cpu"), headers=headers), 403, ORIGIN)
    rejected(api.post(SCAN, content="{}"))
    headers = {"Content-Type": "application/json; charset=UTF-8"}
    for content in [
        b"[]",
        b"{",
        b"\xff",
        b'{"code":"\\udfff"}',
        b'{"x":NaN}',
        b'{"x":1e999}',
        b'{"students":{"S01":"first","S01":"second"}}',
        b"[" * 50 + b"]" * 50,
    ]:
        rejected(api.post(SCAN, content=content, headers=headers))
    # 限制严格按 UTF-8 字节数，检查分块请求（无 Content-Length）和普通请求。
    raw = json.dumps(read("plan-cpu"), ensure_ascii=False).encode("utf-8")
    small = raw.ljust(999_999)
    assert success(api.post(PLAN, content=small, headers=headers))["mode"] == "cpu"
    rejected(api.post(PLAN, content=small + b" ", headers=headers))
    rejected(api.post(PLAN, content=iter([small, b" "]), headers=headers))
    assert (
        success(api.post(PLAN, content=iter([raw[:24], raw[24:]]), headers=headers))["mode"]
        == "cpu"
    )


def test_no_secrets_in_logs_or_unexpected_errors(open_client, caplog, monkeypatch, batch):
    app = create_app()

    def fail(*args):
        raise RuntimeError("PRIVATE_FAULT")

    caplog.set_level(logging.INFO, logger="edugrade")
    with open_client(app) as client:
        result = success(client.post(SCAN, json=batch))
        monkeypatch.setattr(app.state.review, "plan", fail)
        rejected(client.post(PLAN, json=read("plan-cpu")), 500, "服务处理异常，请稍后重试")
        assert "status=500" in caplog.text
        for secret in ["PRIVATE_FAULT", result["token"], "is_overdue", "S02"]:
            assert secret not in caplog.text


def test_null_returns_and_static_evidence(api):
    req = {
        "task": {
            "function": "f",
            "prompt": "修改原列表，返回 None",
            "tests": [{"args": [[1]], "expected": None, "after": [1, 2]}],
        },
        "confirmed": True,
        "tools": ["output", "loop"],
        "students": {"A": "def f(a): a.append(2)"},
    }
    r = success(api.post(SCAN, json=req))
    assert r["rows"][0]["old"] == 0
    assert r["rows"][0]["hits"][0]["args"] is None
