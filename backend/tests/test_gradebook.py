"""Team83 的教师联调路径。仅使用临时 SQLite、实名无关的题包和真实本机 HTTP。"""

import csv
import io
import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest
from backend.app import create_app
from backend.selfcheck import read

BOOK = "/api/book/"


def post(api, action, status=200, **kwargs):
    path = action if action.startswith("/") else BOOK + action
    r = api.post(path, json=kwargs)
    assert r.status_code == status, (path, r.status_code, r.text[:120])
    assert r.headers["cache-control"] == "no-store"
    if status != 200:
        assert set(r.json()) == {"error"}
    return r.json()


def change(api, b, action, status=200, **kw):
    return post(api, action, status, book=b["id"], rev=b["rev"], **kw)


def scan(api, b, **kw):
    args = {
        "task": b["task"],
        "students": b["students"],
        "tools": ["output", "boolean"],
        "confirmed": True,
    }
    return change(api, b, "scan", **(args | kw))


@pytest.fixture
def desk(open_client, tmp_path):
    with open_client(create_app(data_dir=tmp_path)) as api:
        yield api


def test_team83_s02_teacher_flow(desk, tmp_path):
    a = desk
    assert a.get("/healthz").json() == {"ok": True, "app": "EduGrade-Team83"}
    model = a.get("/api/teacher/status").json()["model"]
    assert model["provider"] == "cpu" and not model["configured"] and not model["attempts"]
    books = post(a, "list")["books"]
    assert [(b["id"], b["n"]) for b in books] == [
        ("demo", 6),
        ("peak", 4),
        ("pairs", 3),
        ("prime12", 12),
        ("prime196", 196),
    ]
    b = post(a, "get", book="demo")
    assert b["rev"] == 1 and b["marks"] == b["auto"] == b["published"] == {}
    change(a, b, "grade", 400, trusted=False)
    b = change(a, b, "grade", trusted=True)["book"]
    assert [x["score"] for x in b["auto"].values()] == [100, 100, 100, 100, 50, None]
    assert not b["report"] and b["auto"]["S06"]["passed"] is None
    change(a, b, "suggest", 400, sid="S06", mode="rule")
    result = scan(a, b)
    b, report = result["book"], result["report"]
    assert report["counts"] == {"old": 1, "flag": 3, "clear": 1, "skip": 1}
    assert b["auto"]["S02"]["score"] == 100 and b["auto"]["S02"]["hits"] == []
    assert report["rows"][1]["hits"][0]["args"] == [14]
    token = report.pop("token")
    assert b["report"] == report
    assert b == post(a, "get", book="demo")
    assert "14" in change(a, b, "suggest", sid="S02", mode="rule")["text"]
    assert post(a, "get", book="demo") == b
    repair = post(
        a, "/api/new/repair", id="S02", mode="manual", token=token, code=b["task"]["reference"]
    )
    assert repair["ok"] and ">= 14" in post(a, "get", book="demo")["students"]["S02"]
    for exclude, flags in [([[0]], 1), ([], 3)]:
        r = scan(a, b, exclude=exclude)
        b = r["book"]
        assert b["report"]["counts"]["flag"] == flags
        assert b["reviewConfig"]["exclude"] == exclude
    info = change(a, b, "list")["books"][0]  # 队长的页面自动带 book、rev。
    assert info["graded"] == 5 and info["flag"] == 3
    with closing(sqlite3.connect(tmp_path / "teacher.sqlite3")) as db:
        raw = db.execute("SELECT body FROM books WHERE id='demo'").fetchone()[0]
        assert "token" not in json.loads(raw)["report"] and token not in raw


def test_draft_publish_restart_update_withdraw(tmp_path, open_client):
    draft = {"sid": "S02", "score": 95, "comment": " 请检查第十四天。 "}
    with open_client(create_app(data_dir=tmp_path)) as a:
        b = post(a, "get", book="demo")
        change(a, b, "publish", 400, **draft)
        change(a, b, "publish", 400, **(draft | {"comment": " "}), confirm=True)
        assert post(a, "get", book="demo") == b
        b = change(a, b, "save", **draft, confirm=False)["book"]
        assert not b["published"]
        b = change(a, b, "publish", **draft, confirm=True)["book"]
        key = b["published"]["S02"]["key"]
        b = change(a, b, "save", sid="S02", score=97, comment="新草稿")["book"]
        b = change(a, b, "grade", trusted=True)["book"]
        r = scan(a, b)
        b, token = r["book"], r["report"]["token"]
        assert b["auto"]["S02"]["score"] == 100
        assert b["marks"]["S02"]["score"] == 97
        assert b["published"]["S02"]["score"] == 95
    with open_client(create_app(data_dir=tmp_path)) as a:
        assert post(a, "get", book="demo") == b
        post(
            a,
            "/api/new/repair",
            400,
            id="S02",
            mode="manual",
            token=token,
            code=b["task"]["reference"],
        )
        receipt = post(a, "result", book="demo", key=key)
        assert receipt == {
            "student": "S02",
            "course": b["course"],
            "title": b["task"]["title"],
            "score": 95,
            "feedback": "请检查第十四天。",
            "version": 1,
            "at": b["published"]["S02"]["at"],
        }
        post(a, "result", 400, book="peak", key=key)
        post(a, "result", 400, book="demo", key="invalid")
        b = change(a, b, "release", ids=["S02"], confirm=True)["book"]
        post(a, "result", 400, book="demo", key=key)
        p = b["published"]["S02"]
        assert p["key"] != key and p["version"] == 2 and p["score"] == 97
        assert "S02,100.0,97" in change(a, b, "csv")["csv"]
        b = change(a, b, "withdraw", confirm=True, sid="S02")["book"]
        assert not b["published"] and b["marks"]["S02"]["score"] == 97
        post(a, "result", 400, book="demo", key=p["key"])
        b = change(a, b, "publish", confirm=True, **draft)["book"]
        assert b["published"]["S02"]["version"] == 3
        assert b["published"]["S02"]["key"] not in change(a, b, "csv")["csv"]


