"""硅基流动适配器的离线回归。只拦截本进程 HTTPS 调用，绝不使用真实凭据。"""

import json
from contextlib import ExitStack
from types import SimpleNamespace

import pytest
from backend import siliconflow as sf
from backend.classroom.delivery import public_task
from backend.model import ModelError
from backend.planning import S, obj, plan
from backend.provider import TeacherModel
from backend.review import ReviewService
from backend.student.catalog import ITEMS

from .conftest import School
from .test_flow import CHEN, WANG, open_book, sid_for

KEY = "unit-test-only-value"
YES = {"X-EduGrade-Cloud": "confirmed"}
TASK = public_task(ITEMS["I1"], "T1", 1)
PLAN = {"summary": "题意", "choices": [], "manual": [], "args_json": ["[[59,60]]", "[[100]]"]}
PROBES = [[[59, 60]], [[100]]]


@pytest.fixture
def endpoint(monkeypatch):
    state = SimpleNamespace(calls=[], status=200, final="stop", value={"answer": "42"})

    class HTTPS:
        def __init__(self, host, timeout, context):
            assert host == "api.siliconflow.cn" and context.check_hostname

        def request(self, method, path, body, headers):
            assert (method, path) == ("POST", "/v1/chat/completions")
            assert headers["Authorization"] == "Bearer " + KEY
            payload = json.loads(body)
            assert payload["model"] == "Qwen/Qwen3-8B"
            assert payload["response_format"] == {"type": "json_object"}
            assert payload["enable_thinking"] is False and payload["stream"] is False
            assert "seed" not in payload and "chat_template_kwargs" not in payload
            assert "JSON Schema" in payload["messages"][0]["content"]
            state.calls.append(payload)

        def getresponse(self):
            if state.status == 0:
                raise TimeoutError
            value = state.value() if callable(state.value) else state.value
            content = value if isinstance(value, str) else json.dumps(value)
            return SimpleNamespace(
                status=state.status,
                read=lambda n: json.dumps(
                    {
                        "choices": [
                            {
                                "finish_reason": state.final,
                                "message": {"content": content},
                            }
                        ],
                        "usage": {"prompt_tokens": 123, "completion_tokens": 21},
                    }
                ).encode()[:n],
            )

        def close(self):
            pass

    monkeypatch.setattr(sf.http.client, "HTTPSConnection", HTTPS)
    return state


@pytest.mark.parametrize("status", [400, 401, 403, 429, 503, 302, 0])
def test_no_leak_and_no_retry(status, endpoint):
    model = TeacherModel(sf.SiliconFlow(KEY))
    endpoint.status = status
    with pytest.raises(ModelError) as exc:
        model.ask([{"role": "system", "content": "hello"}], obj(answer=S))
    assert str(status) in str(exc.value) if status else "超时" in str(exc.value)
    assert len(endpoint.calls) == 1
    assert model.metrics()["attempts"] == 1 and not model.metrics()["valid_responses"]
    assert KEY not in str([exc.value, model.metrics(), model.teacher_status(), sf.SiliconFlow(KEY)])


def test_cap_truncation_structure_and_probe(endpoint, monkeypatch, capsys):
    model = TeacherModel(sf.SiliconFlow(KEY, request_limit=2))
    messages = [{"role": "system", "content": "hello"}]
    endpoint.final = "length"
    with pytest.raises(ModelError, match="截断"):
        model.ask(messages, obj(answer=S))
    endpoint.final = "stop"
    endpoint.value = {"wrong": "bad"}
    with pytest.raises(ModelError, match="JSON"):
        model.ask(messages, obj(answer=S))
    with pytest.raises(ModelError, match="上限"):
        model.ask(messages, obj(answer=S))
    assert model.metrics()["attempts"] == 2 and len(endpoint.calls) == 2
    monkeypatch.setattr("builtins.input", lambda _: "NO")
    sf.probe(sf.SiliconFlow(KEY))
    assert len(endpoint.calls) == 2
    endpoint.value = {"answer": "42"}
    monkeypatch.setattr("builtins.input", lambda _: "YES")
    sf.probe(sf.SiliconFlow(KEY))
    assert len(endpoint.calls) == 3 and "PASS" in capsys.readouterr().out


