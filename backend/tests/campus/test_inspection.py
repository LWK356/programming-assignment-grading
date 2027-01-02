"""教师工作台联调验收。HTTP 只走本机临时端口，所有身份由测试库生成。"""

import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from threading import Event

from backend.model import LocalModel, ModelError

from .conftest import School
from .test_flow import CHEN, LEE, LI, WANG, open_book, review, sid_for


def ref(book):
    return {"book": book["id"], "rev": book["rev"]}


def test_two_hundreds_and_two_assignments(school):
    teacher, w, li = (school.user(n) for n in (CHEN, WANG, LI))
    original = w.item()
    w.put(original)
    issued = teacher.post(
        "teacher/classes/K1/assignments",
        {"template": "A3", "title": "第二次边界练习", "confirm": True},
        201,
    )
    i = w.item()
    assert i["item_id"] != original["item_id"]
    flag = w.put(i, i["starter_code"].replace("> 60", "% 100 >= 60"))
    clean = li.put(li.item(), i["starter_code"].replace("> 60", ">= 60"))
    assert flag["provisional_score"] == clean["provisional_score"] == 100
    current, old = teacher.post("book/list")["books"]
    assert current["assignment_id"] == issued["assignment_id"]
    assert current["assignment_title"] == issued["title"] != old["assignment_title"]
    assert current["title"] == old["title"]
    assert current["suite_id"] == "T1" and current["review_required_count"] == 1
    b = open_book(teacher)
    sid, other = sid_for(b, flag), sid_for(b, clean)
    assert b["auto"][sid]["hits"] == [] and b["auto"][other]["hits"] == []
    assert b["reviews"][sid]["probe"] == {
        "input": [100],
        "expected": 1,
        "actual": 0,
        "passed": False,
    }
    assert b["reviews"][sid]["status"] == "review_required"
    assert b["reviews"][other]["status"] == "passed"
    assert b["reviews"][other]["probe"] is None
    draft = teacher.post("book/suggest", dict(ref(b), sid=sid, mode="rule"))
    assert "额外检查" in draft["text"] and "[100]" not in draft["text"]
    assert teacher.post("book/grade", dict(ref(b), trusted=True))["book"] == b
    assert not w.get("v1/me/archive")["items"]
    final = teacher.post("book/publish", dict(review(b, 99, "再核对边界。"), sid=sid))["book"]
    assert final["auto"][sid]["score"] == 100 and final["published"][sid]["score"] == 99
    assert not li.get("v1/me/archive")["items"]
    for payload in (
        flag,
        w.get("v1/submissions/" + flag["submission_id"]),
        w.get("v1/me/archive"),
        w.get("v1/me/inbox"),
    ):
        assert not ({"private_evidence", "probe", "reviews", "students"} & set(payload))
        assert '"input": [100]' not in json.dumps(payload) and other not in str(payload)


def test_campus_recheck_after_suite_change(school):
    """仅修改测试库的用例版本，验证两册并存。此处没有模拟教师上线审批。"""
    t, w = (school.user(n) for n in (CHEN, WANG))
    item = w.item()
    src = item["starter_code"].replace("> 60", "% 100 >= 60")
    first = w.put(item, src)
    old = open_book(t)
    saved = t.post("book/publish", review(old, score=82))["book"]
    with school.app.state.student.connection(write=True) as (db, _):
        db.execute("UPDATE suites SET suite_id='T2' WHERE item_id=?", (item["item_id"],))
    assert w.put(item, src, expected=409)["code"] == "SUITE_CHANGED"
    second = w.put(w.item(), src)
    assert first["provisional_score"] == 100 and second["provisional_score"] == 83
    latest = open_book(t)
    assert latest["id"] != saved["id"]
    for b, suite, n in [(saved, "T1", 5), (latest, "T2", 6)]:
        checked = t.post("book/grade", dict(ref(b), trusted=True))["book"]
        assert checked["practice"]["suite_id"] == suite
        assert next(iter(checked["auto"].values()))["total"] == n
        assert checked["published"] == b["published"] and checked["rev"] == b["rev"]
    result = w.get("v1/me/archive")["items"]
    assert len(result) == 1 and result[0]["score"] == 82 and "suite_id" not in result[0]
    sid = sid_for(latest, second)
    assert latest["reviews"][sid]["current_grade"] == {"score": 82, "attempt_no": 1}
    sent = t.post("book/publish", review(latest, 65))["book"]
    # 最新仍在发布的稿次优先，即使分数更低且处在另一本成绩册。
    original = t.post("book/get", ref(saved))
    assert original["reviews"][sid_for(saved, first)]["current_grade"] == {
        "score": 65,
        "attempt_no": 2,
    }
    assert [x["score"] for x in w.get("v1/me/archive")["items"]] == [65]
    withdrawn = t.post("book/withdraw", dict(ref(sent), sid=sid, confirm=True))["book"]
    assert withdrawn["reviews"][sid]["current_grade"] == {"score": 82, "attempt_no": 1}
    assert [x["score"] for x in w.get("v1/me/archive")["items"]] == [82]