def test_atomic_release_and_csv(desk):
    a = desk
    b = post(a, "get", book="demo")
    for sid, comment in [("S01", "=1+2"), ("S02", "暂无,\n请核对"), ("S03", "")]:
        b = change(a, b, "save", sid=sid, score=0, comment=comment)["book"]
    for ids in [[], ["S01", "S03"], ["S01", "S04"], ["S01", "missing"]]:
        change(a, b, "release", 400, ids=ids, confirm=True)
        assert post(a, "get", book="demo") == b
    b = change(a, b, "release", ids=["S01", "S02", "S01"], confirm=True)["book"]
    assert len(b["published"]) == 2 and b["published"]["S01"]["version"] == 1
    rows = list(csv.reader(io.StringIO(change(a, b, "csv")["csv"])))
    assert len(rows) == 7
    assert rows[1][3] == rows[1][5] == "'=1+2"
    assert rows[2][3] == "暂无,\n请核对" and rows[4][1:4] == ["", "", ""]
    assert post(a, "list")["books"][0]["released"] == 2
    assert post(a, "list")["books"][0]["reviewed"] == 3


def test_two_tabs_cannot_overwrite(desk):
    a = desk
    b = post(a, "get", book="demo")

    def write(n):
        return a.post(
            BOOK + "save",
            json={"book": "demo", "rev": 1, "sid": "S02", "score": n, "comment": str(n)},
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, [76, 88]))
    assert sorted(r.status_code for r in results) == [200, 400]
    assert "刷新" in next(r.json()["error"] for r in results if r.status_code == 400)
    current = post(a, "get", book="demo")
    assert current["rev"] == 2 and len(current["history"]) == 1
    change(a, b, "publish", 400, sid="S02", score=0, comment="过期", confirm=True)
    assert post(a, "get", book="demo") == current


def test_concurrent_recheck_loses_to_saved_draft(open_client, tmp_path, monkeypatch):
    app = create_app(data_dir=tmp_path)
    entered, resume = threading.Event(), threading.Event()
    original = app.state.review._scan

    def delay(batch):
        report = original(batch)
        entered.set()
        assert resume.wait(10)
        return report

    monkeypatch.setattr(app.state.review, "_scan", delay)
    with open_client(app) as api, ThreadPoolExecutor(max_workers=1) as pool:
        starting = post(api, "get", book="demo")
        pending = pool.submit(scan, api, starting, status=400)
        try:
            assert entered.wait(12)
            saved = change(api, starting, "save", sid="S02", score=90, comment="教师的新批改")[
                "book"
            ]
        finally:
            resume.set()
        assert "刷新" in pending.result()["error"]
        assert post(api, "get", book="demo") == saved and saved["report"] is None
        assert not app.state.review._reports
        assert scan(api, saved)["book"]["marks"] == saved["marks"]


def test_incomplete_recheck_preserves_known_original_only(desk, monkeypatch):
    from backend import review

    b = post(desk, "get", book="demo")
    b = change(desk, b, "grade", trusted=True)["book"]
    audit = review.audit

    def simulate_skip(*args):
        result = audit(*args)
        result["rows"][1] = {
            "id": "S02",
            "hits": [],
            "note": "模拟复查时超出预算",
            "status": "skip",
        }
        result["counts"]["flag"] -= 1
        result["counts"]["skip"] += 1
        return result

    monkeypatch.setattr(review, "audit", simulate_skip)
    b = scan(desk, b)["book"]
    assert b["auto"]["S02"]["score"] == 100 and b["auto"]["S06"]["score"] is None
    assert b["report"]["rows"][1]["status"] == "skip"
    change(desk, b, "suggest", 400, sid="S02", mode="rule")


