"""本机端到端：同学、跨班教师、撤任、转班与转校。"""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

WANG = "202311012116"
LI = "202311012117"
CHEN = "T10001"
LEE = "T10002"


def open_book(t):
    summary = t.post("book/list")["books"][0]
    return t.post("book/get", {"book": summary["id"]})


def sid_for(book, submission):
    """编号只由教师从本班成绩册读取，学生端只返回自己的提交标识。"""
    return next(
        sid
        for sid, row in book["reviews"].items()
        if row["submission_id"] == submission["submission_id"]
    )


def review(b, score=87.25, comment="回看边界处的输出"):
    return {
        "book": b["id"],
        "rev": b["rev"],
        "sid": list(b["students"])[-1],
        "score": score,
        "comment": comment,
        "confirm": True,
    }


def test_three_roles(school):
    a = school.admin
    w, li, t, t2 = [school.user(x) for x in (WANG, LI, CHEN, LEE)]
    assert len(w.me["teaching_classes"]) == 1 and "students" not in w.me["teaching_classes"][0]
    assert LI not in str(w.get("auth/me")) and "小李" not in str(w.get("v1/courses"))
    assert len(t.get("teacher/classes/K1/members")["items"]) == 2
    t.get("teacher/classes/K2/members", 404)
    w.get("admin/users", 403)
    w.get("teacher/classes/K1/members", 403)
    a.post("book/list", expected=403)
    a.get("v1/me/archive", 403)
    w.get("v1/courses/C1/assignments?class_id=K2", 404)
    item = w.item()
    sub = w.put(item)
    code = item["starter_code"].replace("> 60", ">= 60")
    second = w.put(item, code)
    assert "attempt_no" not in second and second["status"] == "passed"
    assert "private_evidence" not in second
    li.get("v1/submissions/" + sub["submission_id"], 404)
    li.get("v1/learning-rounds/" + second["round_id"], 404)
    assert not li.get("v1/items/" + item["item_id"] + "/submissions")["items"]
    assert not t2.post("book/list")["books"]
    stats = t.get("teacher/classes/K1/assignments")["items"][0]
    assert (stats["expected"], stats["submitted"], stats["submissions"]) == (2, 1, 2)
    aid = stats["assignment_id"]
    roster = t.get("teacher/assignments/" + aid + "/roster")["items"]
    assert [x["originals"] for x in roster] == [2, 0]
    b = open_book(t)
    assert b["reviews"][sid_for(b, second)]["attempt_no"] == 2
    p = review(b)
    t2.post("book/publish", p, 404)
    t2.post("book/get", {"book": b["id"]}, 404)
    t2.post("book/csv", {"book": b["id"]}, 404)
    w.post("book/publish", p, 403)
    b = t.post("book/save", dict(p, confirm=False))["book"]
    assert not w.get("v1/me/archive")["items"]
    t.post("book/publish", p, 409)
    b = t.post("book/publish", review(b))["book"]
    assert "key" not in b["published"][p["sid"]]
    b = t.post("book/save", dict(review(b, 98), confirm=False))["book"]
    assert w.get("v1/me/archive")["items"][0]["score"] == 87.25
    assert w.get("v1/me/inbox")["items"][0]["final_score"] == 87.25
    assert not li.get("v1/me/inbox")["items"]
    assert not li.get("v1/me/archive")["items"]
    assert "87.25" in t.post("book/csv", {"book": b["id"]})["csv"]
    a.patch("admin/memberships/" + school.mid(CHEN), {"confirm": True})
    for op in ("get", "csv", "publish"):
        t.post("book/" + op, review(b) if op == "publish" else {"book": b["id"]}, 404)
    assert t.post("book/list")["books"] == []
    assert w.get("v1/me/archive")["items"]
    a.post("admin/classes/K1/members", {"kind": "teacher", "user_id": t2.me["user_id"]}, 201)
    assert len(t2.get("auth/me")["teaching_classes"]) == 2
    t2.post("book/withdraw", {"book": b["id"], "rev": b["rev"], "sid": p["sid"], "confirm": True})
    assert not w.get("v1/me/archive")["items"]
    assert not w.get("v1/me/inbox")["items"]


