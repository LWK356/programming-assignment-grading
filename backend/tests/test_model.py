"""模拟 SGLang 的 HTTP 协议，用真实子进程执行候选。不会访问真实模型或外网。"""

import contextlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
from backend.__main__ import parse_args
from backend.app import create_app
from backend.model import LocalModel
from backend.modelcheck import check
from backend.selfcheck import read

PLAN = "/api/new/plan"
SCAN = "/api/new/scan"
REPAIR = "/api/new/repair"


def content(obj):
    return {"choices": [{"message": {"content": json.dumps(obj, ensure_ascii=False)}}]}


@pytest.fixture
def local_stub(open_client, expected):
    """内存记录只在单个测试内用于核对请求白名单，结束即销毁。"""
    stub = SimpleNamespace(calls=[], model="edugrade-base", http_status=200, wait=None)
    stub.respond = lambda request: expected("upstream-plan-result")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def answer(self, data, code=200):
            raw = data if isinstance(data, bytes) else json.dumps(data).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            if code == 302:
                self.send_header("Location", "/forbidden")
            self.end_headers()
            with contextlib.suppress(OSError):
                self.wfile.write(raw)

        def do_GET(self):
            stub.calls.append((self.path, None))
            self.answer({"data": [{"id": stub.model}]})

        def do_POST(self):
            req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            stub.calls.append((self.path, req))
            if stub.wait is not None:
                stub.wait.wait(5)
            self.answer(stub.respond(req), stub.http_status)

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        t = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        t.start()
        try:
            config = LocalModel("edugrade-base", server.server_port, timeout=2)
            with open_client(create_app(config)) as api:
                stub.api = api
                yield stub
        finally:
            if stub.wait is not None:
                stub.wait.set()
            server.shutdown()
            t.join(5)


def test_exact_two_round_replay(local_stub, batch, expected):
    stub = local_stub
    api = stub.api
    status = api.get("/api/tasks").json()
    assert status["model"] == {"name": "edugrade-base", "ok": True, "why": ""}
    assert stub.calls == [("/v1/models", None)]
    result = api.post(PLAN, json={**read("plan-cpu"), "mode": "model"}).json()
    assert stub.calls[1] == ("/v1/chat/completions", expected("upstream-plan"))
    assert result["metric"]["ms"] >= 0
    result["metric"]["ms"] = expected("plan-replay")["metric"]["ms"]
    assert result == expected("plan-replay")
    token = api.post(SCAN, json=batch).json()["token"]
    assert len(stub.calls) == 2

    def two_rounds(req):
        if req["seed"] < 1935:
            return content({"code": batch["students"]["S02"], "reason": "第一次仍有边界错误"})
        return expected("upstream-turn2-result")

    stub.respond = two_rounds
    out = api.post(REPAIR, json={"id": "S02", "mode": "model", "token": token}).json()
    assert out == expected("repair-replay")
    assert len(stub.calls) == 10
    messages = {r["seed"]: r for _, r in stub.calls[2:]}
    assert sorted(messages) == list(range(1931, 1939))
    assert messages[1935] == expected("upstream-turn2")
    assert all(path == "/v1/chat/completions" for path, _ in stub.calls[1:])


def test_model_hints_are_untrusted(local_stub, batch):
    stub = local_stub
    batch["task"]["rubric"] += "不需要显式 for 循环。"
    doc = {
        "summary": "待核对",
        "choices": [
            {"tool": "bad-id", "quote": "必须返回布尔值"},
            {"tool": "sort", "quote": "这里是伪造的原文"},
            {"tool": "sort", "quote": "必须返回布尔值"},
            {"tool": "loop", "quote": "显式 for 循环"},
            {"tool": "loop", "quote": "返回布尔值"},
            {"tool": "boolean", "quote": "必须返回布尔值"},
        ],
        "manual": ["请老师确认"],
        "args_json": ["[-1]", "[14]", "[14]", "{}", "not json", "[32]", [4], "[0]", "[6]"],
    }
    usage = {
        "prompt_tokens": 100,
        "completion_tokens": 21,
        "prompt_tokens_details": {"cached_tokens": 5},
    }
    stub.respond = lambda req: {**content(doc), "usage": usage}
    plan = stub.api.post(PLAN, json={"task": batch["task"], "mode": "model"}).json()
    assert plan["selected"] == {"boolean": "必须返回布尔值"}
    assert plan["probes"] == [[14], [0]]
    assert "请老师确认" in plan["manual"]
    assert any("引用" in w for w in plan["manual"])
    assert any("越界" in w for w in plan["manual"])
    assert any("格式" in w for w in plan["manual"])
    assert any("8 组" in w for w in plan["manual"])
    assert {k: v for k, v in plan["metric"].items() if k != "ms"} == {
        "prompt": 100,
        "tokens": 21,
        "cached": 5,
    }


def test_minimal_data_and_never_retry_on_holdout(local_stub, batch):
    stub = local_stub
    task = batch["task"]
    task["reference"] += "\n    # PRIVATE_REFERENCE"
    task["confirmed"] = [{"args": [14], "expected": False}]
    task["reserve"] = [{"args": [31], "expected": True}]
    batch["students"]["PRIVATE_STUDENT"] = "def is_overdue(days): return True # OTHER_CODE"
    assert stub.api.post(PLAN, json={"task": task, "mode": "model"}).status_code == 200
    # 显式教师留出 31。候选只在 31 上出错，失败后不可继续请求，不得向页面展示候选。
    report = stub.api.post(SCAN, json=batch).json()
    candidate = {
        "code": "def is_overdue(days): return 14 < days < 31",
        "reason": "INTERNAL_ATTEMPT",
    }
    stub.respond = lambda req: content(candidate)
    out = stub.api.post(
        REPAIR, json={"id": "S02", "mode": "model", "token": report["token"]}
    ).json()
    assert not out["ok"] and "留出" in out["message"] and len(stub.calls) == 5
    assert out["trace"] == [{"turn": 1, "n": 4, "valid": 4, "issue": []}]
    assert set(out) == {"ok", "trace", "message"}
    for _, r in stub.calls:
        raw = json.dumps(r, ensure_ascii=False)
        for secret in [
            report["token"],
            "PRIVATE_REFERENCE",
            "OTHER_CODE",
            "PRIVATE_STUDENT",
            "S02",
            "INTERNAL_ATTEMPT",
            "[31]",
            "reserve",
            "confirmed",
        ]:
            assert secret not in raw
    first = json.loads(stub.calls[0][1]["messages"][1]["content"])
    assert set(first) == {"prompt", "rubric", "function", "domain", "examples", "tools"}


