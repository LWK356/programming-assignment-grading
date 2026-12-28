"""用真实 HTTP 和隔离 SQLite 核验协议、所有权、版本快照与并发。"""

import json
import logging
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import httpx
from backend.app import create_app
from backend.student.catalog import ITEMS

Q01 = ITEMS["I1"]
READ = "/assignments/A3"
RUN = "/items/I1/runs"
HISTORY = "/items/I1/submissions"
SESSION = "/practice/session"
SUBMIT = {"source": Q01.starter, "expected_suite_id": "T1", "expected_policy_rev": 1}
CONFLICT = Q01.starter.replace("> 60", "% 100 >= 60")


def test_openapi_and_local_session(student):
    doc = student.http.get("/openapi.json").json()
    paths = doc["paths"]
    route = paths["/api/v1/items/{item_id}/submissions"]
    assert set(route) == {"get", "post"}
    post = route["post"]
    assert "201" in post["responses"] and "422" in post["responses"]
    assert post["responses"]["409"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/ErrorBody"
    )
    assert {"X-CSRF-Token", "Idempotency-Key"} <= {p["name"] for p in post["parameters"]}
    assert post["security"] and "private_evidence" not in str(doc)
    assert student.profile == student.get("/me") == student.post(SESSION, {}, expect=200)
    cookie = student.http.post("/api/v1" + SESSION, json={}).headers["set-cookie"].lower()
    assert all(v in cookie for v in ("httponly", "samesite=strict", "path=/api/v1"))
    assert student.get("/courses")["items"][0]["role"] == "student"
    assert [x["assignment_id"] for x in student.get("/courses/C1/assignments")["items"]] == [
        "A3",
        "A4",
    ]
    for path in ("/courses/C2/assignments", "/assignments/B3", "/items/XX/submissions", "/nobody"):
        assert student.get(path, 404)["code"] == "NOT_FOUND"


def test_open_run_submit_history(student, correct):
    initial = student.get(READ)
    (item,) = initial["items"]
    assert initial["course_id"] == "C1" and initial["state"] == "open"
    assert item["starter_code"] == Q01.starter and item["remaining_attempts"] == 10
    assert [c["input"] for c in item["public_cases"]] == [[70, 80], [59, 60, 85], []]
    empty = {"items": [], "next_cursor": None, "effective_grade": None, "latest_action": None}
    assert student.get(HISTORY) == empty
    public = student.post(RUN, {"mode": "public", "source": Q01.starter}, expect=200)
    assert not public["counted"]
    assert [(v["actual"], v["expected"]) for v in public["results"]] == [(2, 2), (1, 2), (0, 0)]
    for values, actual in (([61], 1), ([], 0), ([100] * 100, 100)):
        data = student.post(
            RUN, {"mode": "custom", "source": Q01.starter, "input": values}, expect=200
        )
        assert len(data["results"]) == 1 and data["results"][0]["actual"] == actual
    assert student.get(READ) == initial and student.get(HISTORY) == empty
    first = student.submit()
    assert (first["provisional_score"], first["passed_count"], first["total_count"]) == (60, 3, 5)
    assert first["probe_status"] == "not_run" and first["status"] == "needs_fix"
    assert student.get(READ)["items"][0]["remaining_attempts"] == 9
    review = student.submit(CONFLICT)
    assert (review["provisional_score"], review["status"], review["probe_status"]) == (
        100,
        "review_required",
        "conflict",
    )
    assert "round_id" not in review
    third = student.submit(correct)
    assert (third["provisional_score"], third["status"], third["probe_status"]) == (
        100,
        "passed",
        "clear",
    )
    assert third["round_id"] and student.get(READ)["items"][1]["parent_item_id"] == "I1"
    for record in (first, review, third):
        detail = student.get("/submissions/" + record["submission_id"])
        assert detail == record
        assert record["effective_grade"] is None and not record["decisions"]
        assert len(record["public_results"]) == 3
        assert [v["input"] for v in record["public_results"]] == [[70, 80], [59, 60, 85], []]
        assert not (
            {"owner", "private_evidence", "hidden", "conflict", "cookie_hash"} & set(record)
        )
    history = student.get(HISTORY + "?limit=2")
    assert [r["attempt_no"] for r in history["items"]] == [3, 2]
    assert all("source" not in r and "public_results" not in r for r in history["items"])
    assert history["next_cursor"] == review["submission_id"]
    tail = student.get(HISTORY + "?cursor=" + history["next_cursor"])
    assert tail["items"][0]["attempt_no"] == 1 and tail["next_cursor"] is None
    with student.database() as db:
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        evidence = db.execute(
            "SELECT private_evidence FROM submissions WHERE attempt_no=2"
        ).fetchone()[0]
        assert json.loads(evidence)["conflict"]["input"] == [100]