def test_transfer_then_exit(school):
    a = school.admin
    w, t, t2 = [school.user(x) for x in (WANG, CHEN, LEE)]
    other = school.user(WANG)
    i = w.item()
    key = uuid4().hex
    sub = w.put(i, key=key)
    path = "v1/submissions/" + sub["submission_id"]
    ask = w.post(
        path + "/help-requests",
        {"text": "刚好及格如何判断？"},
        201,
        headers={"Idempotency-Key": uuid4().hex},
    )
    b = open_book(t)
    old_mid = school.mid(WANG)
    action = {"membership_id": old_mid, "to_class_id": "K2", "confirm": True}
    moved = a.post("admin/class-transfers", action)
    assert moved["previous"]["ended_at"] and moved["current"]["class_id"] == "K2"
    a.post("admin/class-transfers", action, 409)
    w.put(i, key=key, expected=404)
    w.put(i, expected=404)
    w.get(path, 404)
    assert t.get("teacher/follow-up?class_id=K1")["questions"][0]["help_id"] == ask["help_id"]
    reply = {
        "submission_id": sub["submission_id"],
        "help_id": ask["help_id"],
        "text": "再看等于边界的那个输入。",
        "confirm": True,
    }
    t2.post("teacher/reply", reply, 404)
    t2.post("book/publish", review(b, 0), 404)
    t.post("teacher/reply", reply)
    b = t.post("book/publish", review(b, 0))["book"]
    assert w.get("v1/me/archive")["items"][0]["score"] == 0
    messages = w.get("v1/me/inbox")["items"]
    assert len(messages) == 2 and any(
        x.get("effective") and x["final_score"] == 0 for x in messages
    )
    answer = next(x for x in messages if "question" in x)
    assert answer["comment"] == reply["text"]
    assert not {"submission_id", "attempt_no", "review_code", "version"}.intersection(answer)
    w.post("v1/me/inbox/" + answer["decision_id"] + "/read")
    t2.post("book/get", {"book": b["id"]}, 404)
    assert not w.get("v1/courses/C1/assignments?class_id=K2")["items"]
    new = t2.get("teacher/classes/K2/assignments")["items"][0]["assignment_id"]
    t2.post(
        "teacher/assignments/" + new + "/supplement", {"user_id": w.me["user_id"], "confirm": True}
    )
    i2 = w.item("K2")
    assert i2["item_id"] != i["item_id"] and i["code"] == i2["code"]
    new_sub = w.put(i2)
    new_book = open_book(t2)
    assert new_book["reviews"][sid_for(new_book, new_sub)]["attempt_no"] == 1
    t.post("book/get", {"book": new_book["id"]}, 404)
    u = w.me["user_id"]
    lookup = {"user_id": u, "reason": "verified_request", "confirm": True}
    a.post("admin/archive-lookups", lookup, 409)
    left = a.post(
        "admin/students/" + u + "/transfer-out",
        {"reason": "school_transfer", "confirm": True, "rev": w.me["rev"]},
    )
    assert left["profile"]["enrollment_status"] == "transferred_out"
    for c in (w, other):
        c.get("v1/me/archive", 401)
        c.get("auth/me", 401)
    w.login(WANG, school.credentials[WANG], 401)
    a.patch("admin/users/" + u + "/status", {"rev": left["rev"], "status": "active"}, 409)
    assert not any(m["user_id"] == u for m in school.members("K2"))
    t.post("book/csv", {"book": b["id"]}, 404)
    res = a.post("admin/archive-lookups", lookup)
    assert len(res["items"]) == 1 and res["items"][0]["score"] == 0
    assert not {"source", "attempt_no", "version", "review_code", "submission_id"}.intersection(
        res["items"][0]
    )
    assert a.get("admin/audit-logs?action=archive.lookup")["total"] == 1


def test_rollback_when_duplicate_target(school):
    a = school.admin
    mid = school.mid(WANG)
    # 模拟 0.5 旧库的重复关系。当前公开接口不会创建第二条同课同期在读。
    with school.app.state.student.connection(write=True) as (db, now):
        db.execute(
            "INSERT INTO class_memberships VALUES('Mlegacy',?,'K2','student',?,NULL)",
            (school.users[WANG]["user_id"], now),
        )
    assert a.get("admin/classes/K1/members")["conflicting_student_ids"] == [
        school.users[WANG]["user_id"]
    ]
    a.post(
        "admin/class-transfers", {"membership_id": mid, "to_class_id": "K2", "confirm": True}, 409
    )
    assert school.mid(WANG) == mid
    assert not a.get("admin/audit-logs?action=membership.end")["items"]


def test_concurrent_transfer(school):
    action = {"membership_id": school.mid(WANG), "to_class_id": "K2", "confirm": True}

    def move(_):
        return school.admin.http.post("/api/admin/class-transfers", json=action).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(move, range(2))) == [200, 409]
    assert (
        school.mid(WANG, "K2")
        and school.admin.get("admin/audit-logs?action=student.transfer")["total"] == 1
    )
