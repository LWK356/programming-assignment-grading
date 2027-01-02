"""与联调手册逐项核对，在临时库验证身份、班级和版本边界。"""

from datetime import datetime
from uuid import uuid4

from .test_flow import CHEN, WANG, open_book, review, sid_for


def test_highest_published_attempt_then_withdraw(school):
    student, teacher = school.user(WANG), school.user(CHEN)
    item = student.item()
    first = student.put(item)
    second = student.put(item, item["starter_code"].replace("> 60", ">= 60"))
    book = open_book(teacher)
    # 故意倒序发布，不允许按发布时间把首稿认成当前成绩。
    for sub, score in [(second, 95), (first, 82)]:
        data = dict(review(book, score), sid=sid_for(book, sub))
        book = teacher.post("book/publish", data)["book"]
    assert all(
        row["current_grade"] == {"score": 95, "attempt_no": 2} for row in book["reviews"].values()
    )
    archive = student.get("v1/me/archive")["items"]
    assert len(archive) == 1 and archive[0]["score"] == 95
    assert datetime.fromisoformat(archive[0]["at"]).tzinfo is not None
    inbox = student.get("v1/me/inbox")["items"]
    assert len(inbox) == 1 and inbox[0]["final_score"] == 95 and inbox[0]["effective"]
    withdrawn = teacher.post(
        "book/withdraw",
        {"book": book["id"], "rev": book["rev"], "sid": sid_for(book, second), "confirm": True},
    )["book"]
    assert all(
        row["current_grade"] == {"score": 82, "attempt_no": 1}
        for row in withdrawn["reviews"].values()
    )
    remaining = student.get("v1/me/archive")["items"]
    assert len(remaining) == 1 and remaining[0]["effective"] and remaining[0]["score"] == 82
    assert (
        student.get("v1/submissions/" + second["submission_id"])["effective_grade"]["final_score"]
        == 82
    )


def test_archive_class_keeps_grades_only(school):
    student, teacher, admin = school.user(WANG), school.user(CHEN), school.admin
    group = admin.patch("admin/classes/K1", {"rev": 1, "label": "Python　程序设计一班"})
    item = student.item()
    student.put(item)
    teacher.post("book/publish", review(open_book(teacher), 91))
    group = admin.patch("admin/classes/K1", {"rev": group["rev"], "status": "archived"})
    assert not student.get("v1/courses")["items"]
    assert not teacher.post("book/list")["books"]
    student.put(item, expected=404)
    teacher.get("teacher/classes/K1/members", 404)
    assert student.get("v1/me/archive")["items"][0]["score"] == 91
    admin.patch("admin/classes/K1", {"rev": group["rev"], "status": "active"})
    assert student.item()["item_id"] == item["item_id"]
    assert open_book(teacher)["published"]


def test_open_question_retired_by_new_attempt(school):
    student, teacher = school.user(WANG), school.user(CHEN)
    item = student.item()
    sid = student.put(item)["submission_id"]
    path = "v1/submissions/" + sid
    ask = student.post(
        path + "/help-requests",
        {"text": "边界如何处理？"},
        201,
        headers={"Idempotency-Key": uuid4().hex},
    )
    assert teacher.get("teacher/follow-up?class_id=K1")["questions"]
    student.put(item)
    assert not teacher.get("teacher/follow-up?class_id=K1")["questions"]
    assert student.get(path + "/support")["requests"][0]["state"] == "superseded"
    teacher.post(
        "teacher/reply",
        {"submission_id": sid, "help_id": ask["help_id"], "text": "已收到", "confirm": True},
        409,
    )
    assert not student.get("v1/me/inbox")["items"]


def test_openapi_matches_required_headers(school):
    spec = school.app.openapi()
    keys = []
    for path, methods in spec["paths"].items():
        for op in methods.values():
            headers = [
                p["name"] for p in op.get("parameters", []) if p["in"] == "header" and p["required"]
            ]
            assert len(headers) == len(set(headers))
            if path not in ("/api/auth/login", "/api/auth/me"):
                assert "X-CSRF-Token" in headers
            if path != "/api/auth/login":
                assert op["security"] == [{"APIKeyCookie": []}]
            if "Idempotency-Key" in headers:
                keys.append(path)
    assert len(keys) == 5