def test_versions_deadline_and_effective_zero(student):
    first = student.submit(CONFLICT, key="original-click")
    sid = first["submission_id"]
    with student.database() as db:
        db.execute("UPDATE suites SET suite_id='T2' WHERE item_id='I1'")
        # 教师写入走测试夹具，不开放给学生。发布 0 分必须保留。
        db.execute(
            "INSERT INTO decisions VALUES('D1',?,'publish',0,'已复核',4,?)",
            (sid, first["submitted_at"]),
        )
    assert student.submit(CONFLICT, key="original-click") == first
    assert student.submit(CONFLICT, expect=409)["code"] == "SUITE_CHANGED"
    assert student.get(READ)["items"][0]["remaining_attempts"] == 9
    with student.database() as db:
        db.execute("UPDATE policies SET rev=2 WHERE assignment_id='A3'")
    assert student.submit(expect=409, expected_suite_id="T2")["code"] == "POLICY_CHANGED"
    second = student.submit(CONFLICT, expected_suite_id="T2", expected_policy_rev=2)
    assert second["provisional_score"] == 83 and second["total_count"] == 6
    assert second["effective_grade"]["final_score"] == 0
    with student.database() as db:
        db.execute(
            "INSERT INTO decisions VALUES('D2',?,'return',NULL,'请订正',NULL,?)",
            (second["submission_id"], second["submitted_at"]),
        )
        db.execute(
            "UPDATE policies SET opens_at='2000-01-01T00:00:00+08:00', due_at='2000-01-02T00:00:00+08:00'"
        )
    assert student.get(READ)["state"] == "closed"
    assert student.submit(expect=409)["code"] == "CLOSED"
    assert student.submit(CONFLICT, key="original-click") == first
    history = student.get(HISTORY)
    assert history["latest_action"] == "return"
    assert history["effective_grade"]["submission_id"] == sid
    old = student.get("/submissions/" + sid)
    assert old["provisional_score"] == 100 and old["suite_id"] == "T1"
    assert old["effective_grade"]["final_score"] == 0 and len(old["decisions"]) == 1


def test_parallel_same_and_different_clicks(student, correct):
    with student.database() as db:
        db.execute("UPDATE policies SET max_attempts=3")
    with ThreadPoolExecutor(max_workers=6) as pool:
        answers = list(pool.map(lambda _: student.submit(key="same-click-1"), range(10)))
    assert all(r == answers[0] for r in answers)
    assert student.submit(correct, key="same-click-1", expect=409)["code"] == "IDEMPOTENCY_CONFLICT"

    def submit(index):
        return student.http.post(
            "/api/v1" + HISTORY, json=SUBMIT, headers={"Idempotency-Key": f"attempt-{index}"}
        )

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(submit, range(8)))
    assert sorted(r.status_code for r in results) == [201, 201] + [409] * 6
    assert all(r.json()["code"] == "ATTEMPTS_EXHAUSTED" for r in results if r.status_code == 409)
    assert student.get(READ)["items"][0]["remaining_attempts"] == 0
    assert student.submit(key="same-click-1") == answers[0]
    assert student.post(RUN, {"mode": "public", "source": correct}, expect=200)["counted"] is False
    assert [r["attempt_no"] for r in student.get(HISTORY)["items"]] == [3, 2, 1]


def test_rolls_back_on_receipt_failure(student, correct):
    with student.database() as db:
        db.execute("""CREATE TRIGGER interrupt BEFORE INSERT ON receipts
                      BEGIN SELECT RAISE(ABORT,'test-only: interrupted'); END""")
    assert student.submit(correct, expect=500, key="once-only")["code"] == "INTERNAL_ERROR"
    assert not student.get(HISTORY)["items"]
    with student.database() as db:
        assert not db.execute("SELECT 1 FROM learning_rounds").fetchall()
        db.execute("DROP TRIGGER interrupt")
    assert student.submit(correct, key="once-only")["attempt_no"] == 1


