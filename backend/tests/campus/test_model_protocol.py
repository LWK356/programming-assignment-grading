"""模拟 SGLang 的 HTTP 协议，用真实子进程执行候选。不会访问真实模型或外网。"""

import contextlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest
from backend.model import LocalModel

from .conftest import School
from .test_flow import CHEN, LI, WANG, open_book, review, sid_for


def content(obj):
    return {"choices": [{"message": {"content": json.dumps(obj, ensure_ascii=False)}}]}


@pytest.fixture
def local_stub():
    """内存记录只在单个测试内用于核对请求白名单，结束即销毁。"""
    stub = SimpleNamespace(calls=[], model="edugrade-base", http_status=200, wait=None)
    stub.respond = lambda request: content(
        dict(summary="检查临界分数", choices=[], manual=[], args_json=["[[60]]"])
    )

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
            stub.config = config
            yield stub
        finally:
            if stub.wait is not None:
                stub.wait.set()
            server.shutdown()
            t.join(5)


def test_campus_candidate_to_owned_receipt(local_stub, tmp_path):
    """按真实 HTTP 走模型协议，但所有内容均由本机替身提供。"""
    stub = local_stub
    with contextlib.ExitStack() as stack:
        school = School(tmp_path / "campus", stack, model=stub.config)
        w, li, t = (school.user(n) for n in (WANG, LI, CHEN))
        item = w.item()
        sub = w.put(item, item["starter_code"] + "  # 个人注释")
        other = li.put(li.item(), item["starter_code"].replace("> 60", "> 61"))
        assert t.get("tasks")["model"]["ok"]
        assert stub.calls == [("/v1/models", None)]
        before = open_book(t)
        plan = t.post("book/plan", {"book": before["id"], "rev": before["rev"], "mode": "model"})
        assert plan["probes"] == [[[60]]] and plan["mode"] == "model"
        scan = t.post(
            "book/scan",
            {"book": before["id"], "rev": before["rev"], "tools": ["output"], "confirmed": True},
        )
        b = scan["book"]
        proposal = {"book": b["id"], "rev": b["rev"], "sid": sid_for(b, sub), "mode": "model"}
        stub.respond = lambda _: content(
            {"code": item["starter_code"].replace("> 60", ">= 60"), "reason": "覆盖边界"}
        )
        trial = t.post("book/repair", dict(proposal, token=scan["report"]["token"]))
        assert trial["ok"] and trial["code"] != sub["source"]
        assert all(url == "/v1/chat/completions" for url, _ in stub.calls[1:])
        assert len(stub.calls) > 1
        stub.respond = lambda _: content({"feedback": "请先预测边界值对应的输出。"})
        draft = t.post("book/suggest", proposal)
        assert draft["text"] == "请先预测边界值对应的输出。"
        feedback = json.loads(stub.calls[-1][1]["messages"][1]["content"])
        assert feedback["probe_status"] == "not_run" and feedback["review_required"] is False
        payload = json.dumps(stub.calls, ensure_ascii=False)
        for value in (
            WANG,
            LI,
            "个人注释",
            "小王",
            "小李",
            "s > 61",
            sub["submission_id"],
            sid_for(b, other),
            proposal["sid"],
            scan["report"]["token"],
            "private_evidence",
        ):
            assert value not in payload
        unchanged = open_book(t)
        assert unchanged["students"] == before["students"]
        assert unchanged["auto"] == before["auto"] and unchanged["marks"] == {}
        assert not w.get("v1/me/archive")["items"]
        chosen = dict(review(b, 84, draft["text"] + "再举一个例子。"), sid=proposal["sid"])
        t.post("book/publish", chosen)
        receipt = w.get("v1/me/archive")["items"]
        assert len(receipt) == 1 and receipt[0]["score"] == 84
        assert receipt[0]["comment"] == chosen["comment"] and not li.get("v1/me/archive")["items"]
        assert school.admin.get("admin/model/metrics")["valid_responses"] == len(stub.calls) - 1


def test_campus_feedback_before_scan(local_stub, tmp_path):
    """两份同为 5/5 的原稿，评语能辨别补测状态，不能拿到教师私有反例。"""
    local_stub.respond = lambda _: content({"feedback": "请再想想边界。"})
    with contextlib.ExitStack() as stack:
        school = School(tmp_path / "campus", stack, model=local_stub.config)
        w, li, teacher = (school.user(n) for n in (WANG, LI, CHEN))
        item = w.item()
        flag = w.put(item, item["starter_code"].replace("> 60", "% 100 >= 60"))
        clear = li.put(li.item(), item["starter_code"].replace("> 60", ">= 60"))
        b = open_book(teacher)
        assert b["reviews"][sid_for(b, flag)]["probe"]["input"] == [100]
        for sub, state in [(flag, "conflict"), (clear, "clear")]:
            teacher.post(
                "book/suggest",
                {"book": b["id"], "rev": b["rev"], "sid": sid_for(b, sub), "mode": "model"},
            )
            user = json.loads(local_stub.calls[-1][1]["messages"][1]["content"])
            assert user == {
                "prompt": b["task"]["prompt"],
                "rubric": b["task"]["rubric"],
                "function": "count_pass",
                "code": sub["source"],
                "passed": 5,
                "total": 5,
                "visible_evidence": [],
                "review_required": state == "conflict",
                "probe_status": state,
            }
        assert not open_book(teacher)["marks"]
