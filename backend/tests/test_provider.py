"""只使用内存 HTTP 替身。所有云端分支禁止实际联网。"""

import json

import pytest
from backend.__main__ import parse_args
from backend.app import create_app
from backend.cloud import CloudModel
from backend.model import LocalModel

CLOUD_HEADER = {"X-EduGrade-Cloud": "confirmed"}


def test_developer_mode_explicit_cli(tmp_path, monkeypatch):
    monkeypatch.setattr("getpass.getpass", lambda prompt: "FAKE_DEVELOPMENT_KEY")
    assert parse_args(["--provider", "sglang"])[1] == LocalModel("edugrade-base")
    assert parse_args(["--provider", "cpu"])[1] == LocalModel()
    _, m, path = parse_args(["--provider", "cloud", "--limit", "4", "--data-dir", str(tmp_path)])
    assert isinstance(m, CloudModel) and m.request_limit == 4 and path == tmp_path
    assert "FAKE_DEVELOPMENT_KEY" not in repr(m)
    for args in (
        ["--provider", "cpu", "--model", "alias"],
        ["--provider", "cloud", "--limit", "0"],
    ):
        with pytest.raises(SystemExit):
            parse_args(args)


def test_cloud_requires_confirmation_every_request_and_counts_attempts(
    open_client, tmp_path, monkeypatch, batch, expected, caplog
):
    calls = []

    def no_network(self, payload):
        content = payload["messages"][1]["content"]
        assert all(k not in content for k in ["reserve", "reference", "students", "S02", "token"])
        assert payload["model"] == "Qwen/Qwen3-8B" and not payload["stream"]
        assert payload["response_format"] == {"type": "json_object"}
        data = json.loads(content)
        calls.append(data)
        if "original" in data:
            code = batch["task"]["reference"] if data["previous"] else batch["students"]["S02"]
            answer = {"code": code, "reason": "合成回复"}
        elif "code" in data:
            answer = {"feedback": "合成评语"}
        else:
            return json.dumps(expected("upstream-plan-result")).encode()
        return json.dumps({"choices": [{"message": {"content": json.dumps(answer)}}]}).encode()

    monkeypatch.setattr(CloudModel, "_send", no_network)
    cloud = CloudModel("FAKE_DEVELOPMENT_KEY", request_limit=4)
    with open_client(create_app(cloud, data_dir=tmp_path)) as a:
        assert not a.get("/api/tasks").json()["model"]["ok"]
        status = "/api/teacher/status"
        before = a.get(status).json()["model"]
        assert before["provider"] == "cloud" and before["request_limit"] == 4 and not calls
        scan = a.post("/api/book/scan", json=dict(batch, book="demo", rev=1)).json()
        repair = {"mode": "model", "token": scan["report"]["token"], "id": "S02"}
        plan = {"task": batch["task"], "mode": "model"}
        draft = {"book": "demo", "rev": 2, "sid": "S02", "mode": "model"}
        for path, body in [
            ("/api/new/plan", plan),
            ("/api/new/repair", repair),
            ("/api/book/suggest", draft),
        ]:
            for headers in [{}, {"X-EduGrade-Cloud": "yes"}]:
                denied = a.post(path, json=body, headers=headers)
                assert denied.status_code == 400 and "确认" in denied.json()["error"]
        assert not calls and a.get(status).json()["model"]["attempts"] == 0
        assert a.post("/api/new/plan", json=plan, headers=CLOUD_HEADER).status_code == 200
        resp = a.post("/api/new/repair", json=repair, headers=CLOUD_HEADER).json()
        assert resp["ok"] and [r["n"] for r in resp["trace"]] == [1, 1]
        assert calls[2]["previous"]["execution_feedback"]
        assert (
            a.post("/api/book/suggest", json=draft, headers=CLOUD_HEADER).json()["text"]
            == "合成评语"
        )
        assert a.get(status).json()["model"]["valid_responses"] == 4
        fail = a.post("/api/book/suggest", json=draft, headers=CLOUD_HEADER)
        assert fail.status_code == 502 and "上限" in fail.json()["error"]
        assert a.post("/api/book/suggest", json=dict(draft, mode="rule")).status_code == 200
        assert a.post("/api/book/get", json={"book": "demo"}).json() == scan["book"]
        assert "FAKE_DEVELOPMENT_KEY" not in caplog.text + str(a.get(status).json())
        assert len(calls) == 4


def test_original_ui_whitelist_and_stripped_placeholders(tmp_path, open_client):
    from backend.preview import PAGES

    ui = tmp_path / "mock-ui"
    ui.mkdir()
    for file in PAGES.values():
        (ui / file).write_text("__LABEL__ __CLOUD__ __OFF__ __LIMIT__ __NOTICE__", encoding="utf-8")
    (ui / "private.txt").write_text("not a public asset", encoding="utf-8")
    with open_client(create_app(data_dir=tmp_path, preview_dir=ui)) as a:
        for path in PAGES:
            page = a.get(path)
            assert (
                page.status_code == 200 and "false disabled" in page.text and "__" not in page.text
            )
            assert page.headers["referrer-policy"] == "no-referrer"
        assert a.get("/teacher/private.txt").status_code == 404
        assert a.get("/teacher/samples/demo.json").json()["function"] == "is_overdue"
        assert a.get("/teacher/samples/prime196.json").status_code == 404
        assert a.get("/teacher").headers["content-security-policy"].startswith("default-src 'none'")
        assert not (tmp_path / "teacher.sqlite3").exists()
