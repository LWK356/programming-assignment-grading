"""队长确认的校内规则。真实 HTTP，使用临时库、合成账号和两个独立浏览器会话。"""

import csv
import io
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from backend import __main__ as launch
from backend.campus import __main__ as campus

from .test_flow import CHEN, LI, WANG, open_book, review, sid_for

PRIVATE = {"attempt_no", "review_code", "decisions", "version", "sid", "current_grade"}


def check_private(data):
    if isinstance(data, list):
        for item in data:
            check_private(item)
    if isinstance(data, dict):
        assert not PRIVATE.intersection(data)
        for v in data.values():
            check_private(v)


def test_student_and_admin_contracts_do_not_advertise_attempts(school):
    spec = school.app.openapi()
    seen = set()

    def visit(obj):
        if isinstance(obj, list):
            for item in obj:
                visit(item)
        if not isinstance(obj, dict):
            return
        ref = obj.get("$ref")
        if ref and ref not in seen:
            seen.add(ref)
            visit(spec["components"]["schemas"][ref.split("/")[-1]])
        assert not PRIVATE.intersection(obj.get("properties", {}))
        for v in obj.values():
            visit(v)

    for path, methods in spec["paths"].items():
        if path.startswith(("/api/v1/", "/api/admin/", "/api/auth/")):
            for operation in methods.values():
                visit(operation["responses"])
    assert any(ref.endswith("/CampusSubmission") for ref in seen)


def test_one_current_grade_across_groups_and_replays(school):
    w, li, t = (school.user(acct) for acct in (WANG, LI, CHEN))
    item = w.item()
    key = uuid4().hex
    first = w.put(item, key=key)
    check_private(first)
    b = open_book(t)
    sid = sid_for(b, first)
    b = t.post("book/publish", review(b, 82, "看一看边界输入。"))["book"]
    original = w.get("v1/me/inbox")["items"][0]
    assert original["final_score"] == 82
    assert not {"suite_id", "submission_id"}.intersection(original)
    read_path = "v1/me/inbox/" + original["decision_id"] + "/read"
    assert w.post(read_path) == {"read": True, "decision_id": original["decision_id"]}
    li.post(read_path, expected=404)
    raw = "D" + first["submission_id"] + "-" + str(b["published"][sid]["version"])
    w.post("v1/me/inbox/" + raw + "/read", expected=404)
    assert original["decision_id"] != raw
    b = t.post(
        "book/scan", {"book": b["id"], "rev": b["rev"], "confirmed": True, "tools": ["output"]}
    )["book"]
    second = w.put(item, item["starter_code"].replace("> 60", ">= 60"))
    check_private(second)
    new = open_book(t)
    assert b["id"] != new["id"]
    other = sid_for(new, second)
    assert new["reviews"][other]["current_grade"] == {"attempt_no": 1, "score": 82}
    new = t.post("book/publish", review(new, 95, "边界处理正确。"))["book"]
    assert new["reviews"][other]["current_grade"] == {"attempt_no": 2, "score": 95}
    w.post(read_path, expected=404)
    current = w.get("v1/me/inbox")
    assert current["unread"] == len(current["items"]) == 1
    assert current["items"][0]["comment"] == "边界处理正确。"
    path = "v1/items/" + item["item_id"] + "/submissions"
    page = w.get(path + "?limit=1")
    previous = w.get(path + "?cursor=" + page["next_cursor"])
    assert [s["items"][0]["submission_id"] for s in (page, previous)] == [
        second["submission_id"],
        first["submission_id"],
    ]
    snapshots = [page, previous, w.put(item, key=key)]
    for sub in [first, second]:
        detail = w.get("v1/submissions/" + sub["submission_id"])
        assert (
            sub["source"] == detail["source"]
            and sub["provisional_score"] == detail["provisional_score"]
        )
        snapshots.append(detail)
    for entry in snapshots:
        assert set(entry["effective_grade"]) == {"created_at", "final_score"}
        assert entry["effective_grade"]["final_score"] == 95
    check_private([current, *snapshots, w.get("v1/me/archive")])
    assert "看一看边界输入" not in str([current, *snapshots, w.get("v1/me/archive")])
    assert [r["score"] for r in w.get("v1/me/archive")["items"]] == [95]
    result = t.post(
        "book/withdraw", {"book": new["id"], "sid": other, "rev": new["rev"], "confirm": True}
    )["book"]
    assert result["reviews"][other]["current_grade"] == {"attempt_no": 1, "score": 82}
    exported = t.post("book/csv", {"book": result["id"], "rev": result["rev"]})["csv"]
    row = next(csv.DictReader(io.StringIO(exported)))
    assert row["提交稿次"] == "2" and float(row["本稿草稿分"]) == 95
    assert (
        row["本稿已发布分"] == ""
        and row["当前生效稿次"] == "1"
        and float(row["当前生效成绩"]) == 82
    )
    w.post("v1/me/inbox/" + current["items"][0]["decision_id"] + "/read", expected=404)
    assert w.get("v1/me/inbox")["items"] == [dict(original, read=True)]
    assert w.put(item, key=key)["effective_grade"]["final_score"] == 82
    assert w.get("v1/me/archive")["items"][0]["comment"] == original["comment"]
    result = t.post(
        "book/withdraw", {"book": b["id"], "sid": sid, "rev": b["rev"], "confirm": True}
    )["book"]
    assert result["reviews"][sid]["current_grade"] is None
    assert len(w.get(path)["items"]) == 2 and w.get(path)["effective_grade"] is None
    assert not w.get("v1/me/archive")["items"] and not w.get("v1/me/inbox")["items"]
    w.post(read_path, expected=404)
    assert w.put(item, key=key)["effective_grade"] is None
    # 对同一份代码重新发布新评语时，产生一条新的未读消息。
    t.post("book/publish", review(result, 82, "继续练习。"))
    latest = w.get("v1/me/inbox")
    assert latest["unread"] == 1 and latest["items"][0]["decision_id"] != original["decision_id"]
    w.post(read_path, expected=404)