def test_import_isolation_and_locked_assignment(desk):
    a = desk
    original = post(a, "get", book="demo")
    task = dict(original["task"], title="第二班")
    students = {"S02": original["students"]["S02"]}
    new = post(a, "create", course="Python", task=task, students=students)
    b = post(a, "get", book=new["id"])
    assert b["id"] != "demo" and b["rev"] == 1
    for edit in (
        {"title": "别的题"},
        {"reference": ""},
        {"compare": "lower"},
        {"tests": [{"args": [3], "expected": 0}, task["tests"][1]]},
    ):
        scan(a, b, task=task | edit, status=400)
    scan(a, b, students={"S02": "pass"}, status=400)
    assert post(a, "get", book=b["id"]) == b
    r = scan(a, b, task=task | {"confirmed": [{"args": [14], "expected": False}]})
    assert r["report"]["counts"]["flag"] == 1 and r["book"]["task"]["confirmed"]
    assert post(a, "get", book="demo") == original
    raw = read("scan-first")
    post(a, "/api/new/scan", **raw)
    assert post(a, "get", book="demo") == original


def test_no_reference_and_disagreement_round_trip(desk):
    b = post(desk, "get", book="pairs")
    b = scan(desk, b, tools=["output"])["book"]
    assert b["report"]["questions"] and b["report"]["counts"]["flag"] == 0
    assert post(desk, "get", book="pairs") == b


def test_reference_conflict_never_commits(desk):
    b = post(desk, "get", book="demo")
    task = dict(b["task"], reference="def is_overdue(days): return True")
    key = post(desk, "create", course="例", task=task, students=b["students"])["id"]
    b = post(desk, "get", book=key)
    change(desk, b, "grade", 400, trusted=True)
    scan(desk, b, status=400)
    assert b == post(desk, "get", book=key)


def test_legacy_books_schema_and_version_counters(open_client, tmp_path):
    # 按队长 SQLite 表的列和旧 body 重复 id/rev 的形式，模拟原库已写入的快照。
    from backend.books.store import new_book

    sample = read("teacher-demo")
    students = sample.pop("students")
    b = new_book("演示班", sample, students)
    b["id"], b["rev"] = "demo", 6
    b["marks"]["S02"] = {"score": 91, "comment": "已复核", "at": "2026-12-25 12:00:00"}
    b["published"]["S02"] = dict(b["marks"]["S02"], version=3, key="old-local-demo")
    with closing(sqlite3.connect(tmp_path / "teacher.sqlite3")) as db, db:
        db.execute("CREATE TABLE books(id TEXT PRIMARY KEY, rev INTEGER, body TEXT)")
        db.execute("INSERT INTO books VALUES('demo',6,?)", (json.dumps(b),))
    with open_client(create_app(data_dir=tmp_path)) as api:
        assert post(api, "get", book="demo") == b
        assert len(post(api, "list")["books"]) == 5
        assert post(api, "result", book="demo", key="old-local-demo")["score"] == 91
        updated = change(api, b, "withdraw", sid="S02", confirm=True)["book"]
        updated = change(api, updated, "release", ids=["S02"], confirm=True)["book"]
        assert updated["published"]["S02"]["version"] == 4 and updated["rev"] == 8
        post(api, "result", 400, book="demo", key="old-local-demo")


def test_broken_storage_returns_safe_error_without_reset(open_client, tmp_path):
    target = tmp_path / "teacher.sqlite3"
    original = b"private-not-a-valid-db"
    target.write_bytes(original)
    with open_client(create_app(data_dir=tmp_path)) as api:
        error = post(api, "list", 500)["error"]
        assert "成绩册" in error and "private" not in error
        assert target.read_bytes() == original
        assert api.post("/api/new/plan", json=read("plan-cpu")).status_code == 200


def test_team83_strict_body_and_confirmations(desk):
    b = post(desk, "get", book="demo")
    for sid in ("__proto__", "toString", " abc ", "S\n01", "constructor", ""):
        post(desk, "create", 400, course="A", task=b["task"], students={sid: "pass"})
    for invalid in ("", "  ", "x" * 10001):
        post(desk, "create", 400, course="A", task=b["task"], students={"a": invalid})
    draft = {"sid": "S01", "score": 95, "comment": "测试"}
    for patch in [
        {"confirm": 1},
        {"score": True},
        {"score": "95"},
        {"score": -1},
        {"score": 101},
        {"rev": True},
        {"sid": "absent"},
        {"comment": "a" * 1201},
        {"extra": 0},
    ]:
        post(desk, "publish", 400, **(draft | {"book": "demo", "rev": 1, "confirm": True} | patch))
    change(desk, b, "grade", 400, trusted=1)
    change(desk, b, "save", 400, confirm=True, **draft)
    change(desk, b, "release", 400, confirm=1, ids=["S01"])
    for path in [
        "grade",
        "save",
        "create",
        "publish",
        "result",
        "release",
        "withdraw",
        "scan",
        "list",
    ]:
        for body in [b'{"book":"demo","book":"x"}', b"{}" + b" " * 999998]:
            response = desk.post(
                BOOK + path, content=body, headers={"Content-Type": "application/json"}
            )
            assert response.status_code == 400
    assert (
        desk.post(
            BOOK + "get", json={"book": "demo"}, headers={"sec-fetch-site": "cross-site"}
        ).status_code
        == 403
    )
    for route in [
        "/private/teacher.sqlite3",
        "/backend/gradebook.py",
        "/teacher/../private/teacher.sqlite3",
    ]:
        assert desk.get(route).status_code == 404
    assert post(desk, "get", book="demo") == b