@pytest.mark.parametrize(
    "value",
    [
        PLAN | {"args_json": [[[59, 60]], [[100]]]},
        PLAN | {"args_json": [[59, 60], [100]]},
        PLAN | {"args_json": "[[59,60],[100]]"},
        PLAN | {"args_json": [{"args": [[59, 60]], "expected": 1}, {"args": [[100]]}]},
        PLAN | {"manual": None, "choices": "", "备注": "约定外的字段"},
        PLAN | {"summary": {"题意": "统计人数", "边界": "60 和 100"}},
        "<think>\n\n</think>\n\n```json\n" + json.dumps(PLAN) + "\n```",
    ],
)
def test_loose_plan_is_tidied(value, endpoint):
    """JSON 模式不约束类型，这些写法都可能出现。含义没变就整理后使用，并写明动过哪里。"""
    model = TeacherModel(sf.SiliconFlow(KEY))
    endpoint.value = value
    assert plan(model, TASK, "model")["probes"] == PROBES
    state = model.teacher_status()
    assert state["ok"] and state["valid_responses"] == 1 and "已整理" in state["why"]
    assert model.metrics()["recent"][0]["notice"] == state["why"]
    endpoint.value = PLAN
    assert plan(model, TASK, "model")["probes"] == PROBES
    assert model.teacher_status()["why"] == model.metrics()["recent"][0]["notice"] == ""


def test_bad_item_blocked_and_unusable_reply_named(endpoint):
    model = TeacherModel(sf.SiliconFlow(KEY))
    endpoint.value = PLAN | {"choices": [{"tool": "output", "quote": TASK["prompt"][:12]}]}
    result = plan(model, TASK, "model")
    assert result["probes"] == PROBES and not result["selected"]
    assert any("已拦截" in line for line in result["manual"])
    assert not model.teacher_status()["ok"] and not model.metrics()["valid_responses"]
    lead, body = (message["content"] for message in endpoint.calls[0]["messages"])
    assert "output" not in json.loads(body)["tools"] and '"[[70,80]]"' in lead
    for value, reason in (
        (PLAN | {"summary": 5, "私有": "模型原文"}, "summary 应为字符串，实际是数字"),
        ({"题意": "模型原文"}, "summary 应为字符串，实际缺失"),
        ("模型原文", "无法按 JSON 解析"),
    ):
        endpoint.value = value
        with pytest.raises(ModelError, match=reason) as exc:
            plan(model, TASK, "model")
        assert "模型原文" not in str([exc.value, model.metrics(), model.teacher_status()])
    assert len(endpoint.calls) == 4


def test_repair_goes_on_after_malformed_reply(endpoint):
    review = ReviewService(TeacherModel(sf.SiliconFlow(KEY)))
    original = ITEMS["I1"].starter.replace("> 60", "% 100 >= 60")
    batch = {"task": TASK, "students": {"S": original}, "tools": ["output"], "probes": [[[100]]]}
    token = review.scan(batch | {"confirmed": True})["token"]
    fixed = original.replace("% 100 >= 60", ">= 60")
    replies = iter([{"code": 1, "reason": "x"}, {"code": fixed.split("\n"), "reason": "边界"}])
    endpoint.value = lambda: next(replies)
    result = review.repair(token, "S", "model")
    assert result["ok"] and result["code"] == fixed
    assert [(x["valid"], x["n"]) for x in result["trace"]] == [(0, 1), (1, 1)]
    # 服务故障仍然立即停止，不占用剩余轮次。
    endpoint.status, endpoint.value = 503, {}
    with pytest.raises(ModelError, match="503"):
        review.repair(token, "S", "model")
    assert len(endpoint.calls) == 3


def test_portal_shows_tidied_plan(tmp_path, endpoint):
    with ExitStack() as stack:
        school = School(tmp_path, stack, model=sf.SiliconFlow(KEY))
        t, w = school.user(CHEN), school.user(WANG)
        w.put(w.item())
        b = open_book(t)
        endpoint.value = PLAN | {"args_json": [[[60]]]}
        req = {"mode": "model", "book": b["id"], "rev": b["rev"]}
        assert t.post("book/plan", req, headers=YES)["probes"] == [[[60]]]
        assert t.get("teacher/status")["model"]["ok"]
        assert school.admin.get("admin/model/status")["state"] == "available"
        assert "args_json" in school.admin.get("admin/model/metrics")["recent"][0]["notice"]