def test_same_course_term_enrollment_and_archive(school):
    a = school.admin
    wang = {"user_id": school.users[WANG]["user_id"], "kind": "student"}
    teacher = {"user_id": school.users[CHEN]["user_id"], "kind": "teacher"}
    path = "admin/classes/K2/members"
    assert a.post(path, wang, 409)["code"] == "COURSE_TERM_CONFLICT"
    a.post(path, dict(wang, retake=True), 422)
    query = "admin/users?available_for=K2"
    assert WANG not in str(a.get(query))
    assert CHEN in str(a.get(query))
    a.post(path, teacher, 201)
    assert CHEN not in str(a.get(query))
    archived = a.patch("admin/classes/K1", {"status": "archived", "rev": 1})
    assert a.post(path, wang, 409)["code"] == "COURSE_TERM_CONFLICT"
    a.get("admin/users?available_for=K1", 409)
    # 归档不清空成员。仍然允许直接从原班向活动班转班。
    moved = a.post(
        "admin/class-transfers",
        {"membership_id": school.mid(WANG), "to_class_id": "K2", "confirm": True},
    )
    assert moved["previous"]["ended_at"] and moved["current"]["class_id"] == "K2"
    a.patch("admin/classes/K1", {"status": "active", "rev": archived["rev"]})
    assert WANG not in str(school.members()) and school.mid(WANG, "K2")


def test_term_equivalence_and_different_course_or_semester(school):
    a = school.admin
    uid = school.users[WANG]["user_id"]

    def create(course, term, code):
        return a.post(
            "admin/classes",
            {"course_id": course, "term": term, "label": "样例" + code, "class_code": code},
            201,
        )["class_id"]

    def add(kid, expected):
        return a.post(f"admin/classes/{kid}/members", {"user_id": uid, "kind": "student"}, expected)

    kid = create("C1", "２０２６　秋季", "03")
    a.post(
        "admin/classes",
        {"course_id": "C1", "term": "2026秋季", "class_code": "03", "label": "重复班号"},
        409,
    )
    assert add(kid, 409)["code"] == "COURSE_TERM_CONFLICT"
    assert WANG not in str(a.get("admin/users?available_for=" + kid))
    nxt = create("C1", "2027 春季", "04")
    add(nxt, 201)
    with school.app.state.student.connection(write=True) as (db, _):
        db.execute("INSERT INTO courses VALUES('C2','CS102','数据结构')")
    other = create("C2", "2026 秋季", "01")
    add(other, 201)
    mid = school.mid(WANG)
    for invalid in (nxt, other):
        a.post(
            "admin/class-transfers",
            {"membership_id": mid, "to_class_id": invalid, "confirm": True},
            409,
        )
    a.post("admin/class-transfers", {"membership_id": mid, "to_class_id": kid, "confirm": True})
    assert {x["class_id"] for x in school.user(WANG).get("v1/courses")["items"]} == {
        kid,
        nxt,
        other,
    }
    assert add("K1", 409)["code"] == "COURSE_TERM_CONFLICT"


def test_two_admin_requests_cannot_create_two_memberships(school):
    a = school.admin
    s = a.post(
        "admin/users", {"account": "00000088", "display_name": "测试学生", "role": "student"}, 201
    )
    data = {"user_id": s["user_id"], "kind": "student"}

    def add(kid):
        return a.http.post("/api/admin/classes/" + kid + "/members", json=data).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(add, ("K1", "K2"))) == [201, 409]
    assert sum(m["user_id"] == s["user_id"] for k in ("K1", "K2") for m in school.members(k)) == 1


def test_default_entry_is_campus(monkeypatch):
    calls = []
    monkeypatch.setattr(campus, "main", lambda args: calls.append(("campus", args)))
    monkeypatch.setattr(launch, "create_app", lambda *_a, **_k: "legacy")
    monkeypatch.setattr(launch.uvicorn, "run", lambda app, **kw: calls.append((app, kw["port"])))
    launch.main([])
    launch.main(["--port", "6100"])
    launch.main(["campus", "--no-browser"])
    launch.main(["teacher", "--port", "6111"])
    assert calls == [
        ("campus", []),
        ("campus", ["--port", "6100"]),
        ("campus", ["--no-browser"]),
        ("legacy", 6111),
    ]
