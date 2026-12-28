"""两个匿名学生，独立浏览器会话和一名教师。所有请求经过真实的本机 HTTP。"""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from backend.app import create_app
from backend.classroom.access import Classroom
from backend.student.catalog import ITEMS

INBOX = "/me/inbox"
HISTORY = "/items/I1/submissions"
T = "/api/book/"
CONFLICT = ITEMS["I1"].starter.replace("> 60", "% 100 >= 60")


def books(t):
    rows = t.post(T + "list", json={}).raise_for_status().json()["books"]
    return [b for b in rows if b["source"] == "学生提交"]


def get(t, book=None):
    key = book or books(t)[-1]["id"]
    return t.post(T + "get", json={"book": key}).raise_for_status().json()


def change(t, b, action, *, status=200, **body):
    r = t.post(T + action, json=dict(book=b["id"], rev=b["rev"], **body))
    assert r.status_code == status, r.text[:120]
    return r.json()["book"] if status == 200 else r.json()["error"]


def publish(t, b, sub, score=95.75, comment="请用边界值解释你的思路。", **kw):
    return change(
        t, b, "publish", sid=sub["review_code"], score=score, comment=comment, confirm=True, **kw
    )


def test_doors_and_no_secrets(open_client, tmp_path, caplog):
    room = Classroom()
    app = create_app(classroom=room, data_dir=tmp_path)
    with open_client(app) as c:
        assert c.get("/").headers["location"] == "/student.html"
        assert c.get("/api/v1/me/inbox").status_code == 401
        for path in (
            "/teacher",
            "/teacher.html",
            "/teacher/login",
            "/result",
            "/api/tasks",
            "/api/teacher/status",
            "/openapi.json",
        ):
            assert c.get(path).status_code == 403
        for action in ("get", "list", "publish", "result", "csv", "scan"):
            assert c.post(T + action, json={}).status_code == 403
        login = "/api/teacher/login"
        assert c.post(login, json={"code": room.code}).status_code == 403
        c.headers.update({"host": f"localhost:{c.base_url.port}"})
        assert c.get("/teacher").headers["location"] == "/teacher/login"
        assert room.code not in c.get("/teacher/login").text
        assert c.post("/api/v1/practice/session", json={}).status_code == 403
        assert c.post(T + "get", json={"book": "demo"}).status_code == 403
        assert c.post(login, json={"code": "incorrect"}).status_code == 403
        assert (
            c.post(
                login, json={"code": room.code}, headers={"origin": "http://127.0.0.1:6006"}
            ).status_code
            == 403
        )
        assert c.post(login, json={"code": room.code, "role": "other"}).status_code == 400
        auth = c.post(login, json={"code": room.code})
        assert auth.status_code == 200
        cookie = auth.headers["set-cookie"]
        assert "httponly" in cookie.lower() and "samesite=strict" in cookie.lower()
        assert room.code not in cookie + caplog.text
        assert c.post(T + "get", json={"book": "demo"}).status_code == 200
        c.headers.pop("host")
        c.headers["cookie"] = cookie.split(";", 1)[0]
        assert c.post(T + "get", json={"book": "demo"}).status_code == 403
    assert not (tmp_path / "teacher.sqlite3").exists()
    with pytest.raises(ValueError):
        create_app(classroom=room, data_dir=tmp_path, student_db=tmp_path / "other.sqlite3")