def test_cloud_portal(tmp_path, endpoint):
    with ExitStack() as stack:
        school = School(tmp_path, stack, model=sf.SiliconFlow(KEY))
        t = school.user(CHEN)
        w = school.user(WANG)
        item = w.item()
        sub = w.put(item, item["starter_code"] + "  # 个人注释")
        b = open_book(t)
        assert t.get("tasks")["model"]["provider"] == "cloud"
        assert not t.get("tasks")["model"]["ok"]
        assert school.admin.get("admin/model/status")["mode"] == "cloud"
        assert not endpoint.calls
        req = {"mode": "model", "book": b["id"], "rev": b["rev"]}
        w.post("book/plan", req, 403, headers=YES)
        t.post("book/plan", req, 403)
        sid = sid_for(b, sub)
        t.post("book/suggest", dict(req, sid=sid), 403)
        t.post("book/repair", dict(req, sid=sid, token="x"), 403)
        t.post("new/plan", {"task": b["task"], "mode": "model"}, 403)
        t.post("new/repair", {"id": "S02", "mode": "model", "token": "x"}, 403)
        assert not endpoint.calls
        endpoint.value = {
            "summary": "检查边界",
            "choices": [],
            "manual": [],
            "args_json": ["[[60]]", "[[101]]", "[[60]]"],
        }
        plan = t.post("book/plan", req, headers=YES)
        assert plan["probes"] == [[[60]]] and plan["manual"]
        scanned = t.post(
            "book/scan", {"book": b["id"], "rev": b["rev"], "tools": ["output"], "confirmed": True}
        )
        assert len(endpoint.calls) == 1
        req.update(sid=sid, rev=scanned["book"]["rev"])
        endpoint.value = {"code": item["starter_code"].replace("> 60", ">= 60"), "reason": "边界"}
        result = t.post("book/repair", dict(req, token=scanned["report"]["token"]), headers=YES)
        assert result["ok"] and len(endpoint.calls) == 2
        endpoint.value = {"feedback": "请测试等于及格线的情况。"}
        draft = t.post("book/suggest", req, headers=YES)
        assert draft["mode"] == "model" and draft["metric"]["tokens"] == 21
        sent = json.loads(endpoint.calls[-1]["messages"][1]["content"])
        assert sent["probe_status"] == "not_run" and sent["review_required"] is False
        assert t.post("book/suggest", dict(req, mode="rule"))["mode"] == "rule"
        metrics = school.admin.get("admin/model/metrics")
        assert metrics["attempts"] == metrics["valid_responses"] == 3
        assert [x["stage"] for x in metrics["recent"]] == ["suggest", "repair", "plan"]
        assert not open_book(t)["marks"] and not w.get("v1/me/archive")["items"]
        for s in (
            WANG,
            "个人注释",
            sid,
            sub["submission_id"],
            scanned["report"]["token"],
            "reference",
            "reserve",
            KEY,
        ):
            assert s not in str([endpoint.calls, metrics, draft])
        endpoint.status = 401
        assert "401" in t.post("book/suggest", req, 502, headers=YES)["message"]
        assert school.admin.get("admin/model/status")["state"] == "degraded"
        assert len(endpoint.calls) == 4


def test_lab(tmp_path, monkeypatch, capsys):
    from backend.cloud_lab import run_lab

    model = sf.SiliconFlow(KEY, request_limit=5)
    monkeypatch.setattr("builtins.input", lambda _: "YES")

    def respond(self, payload):
        lead = payload["messages"][0]["content"]
        assert "reference" not in str(payload)
        if "args_json" in lead:
            data = {"summary": "边界", "choices": [], "manual": [], "args_json": ["[[60]]"]}
        elif "feedback" in lead:
            data = {"feedback": "请检查取余影响。"}
        else:
            body = json.loads(payload["messages"][1]["content"])
            data = {
                "code": body["original"].replace("% 100 >= 60", ">= 60"),
                "reason": "修订条件。",
            }
        return {"choices": [{"message": {"content": json.dumps(data)}}]}

    monkeypatch.setattr(sf.SiliconFlow, "_request", respond)
    run_lab(model, tmp_path)
    raw = next((tmp_path / "reports").glob("*.json")).read_text()
    res = json.loads(raw)
    assert res["verified"] and res["completed"] and res["attempts"] == 3 and not res["proposed_100"]
    assert "请检查取余" not in raw and KEY not in raw and KEY not in capsys.readouterr().out
