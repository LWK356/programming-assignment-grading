"""课堂提示只依赖公开例子。问答、学习自述按学生和原稿版本隔离。"""

from concurrent.futures import ThreadPoolExecutor

import pytest
from backend.student.catalog import ITEMS

INBOX = "/me/inbox"
QUEUE = "/api/teacher/follow-up"
REPLY = "/api/teacher/reply"
REVIEW = "/api/teacher/review-explanation"


def path(record, tail="support"):
    return "/submissions/" + record["submission_id"] + "/" + tail


def queue(t):
    return t.get(QUEUE).raise_for_status().json()


def question(s, sub, text="为什么边界值没有算进去？", **kw):
    return s.post(path(sub, "help-requests"), {"text": text}, **kw)


def answer(t, q, text="请单独追踪等于边界的情况。", status=200, **kw):
    fields = {
        "help_id": q["help_id"],
        "submission_id": q["submission_id"],
        "confirm": True,
        "text": text,
    }
    res = t.post(REPLY, json={**fields, **kw})
    assert res.status_code == status
    return res.json()


def review(t, entry, action="confirm", status=200, **kw):
    keys = ("explanation_id", "submission_id", "review_rev")
    payload = dict({key: entry[key] for key in keys}, action=action, confirm=True)
    res = t.post(REVIEW, json={**payload, **kw})
    assert res.status_code == status
    return res.json()


@pytest.mark.parametrize(("item", "line"), [("I1", 4), ("I2", 5), ("I3", 4)])
def test_sequential_hints_from_public_results_only(room_clients, item, line):
    with room_clients() as (s, other, t):
        sub = s.submit(item=item)
        support = path(sub)
        hints = path(sub, "hints")
        assert s.get(support) == {"hints": [], "requests": [], "current": True, "open": True}
        assert s.post(hints, {"level": 2}, 409)["code"] == "HINT_LOCKED"
        other.get(support, 404)
        other.post(hints, {"level": 1}, 404)
        s.post(hints, {"level": True}, 422)
        s.post(hints, {"level": 1, "source": "mock"}, 422)
        for level in [1, 2, 3]:
            h = s.post(hints, {"level": level}, key=f"level-0{level}")
            assert h == s.post(hints, {"level": level})
            assert h["source"] == "rules" and h["level"] == level and len(h["text"]) <= 60
            assert "input" not in h and "private_evidence" not in h
            if level < 3:
                assert "line" not in h
            else:
                assert h["line"] == line
                if item == "I3":
                    # [1,2] 偶然计数相同。第二组先读到 2 时，错误分支跳过了它。
                    assert h["public_case_id"] == "P02" and "读到 2 时" in h["text"]
                assert h["public_case_id"] in {
                    row["case_id"] for row in sub["public_results"] if not row["passed"]
                }
        assert len(s.get(support)["hints"]) == 3
        assert len(s.get("/items/" + item + "/submissions")["items"]) == 1
        assert not queue(t)["questions"]


def test_hidden_evidence_never_used_to_offer_location_and_no_variant_hint(room_clients, correct):
    with room_clients() as (s, _, t):
        result = s.submit("# 说明\n\n" + ITEMS["I1"].starter)
        for level in range(1, 4):
            last = s.post(path(result, "hints"), {"level": level})
        assert last["line"] == 6
        old = s.submit(ITEMS["I1"].starter.replace("> 60", "% 100 >= 60"))
        assert old["status"] == "review_required"
        for level in range(1, 4):
            hint = s.post(path(old, "hints"), {"level": level})
            assert "100" not in hint["text"] and "line" not in hint and "public_case_id" not in hint
        current = s.submit(correct)
        assert s.post(path(old, "hints"), {"level": 1}, 409)["code"] == "SUBMISSION_STALE"
        assert not s.get(path(old))["current"]
        a = s.get("/assignments/A3")
        assert [itm["hint_limit"] for itm in a["items"]] == [3, 0]
        assert [itm["ask_enabled"] for itm in a["items"]] == [True, False]
        v = s.submit(item="V1", parent_round_id=current["round_id"])
        s.get(path(v), 404)
        question(s, v, expect=404)
        s.post(path(v, "hints"), {"level": 1}, 404)
        with s.database() as db:
            db.execute(
                "UPDATE policies SET opens_at='2000-01-01',due_at='2000-01-02' WHERE assignment_id='A3'"
            )
        question(s, current, expect=409)
        assert not s.get(path(current))["open"]


def test_teacher_replies_without_grade_replay_and_cross_session(room_clients):
    with room_clients() as (s, other, t):
        a = s.submit()
        assert s.http.get(QUEUE).status_code == 403
        assert s.http.post(REPLY, json={}).status_code == 403
        other.get(path(a), 404)
        question(other, a, expect=404)
        question(s, a, " " * 3, expect=422)
        question(s, a, "a" * 121, expect=422)
        q = question(s, a, key="ask-just-once")
        assert q == question(s, a, key="ask-just-once")
        assert question(s, a, expect=409)["code"] == "HELP_OPEN"
        (todo,) = queue(t)["questions"]
        assert todo["help_id"] == q["help_id"] and todo["source"] == a["source"]
        assert todo["sid"] == a["review_code"] and todo["suite_id"] == "T1"
        answer(t, q, confirm=False, status=400)
        answer(t, q, submission_id="wrong", status=409)
        answer(t, q, text=" ", status=400)
        answer(t, q, text="请比较两次计数。")
        answer(t, q, status=409)
        assert queue(t)["questions"] == []
        assert not other.get(INBOX)["items"]
        msg = s.get(INBOX)
        (answer_row,) = msg["items"]
        assert msg["unread"] == 1 and answer_row["question"] == q["text"]
        assert answer_row["comment"] == "请比较两次计数。" and "final_score" not in answer_row
        assert not s.get("/items/I1/submissions")["effective_grade"]
        receipt = INBOX + "/" + q["help_id"] + "/read"
        other.post(receipt, {}, 404)
        s.post(receipt, {}, 200)
        assert s.get(INBOX)["unread"] == 0
        assert s.get(path(a))["requests"][0]["reply"] == answer_row["comment"]
        again = question(s, a, text="还有一个问题。")
        assert again["help_id"] != q["help_id"]