def test_two_people_unread_and_no_cross_publish(room_clients, correct):
    with room_clients() as (s, other, t):
        assert s.get(INBOX) == {"enabled": True, "items": [], "unread": 0}
        s.post("/items/I1/runs", {"source": correct, "mode": "public"}, 200)
        assert not books(t)
        a = s.submit(key="only-once")
        assert s.submit(key="only-once") == a
        before = get(t)
        b = other.submit(correct + "  # other-original")
        assert a["review_code"] != b["review_code"]
        assert "刷新" in publish(t, before, a, status=400)
        book = get(t)
        assert book["rev"] == before["rev"] + 1
        assert book["students"] == {x["review_code"]: x["source"] for x in [a, b]}
        assert book["auto"][a["review_code"]]["score"] == 60
        assert len(book["task"]["tests"]) == 3
        sid = a["review_code"]
        book = change(t, book, "save", sid=sid, score=98, comment="仅教师所见")
        assert not s.get(INBOX)["items"] and not s.get(HISTORY)["effective_grade"]
        book = publish(t, book, a)
        book = publish(t, book, b, 0, "other-comment")
        result = s.get(INBOX)
        (msg,) = result["items"]
        assert msg["effective"] and msg["version"] == 1 and msg["review_code"] == sid
        assert result["unread"] == 1 and msg["final_score"] == 95.75
        assert (msg["course_id"], msg["assignment_id"], msg["item_id"]) == ("C1", "A3", "I1")
        assert other.get(INBOX)["items"][0]["final_score"] == 0
        assert s.get("/submissions/" + b["submission_id"], 404)["code"] == "NOT_FOUND"
        page = s.get("/submissions/" + a["submission_id"])
        assert page["decisions"][0]["version"] == 1
        assert page["effective_grade"] == s.get(HISTORY)["effective_grade"]
        assert page["provisional_score"] == 60
        blob = json.dumps([result, page, s.get(HISTORY)], ensure_ascii=False)
        for token in (
            "other-original",
            "other-comment",
            "仅教师所见",
            "private_evidence",
            "reference",
            "cookie_hash",
            "published",
            b["submission_id"],
            book["published"][sid]["key"],
            book["id"],
        ):
            assert token not in blob
        read = INBOX + "/" + msg["decision_id"] + "/read"
        other.post(read, {}, 404)
        assert (
            s.http.post("/api/v1" + read, json={}, headers={"X-CSRF-Token": "bad"}).status_code
            == 403
        )
        assert s.post(read, {}, 200) == s.post(read, {}, 200)
        assert s.get(INBOX)["unread"] == 0 and other.get(INBOX)["unread"] == 1
        book = change(t, book, "save", sid=sid, score=97, comment="更新的草稿")
        assert s.get(INBOX)["items"][0]["final_score"] == 95.75
        book = change(t, book, "release", ids=[sid], confirm=True)
        second = s.get(INBOX)
        assert len(second["items"]) == 1 and second["unread"] == 1
        assert second["items"][0]["version"] == 2 and second["items"][0]["final_score"] == 97
        s.post(read, {}, 404)
        book = change(t, book, "withdraw", sid=sid, confirm=True)
        assert not s.get(INBOX)["items"] and s.get(HISTORY)["effective_grade"] is None
        assert not s.submit(key="only-once")["decisions"]
        assert not s.get("/submissions/" + a["submission_id"])["decisions"]
        assert len(other.get(INBOX)["items"]) == 1
        publish(t, book, a, 100, "新一版")
        assert s.get(INBOX)["items"][0]["version"] == 3


def test_resubmit_grade_matches_exact_attempt_and_suite(room_clients, correct):
    with room_clients() as (s, _, t):
        a = s.submit(CONFLICT)
        first = get(t)
        sid = a["review_code"]
        assert first["auto"][sid]["score"] == 100 and first["auto"][sid]["note"]
        assert first["auto"][sid]["hits"] == []
        first = publish(t, first, a, 70, "第一次")
        with s.database() as db:
            db.execute("UPDATE suites SET suite_id='T2' WHERE item_id='I1'")
        s.submit(CONFLICT, expect=409)
        b = s.submit(CONFLICT, expected_suite_id="T2", key="t2-second")
        assert b["suite_id"] == "T2" and b["provisional_score"] == 83
        assert b["decisions"] == [] and b["effective_grade"]["suite_id"] == "T1"
        assert len(books(t)) == 2
        second = get(t)
        assert second["id"] != first["id"] and second["auto"][b["review_code"]]["score"] == 83
        second = change(t, second, "grade", trusted=True)
        assert second["auto"][b["review_code"]]["score"] == 83
        second = publish(t, second, b, 88, "第二次")
        first = publish(t, first, a, 71, "只改第一次")
        history = s.get(HISTORY)
        assert history["effective_grade"]["submission_id"] == b["submission_id"]
        assert [r["final_score"] for r in s.get(INBOX)["items"] if r["effective"]] == [88]
        assert (
            s.get("/submissions/" + a["submission_id"])["decisions"][0]["comment"] == "只改第一次"
        )
        change(t, second, "withdraw", sid=b["review_code"], confirm=True)
        assert s.get(HISTORY)["effective_grade"]["final_score"] == 71
        change(t, first, "withdraw", sid=sid, confirm=True)
        assert (
            s.submit(CONFLICT, expected_suite_id="T2", key="t2-second")["effective_grade"] is None
        )
        c = s.submit(correct, expected_suite_id="T2")
        variant = s.submit(item="V1", parent_round_id=c["round_id"])
        assert "review_code" not in variant
        assert sum(b["n"] for b in books(t)) == 3