def test_completion_and_departed_roster(school):
    t, w, li = (school.user(n) for n in (CHEN, WANG, LI))
    a = t.post(
        "teacher/classes/K1/assignments", {"template": "A4", "title": "两题", "confirm": True}, 201
    )

    def stats():
        return t.get("teacher/classes/K1/assignments")["items"][0]

    assert a["required_items"] == 2 and a["completed"] == a["submitted"] == 0
    first, second = w.item(), w.item(idx=1)
    w.put(first)
    fixed = w.put(first, first["starter_code"].replace("+= 1", "+= x"))
    variant = w.item(idx=2)
    assert variant["kind"] == "variant"
    w.put(variant, parent_round_id=fixed["round_id"])
    before = stats()
    assert (before["submitted"], before["completed"], before["submissions"]) == (1, 0, 2)
    rows = t.get("teacher/assignments/" + a["assignment_id"] + "/roster")["items"]
    assert sorted((r["submitted_items"], r["originals"]) for r in rows) == [(0, 0), (1, 2)]
    w.put(second)
    li.put(li.item())
    after = stats()
    assert (after["submitted"], after["completed"], after["submissions"]) == (2, 1, 4)
    school.admin.post(
        "admin/students/" + w.me["user_id"] + "/transfer-out",
        {"rev": w.me["rev"], "confirm": True, "reason": "school_transfer"},
    )
    final = stats()
    assert (final["visible_expected"], final["visible_submitted"], final["visible_completed"]) == (
        1,
        1,
        0,
    )
    assert (final["expected"], final["submitted"], final["completed"]) == (2, 2, 1)


def test_teacher_only_and_scratch_is_session_bound(school, batch):
    t, peer, w = (school.user(n) for n in (CHEN, LEE, WANG))
    for user, status in ((school.new(), 401), (school.admin, 403), (w, 403)):
        user.get("tasks", status)
        user.get("teacher/status", status)
        for path in (
            "new/plan",
            "new/scan",
            "new/repair",
            "book/plan",
            "book/grade",
            "book/scan",
            "book/repair",
            "book/suggest",
        ):
            user.post(path, {}, status)
    t.get("tasks", 403, headers={"X-CSRF-Token": "stale"})
    assert not t.get("tasks")["model"]["ok"]
    t.post("new/scan", dict(batch, confirmed=False), 422)
    conflicting = json.loads(json.dumps(batch))
    conflicting["task"]["tests"][0]["expected"] = True
    assert t.post("new/scan", conflicting, 422)["code"] == "REFERENCE_CONFLICT"
    plan = t.post("new/plan", {"task": batch["task"]})
    assert plan["mode"] == "cpu"
    out = t.post("new/scan", batch)
    assert out["counts"]["flag"] == 3
    trial = {
        "id": "S02",
        "token": out["token"],
        "mode": "manual",
        "code": "def is_overdue(days):\n    return days > 14",
    }
    for other in (peer, school.user(CHEN)):
        assert other.post("new/repair", trial, 409)["code"] == "REPORT_EXPIRED"
    assert t.post("new/repair", trial)["ok"]
    assert not t.post("book/list")["books"]
    assert (
        t.post("new/plan", {"task": batch["task"], "mode": "model"}, 502)["code"]
        == "MODEL_UNAVAILABLE"
    )