def test_older_question_cannot_be_answered_after_new_submission(room_clients, correct):
    with room_clients() as (s, other, t):
        a = s.submit()
        q = question(s, a)
        b = other.submit()
        q2 = question(other, b)
        s.submit(correct)
        assert [r["help_id"] for r in queue(t)["questions"]] == [q2["help_id"]]
        answer(t, q, status=409)
        old = s.get(path(a))
        assert old["requests"][0]["state"] == "superseded"
        assert question(s, a, expect=409)["code"] == "SUBMISSION_STALE"
        answer(t, q2)
        assert not s.get(INBOX)["items"]


def test_parallel_duplicate_questions_and_no_double_delivery(room_clients):
    with room_clients() as (s, _, t):
        a = s.submit()
        with ThreadPoolExecutor(max_workers=4) as pool:
            qs = list(pool.map(lambda _: question(s, a, key="single-click"), range(4)))
            out = list(
                pool.map(
                    lambda q: (
                        t.post(
                            REPLY,
                            json={
                                "help_id": q["help_id"],
                                "submission_id": a["submission_id"],
                                "text": "观察最小反例。",
                                "confirm": True,
                            },
                        ).status_code
                    ),
                    qs,
                )
            )
        assert sorted(out) == [200, 409, 409, 409]
        assert len(s.get(INBOX)["items"]) == 1


def test_explanation_review_follows_latest_revision_without_changing_scores(room_clients, correct):
    with room_clients() as (s, other, t):
        wrong = s.submit()
        a = s.submit(correct)
        url = "/learning-rounds/" + a["round_id"]

        def explain(text):
            return s.post(url + "/explanations", {"text": text, "round_rev": s.get(url)["rev"]})

        explain("需要包含临界值。")
        (one,) = queue(t)["explanations"]
        assert (
            not one["from_starter"]
            and one["old_source"] == wrong["source"]
            and one["source"] == correct
        )
        assert s.http.post(REVIEW, json={}).status_code == 403
        other.get(url, 404)
        review(t, one, action="revoke", status=409)
        review(t, one, confirm=False, status=400)
        review(t, one, submission_id=wrong["submission_id"], status=409)
        assert review(t, one)["state"] == "confirmed"
        review(t, one, status=409)
        assert s.get(url)["progress"]["explanation_state"] == "confirmed"
        (updated,) = queue(t)["explanations"]
        assert review(t, updated, "revoke")["state"] == "revoked"
        assert s.get(url)["progress"]["explanation_state"] == "revoked"
        (revoked,) = queue(t)["explanations"]
        two = explain("不低于及格线，也包含正好等于及格线的情况。")
        review(t, revoked, status=409)
        (entry,) = queue(t)["explanations"]
        assert entry["explanation_id"] == two["explanation_id"] and entry["state"] == "pending"
        assert s.get("/items/I1/submissions")["effective_grade"] is None
        assert s.get("/submissions/" + a["submission_id"])["provisional_score"] == 100
        s.submit(correct)
        review(t, entry, status=409)
        assert not queue(t)["explanations"]
        with s.database() as db:
            assert db.execute("SELECT count(*) FROM room_reviews").fetchone()[0] == 2


def test_condition_can_enter_unexpectedly(room_clients):
    with room_clients() as (student, _, _):
        case = student.submit(ITEMS["I1"].starter.replace("> 60", ">= 0"))
        for level in [1, 2, 3]:
            result = student.post(path(case, "hints"), {"level": level})
        assert result["line"] == 4
        assert "读到 59 时" in result["text"] and "条件成立" in result["text"]


def test_grade_and_reply_for_different_items_do_not_mix(room_clients):
    with room_clients() as (student, other, t):
        q1 = student.submit()
        q2 = student.submit(item="I2")
        assert q1["review_code"] == q2["review_code"]
        asked = question(student, q2)
        answer(t, asked)
        group = t.post("/api/book/list", json={}).json()["books"]
        book_id = next(b["id"] for b in group if b["title"].startswith("Q01"))
        t.post(
            "/api/book/publish",
            json={
                "book": book_id,
                "rev": 1,
                "sid": q1["review_code"],
                "score": 0,
                "comment": "仍需订正",
                "confirm": True,
            },
        ).raise_for_status()
        inbox = student.get(INBOX)
        assert inbox["unread"] == 2
        items = {i["item_id"]: i for i in inbox["items"]}
        assert items["I1"]["final_score"] == 0 and "question" not in items["I1"]
        assert "final_score" not in items["I2"] and items["I2"]["question"] == asked["text"]
        assert student.get("/items/I2/submissions")["effective_grade"] is None
        assert not other.get(INBOX)["items"]
        student.post(INBOX + "/" + items["I1"]["decision_id"] + "/read", {}, 200)
        assert student.get(INBOX)["unread"] == 1