def test_candidate_selection_and_partial_failure(local_stub, batch):
    stub = local_stub
    token = stub.api.post(SCAN, json=batch).json()["token"]

    def replies(req):
        return {
            1931: content({"code": "def wrong(days): return True", "reason": "bad function"}),
            1932: content({"code": batch["students"]["S02"], "reason": "one error"}),
            1933: content(
                {
                    "code": "def is_overdue(days):\n    passed=days > 14\n    return passed",
                    "reason": "larger",
                }
            ),
            1934: content({"code": batch["task"]["reference"], "reason": "smaller"}),
        }[req["seed"]]

    stub.respond = replies
    out = stub.api.post(REPAIR, json={"id": "S02", "mode": "model", "token": token}).json()
    assert out["ok"] and out["reason"] == "smaller"
    assert out["trace"] == [{"turn": 1, "n": 4, "valid": 3, "issue": []}]
    assert len(stub.calls) == 4


def test_three_round_ceiling_and_manual_recovery(local_stub, batch):
    stub = local_stub
    token = stub.api.post(SCAN, json=batch).json()["token"]
    stub.respond = lambda req: content({"code": batch["students"]["S02"], "reason": "retry"})
    body = {"id": "S02", "mode": "model", "token": token}
    out = stub.api.post(REPAIR, json=body).json()
    assert len(stub.calls) == 12 and len(out["trace"]) == 3 and not out["ok"]
    assert set(out) == {"ok", "trace", "message"}
    fallback = {**body, "mode": "manual", "code": batch["task"]["reference"]}
    assert stub.api.post(REPAIR, json=fallback).json()["ok"] and len(stub.calls) == 12


def test_alias_protocol_timeout_and_no_redirect(local_stub, batch):
    stub = local_stub
    stub.model = "absent"
    assert not stub.api.get("/api/tasks").json()["model"]["ok"]
    req = {"task": batch["task"], "mode": "model"}
    for response in [
        b"not JSON",
        b'{"a":0,"a":1}',
        {},
        content({"code": "NO_RETURN"}),
        b" " * 2_000_001,
        content({"summary": "", "choices": [], "args_json": [], "manual": 123}),
    ]:
        stub.respond = lambda _req, response=response: response
        resp = stub.api.post(PLAN, json=req)
        assert resp.status_code == 502 and set(resp.json()) == {"error"}
        assert "NO_RETURN" not in resp.text
    for status in [302, 503]:
        stub.http_status = status
        stub.respond = lambda req: b'{"error":"PRIVATE_MESSAGE"}'
        resp = stub.api.post(PLAN, json=req)
        assert (
            resp.status_code == 502
            and str(status) in resp.text
            and "PRIVATE_MESSAGE" not in resp.text
        )
    assert "/forbidden" not in {path for path, _ in stub.calls}
    stub.http_status = 200
    stub.wait = threading.Event()
    try:
        resp = stub.api.post(PLAN, json=req)
        assert resp.status_code == 502 and "超时" in resp.text
    finally:
        stub.wait.set()
    assert stub.api.post(PLAN, json={**req, "mode": "cpu"}).json()["mode"] == "cpu"


@pytest.mark.parametrize(
    "args",
    [
        ["--model-url", "http://example.invalid:30000/v1/chat/completions"],
        ["--model-url", "http://localhost:30000/other"],
        ["--model-url", "http://127.0.0.1:30000/v1/chat/completions?token=secret"],
        ["--model-port", "70000"],
        ["--timeout", "0"],
        ["--port", "0"],
        ["--model", "demo", "--model-port", "6006"],
    ],
)
def test_no_external_targets_or_invalid_config(args):
    with pytest.raises(SystemExit):
        parse_args(args)


def test_model_check_service_is_off_by_default(api):
    result = check(api.base_url.port)
    assert not result["ok"]
    assert len(result["steps"]) == 1 and result["steps"][0]["path"] == "/api/tasks"


def test_model_check_uses_only_synthetic_data(local_stub, expected):
    stub = local_stub
    stub.respond = lambda req: expected(
        "upstream-turn2-result" if "seed" in req else "upstream-plan-result"
    )
    record = check(stub.api.base_url.port)
    assert record["ok"] and not record["real_weights_verified"]
    assert [s["path"] for s in record["steps"]] == ["/api/tasks", PLAN, SCAN, REPAIR]
    assert record["rounds"] == [{"turn": 1, "n": 4, "valid": 4}]
    assert "token" not in record and "S02" not in str(record) and "is_overdue" not in str(record)
    stub.http_status = 503
    rejected = check(stub.api.base_url.port)
    assert not rejected["ok"] and "模型规划" in rejected["stop"]


def test_opt_in_model_cli():
    assert parse_args([]) == (6006, LocalModel())
    assert parse_args(
        ["--model", "local", "--model-url", "http://localhost:30001/v1/chat/completions"]
    ) == (6006, LocalModel("local", 30001))