def test_cross_transaction_interrupt_and_simultaneous_retries(room_clients, correct):
    with room_clients() as (s, _, t):
        with s.database() as db:
            db.execute("""CREATE TRIGGER abort_write BEFORE INSERT ON receipts
                          BEGIN SELECT RAISE(ABORT,'simulated failure'); END""")
        s.submit(correct, key="one-delivery", expect=500)
        assert not books(t) and not s.get(HISTORY)["items"]
        with s.database() as db:
            for table in [
                "room_books",
                "room_entries",
                "submissions",
                "room_members",
                "receipts",
                "learning_rounds",
            ]:
                assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
            db.execute("DROP TRIGGER abort_write")
        with ThreadPoolExecutor(max_workers=5) as pool:
            copies = list(pool.map(lambda _: s.submit(correct, key="one-delivery"), range(6)))
        assert all(a == copies[0] for a in copies)
        assert len(books(t)) == 1 and books(t)[0]["n"] == 1
        with s.database() as db:
            assert db.execute("PRAGMA foreign_key_check").fetchall() == []
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_no_match_by_nickname_or_import_and_survives_restart(room_clients):
    with room_clients() as (s, _, t):
        a = s.submit()
        old = get(t)
        shadow = t.post(
            T + "create", json={k: old[k] for k in ("course", "task", "students")}
        ).json()["id"]
        publish(t, get(t, shadow), a, 1, "另一班的同名提交")
        assert not s.get(INBOX)["items"]
        publish(t, old, a)
        saved = s.get(INBOX)
        token = s.http.cookies["edu_room_session"]
        previous = t.cookies["edu_room_teacher"]
    with room_clients(token=token) as (fresh, _, t):
        assert fresh.get(INBOX) == saved
        assert fresh.get(HISTORY)["effective_grade"]["final_score"] == 95.75
        assert (
            t.post(
                T + "list", json={}, headers={"Cookie": "edu_room_teacher=" + previous}
            ).status_code
            == 403
        )


def test_quality_review_keeps_provisional_scores_and_frozen_snapshot(room_clients):
    with room_clients() as (s, other, t):
        a = s.submit()
        b = other.submit(CONFLICT)
        book = get(t)
        old = book["auto"]
        assert old[a["review_code"]]["passed"] == 3 and old[b["review_code"]]["total"] == 5
        book = change(t, book, "grade", trusted=True)
        assert book["auto"] == old
        checked = change(
            t,
            book,
            "scan",
            task=book["task"],
            students=book["students"],
            tools=["output"],
            probes=[[[100]]],
            confirmed=True,
        )
        assert checked["auto"] == old and checked["report"]
        s.submit()
        assert len(books(t)) == 2 and books(t)[1]["n"] == 1
        assert get(t, book["id"]) == checked


@pytest.mark.parametrize("key", ["I1", "I2", "I3"])
def test_all_originals_keep_public_cases_and_correct_answer(room_clients, key):
    with room_clients() as (s, _, t):
        a = s.submit(item=key)
        book = get(t)
        item = ITEMS[key]
        assert book["practice"] == {"item_id": key, "suite_id": "T1"}
        assert [c["args"][0] for c in book["task"]["tests"]] == [list(v) for v in item.public]
        approved = s.submit(item=key, source=book["task"]["reference"])
        assert approved["status"] == "passed"
        book = change(t, get(t), "grade", trusted=True)
        assert book["auto"][approved["review_code"]]["score"] == 100
        assert book["students"][a["review_code"]] == a["source"]
        assert s.get(INBOX)["unread"] == 0


def test_standalone_keeps_its_own_mode(student):
    assert student.get(INBOX) == {"enabled": False, "items": [], "unread": 0}
    assert "review_code" not in student.submit()
    student.post(INBOX + "/missing/read", {}, 404)