def test_review_bound_to_class_version_and_roster(school):
    t, peer, w, li = (school.user(n) for n in (CHEN, LEE, WANG, LI))
    i = w.item()
    sub = w.put(i)
    other = li.put(i)
    b = open_book(t)
    scan = dict(ref(b), tools=["output"], confirmed=True)
    t.post("book/scan", dict(scan, students={"S01": "替换"}), 422)
    t.post("book/scan", dict(scan, task=b["task"]), 422)
    t.post("book/scan", dict(scan, confirmed=1), 422)
    t.post("book/grade", dict(ref(b), trusted=False), 422)
    for path in ("grade", "plan", "scan", "suggest", "repair"):
        data = {
            "grade": dict(ref(b), trusted=True),
            "plan": ref(b),
            "scan": scan,
            "suggest": dict(ref(b), sid=sid_for(b, sub), mode="rule"),
            "repair": dict(ref(b), sid=sid_for(b, sub), mode="manual", code="x", token="n/a"),
        }
        peer.post("book/" + path, data[path], 404)
    out = t.post("book/scan", scan)
    revised = out["book"]
    assert revised["rev"] == b["rev"] + 1
    assert revised["students"] == b["students"] and revised["auto"] == b["auto"]
    assert not revised["published"] and not revised["marks"]
    token = out["report"]["token"]
    assert token not in str(open_book(t)) and token not in str(school.admin.get("admin/audit-logs"))
    assert revised["practice"]["frozen"]
    assert open_book(t)["report"] == revised["report"]
    attempt = dict(
        ref(revised),
        token=token,
        sid=sid_for(b, sub),
        mode="manual",
        code=i["starter_code"].replace("> 60", ">= 60"),
    )
    assert t.post("book/repair", attempt)["ok"]
    t.post(
        "new/repair",
        {"id": attempt["sid"], "mode": "manual", "token": token, "code": attempt["code"]},
        409,
    )
    t.post("book/scan", scan, 409)
    school.admin.post(
        "admin/classes/K1/members", {"kind": "teacher", "user_id": peer.me["user_id"]}, 201
    )
    peer.post("book/repair", attempt, 409)
    school.admin.post(
        "admin/students/" + li.me["user_id"] + "/transfer-out",
        {"rev": li.me["rev"], "confirm": True, "reason": "school_transfer"},
    )
    after = open_book(t)
    assert after["report"] is None and after["reviewConfig"] is None
    assert sid_for(b, other) not in str(after)
    assert t.post("book/list")["books"][0]["flag"] is None
    t.post("book/repair", attempt, 409)
    second = t.post("book/scan", dict(scan, rev=after["rev"]))
    assert len(second["report"]["rows"]) == 1
    t.post("book/repair", attempt, 409)
    school.admin.patch("admin/memberships/" + school.mid(CHEN), {"confirm": True})
    t.post("book/plan", ref(second["book"]), 404)
    t.post(
        "book/repair",
        dict(attempt, rev=second["book"]["rev"], token=second["report"]["token"]),
        404,
    )
    assert not w.get("v1/me/archive")["items"]


def test_conflict_while_engine_is_busy(school, monkeypatch):
    teacher, w = (school.user(n) for n in (CHEN, WANG))
    i = w.item()
    w.put(i)
    b = open_book(teacher)
    engine = school.app.state.review
    real = engine._scan
    ready, done = Event(), Event()

    def delayed(batch):
        result = real(batch)
        ready.set()
        assert done.wait(12)
        return result

    monkeypatch.setattr(engine, "_scan", delayed)
    second = school.user(CHEN)
    with ThreadPoolExecutor(1) as pool:
        request = pool.submit(
            teacher.post, "book/scan", dict(ref(b), confirmed=True, tools=["output"]), 409
        )
        try:
            assert ready.wait(25)
            assert second.post("book/plan", ref(b), 503)["code"] == "REVIEW_BUSY"
            w.put(i)
        finally:
            done.set()
        request.result()
    assert not engine._reports and open_book(teacher)["report"] is None
    assert len(open_book(teacher)["students"]) == 2


def test_model_input_and_race(tmp_path, monkeypatch):
    requests = []
    ready, done = Event(), Event()

    def fake(self, messages, schema, **kw):
        requests.append(messages)
        if len(requests) == 2:
            raise ModelError("模拟模型不可用")
        if len(requests) == 3:
            ready.set()
            assert done.wait(10)
        return {"feedback": "请比较刚好达到条件的输入。"}, {
            "ms": 9,
            "prompt": 5,
            "tokens": 4,
            "cached": None,
        }

    monkeypatch.setattr(LocalModel, "ask", fake)
    with ExitStack() as stack:
        school = School(tmp_path, stack, model=LocalModel("test-only"))
        teacher, w = (school.user(n) for n in (CHEN, WANG))
        i = w.item()
        v = w.put(i, i["starter_code"] + "  # 合成学生标记")
        b = open_book(teacher)
        req = dict(ref(b), mode="model", sid=sid_for(b, v))
        assert school.admin.get("admin/model/status")["state"] == "unverified"
        d = teacher.post("book/suggest", req)
        assert d["mode"] == "model" and not open_book(teacher)["marks"]
        for secret in (
            "合成学生标记",
            WANG,
            v["submission_id"],
            sid_for(b, v),
            "private_evidence",
            "reference",
        ):
            assert secret not in str(requests)
        assert school.admin.get("admin/model/status")["state"] == "available"
        assert teacher.post("book/suggest", req, 502)["code"] == "MODEL_UNAVAILABLE"
        assert school.admin.get("admin/model/status")["state"] == "degraded"
        assert teacher.post("book/suggest", dict(req, mode="rule"))["mode"] == "rule"
        with ThreadPoolExecutor(1) as pool:
            pending = pool.submit(teacher.post, "book/suggest", req, 409)
            try:
                assert ready.wait(10)
                w.put(i)
            finally:
                done.set()
            pending.result()
        metrics = school.admin.get("admin/model/metrics")
        assert metrics["attempts"] == 3 and metrics["valid_responses"] == 2
        assert not open_book(teacher)["marks"] and not w.get("v1/me/archive")["items"]