def test_strict_requests_and_sanitized_errors(student, caplog):
    caplog.set_level(logging.INFO, logger="edugrade.http")
    for input_ in ([True], [3.14], ["60"], [101], [-1], [None], [0] * 101, None, {}):
        failure = student.post(
            RUN, {"mode": "custom", "input": input_, "source": Q01.starter}, expect=422
        )
        assert failure["field"] == "input"
    for extra in (
        {"student_id": "other"},
        {"who": 0},
        {"final_score": 88},
        {"suite_id": "T1"},
        {"parent_round_id": None},
    ):
        student.submit(expect=422, **extra)
    student.post(RUN, {"mode": "custom", "source": Q01.starter}, expect=422)
    student.post(RUN, {"mode": "public", "source": Q01.starter, "input": [61]}, expect=422)
    student.post(SESSION, {"user_id": "someone"}, expect=422)
    for query in ("?cursor=nope", "?limit=0", "?limit=101", "?cursor=??"):
        student.get(HISTORY + query, expect=422)
    for source in ("", "x" * 3001, "print('synthetic-private')", "def count_pass(scores):"):
        err = student.submit(source, expect=422)
        assert err["code"] == "UNSUPPORTED_SYNTAX" and err["field"] == "source"
        assert "synthetic-private" not in str(err)
    for raw, status in (
        ('{"mode":"public","mode":"custom"}', 400),
        ("[]", 400),
        ('{"x":NaN}', 400),
        ("x" * 65537, 413),
    ):
        r = student.http.post(
            "/api/v1" + RUN, content=raw, headers={"Content-Type": "application/json"}
        )
        student.check(r, status)
    assert student.submit(key="short", expect=422)["field"] == "Idempotency-Key"
    assert student.get(HISTORY)["items"] == []
    assert (
        "synthetic-private" not in caplog.text and student.profile["csrf_token"] not in caplog.text
    )


def test_isolation_csrf_and_cookie_expiry(student, correct):
    original = student.submit(correct)
    sid = original["submission_id"]
    rid = original["round_id"]
    http = student.http
    for headers in (
        {"Origin": "https://elsewhere.invalid"},
        {"Host": "example.invalid"},
        {"X-CSRF-Token": "incorrect"},
    ):
        resp = http.post(
            "/api/v1" + HISTORY, json=SUBMIT, headers={"Idempotency-Key": "bad-request", **headers}
        )
        student.check(resp, 403)
    with httpx.Client(base_url=http.base_url, trust_env=False) as other:
        denied = student.check(other.post("/api/v1" + HISTORY, json=SUBMIT), 401)
        assert denied["code"] == "UNAUTHENTICATED"
        for path in (READ, HISTORY, "/me"):
            assert student.check(other.get("/api/v1" + path), 401)["code"] == "UNAUTHENTICATED"
        profile = student.check(other.post("/api/v1" + SESSION, json={}), 200)
        assert profile["user_id"] != student.profile["user_id"]
        assert student.check(other.get("/api/v1" + HISTORY), 200)["items"] == []
        for path in ("/submissions/" + sid, "/learning-rounds/" + rid, "/items/V1/submissions"):
            student.check(other.get("/api/v1" + path), 404)
        student.check(other.get("/api/v1" + HISTORY + "?cursor=" + sid), 422)
        student.check(
            other.post(
                "/api/v1" + HISTORY,
                json=SUBMIT,
                headers={
                    "X-CSRF-Token": student.profile["csrf_token"],
                    "Idempotency-Key": "new-submit",
                },
            ),
            403,
        )
        student.check(
            other.post(
                "/api/v1/learning-rounds/" + rid + "/explanations",
                json={"round_rev": 1, "text": "test"},
                headers={"X-CSRF-Token": profile["csrf_token"], "Idempotency-Key": "new-submit"},
            ),
            404,
        )
    del http.headers["X-CSRF-Token"]
    student.post(RUN, {"source": correct, "mode": "public"}, expect=403)
    with student.database() as db:
        db.execute("UPDATE students SET expires_at='2000-01-01T00:00:00+08:00'")
    assert student.get(READ, 401)["code"] == "UNAUTHENTICATED"
    new = student.post(SESSION, {}, expect=200)
    assert new["user_id"] != student.profile["user_id"] and student.get(HISTORY)["items"] == []


def test_restart_and_busy_are_recoverable(open_client, app_db):
    with open_client(create_app(student_db=app_db)) as first:
        profile = first.post("/api/v1" + SESSION, json={}).json()
        token = first.cookies["edu_session"]
        headers = {"X-CSRF-Token": profile["csrf_token"], "Idempotency-Key": "restart-1"}
        response = first.post("/api/v1" + HISTORY, json=SUBMIT, headers=headers)
        assert response.status_code == 201
    with open_client(create_app(student_db=app_db)) as second:
        second.cookies.set("edu_session", token)
        with closing(sqlite3.connect(app_db)) as locked:
            locked.execute("BEGIN IMMEDIATE")
            busy = second.post("/api/v1" + HISTORY, json=SUBMIT, headers=headers)
            assert busy.status_code == 503 and busy.json()["retryable"]
            locked.rollback()
        assert (
            second.post("/api/v1" + HISTORY, json=SUBMIT, headers=headers).json() == response.json()
        )
        assert second.get("/api/v1" + READ).json()["items"][0]["remaining_attempts"] == 9
        assert token.encode() not in app_db.read_bytes()
