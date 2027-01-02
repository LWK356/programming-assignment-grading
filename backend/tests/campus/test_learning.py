from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

WANG = "202311012116"
LI = "202311012117"
CHEN = "T10001"
LEE = "T10002"


def act(client, path, data, expected=201):
    return client.post("v1/" + path, data, expected, headers={"Idempotency-Key": uuid4().hex})


def test_ask_review_and_variant(school):
    w, t, other = [school.user(a) for a in (WANG, CHEN, LEE)]
    i = w.item()
    res = w.post(
        "v1/items/" + i["item_id"] + "/runs", {"source": i["starter_code"], "mode": "public"}
    )
    assert not res["counted"]
    sub = w.put(i)
    sid = sub["submission_id"]
    path = "submissions/" + sid
    assert act(w, path + "/hints", {"level": 1})["source"] == "rules"
    ask = act(w, path + "/help-requests", {"text": "怎样判断边界？"})
    assert len(w.get("v1/" + path + "/support")["hints"]) == 1
    t.get("teacher/follow-up?class_id=K2", 404)
    pending = t.get("teacher/follow-up?class_id=K1")
    assert pending["questions"][0]["help_id"] == ask["help_id"]
    reply = {
        "confirm": True,
        "help_id": ask["help_id"],
        "submission_id": sid,
        "text": "看题干中的不低于。",
    }
    other.post("teacher/reply", reply, 404)
    t.post("teacher/reply", reply)
    t.post("teacher/reply", reply, 409)
    decision = w.get("v1/me/inbox")["items"][0]
    assert decision["comment"] == reply["text"]
    w.post("v1/me/inbox/" + decision["decision_id"] + "/read")
    assert w.get("v1/me/inbox")["unread"] == 0
    new = w.put(i, i["starter_code"].replace("> 60", ">= 60"))
    rid = "learning-rounds/" + new["round_id"]
    task = w.get("v1/" + rid)
    assert task["old_submission_id"] == sid
    assert task["variant_item_id"] != i["item_id"]
    response = act(
        w,
        rid + "/attempts",
        {
            "round_rev": task["rev"],
            "kind": "peek",
            "challenge_id": task["challenge"]["challenge_id"],
        },
    )
    exp = act(w, rid + "/explanations", {"round_rev": response["round_rev"], "text": "60 应通过"})
    queue = t.get("teacher/follow-up?class_id=K1")["explanations"]
    assert queue[0]["explanation_id"] == exp["explanation_id"]
    review = {
        "confirm": True,
        "submission_id": new["submission_id"],
        "explanation_id": exp["explanation_id"],
        "review_rev": 0,
        "action": "confirm",
    }
    other.post("teacher/review-explanation", review, 404)
    t.post("teacher/review-explanation", review)
    t.post("teacher/review-explanation", review, 409)
    variant = w.item(idx=1)
    assert variant["parent_item_id"] == i["item_id"]
    assert (
        w.put(
            variant,
            variant["starter_code"].replace("> 99", ">= 99"),
            parent_round_id=new["round_id"],
        )["status"]
        == "passed"
    )
    aid = t.get("teacher/classes/K1/assignments")["items"][0]["assignment_id"]
    progress = w.get("v1/assignments/" + aid + "/progress")["items"][0]
    assert progress["variant"] == "passed" and progress["explanation_state"] == "confirmed"
    assert t.get("teacher/classes/K1/assignments")["items"][0]["submissions"] == 2


def test_distinct_assignment_items_and_multi_item(school):
    w, t = [school.user(a) for a in (WANG, CHEN)]
    old = w.item()
    sub = w.put(old)
    act(w, "submissions/" + sub["submission_id"] + "/help-requests", {"text": "上周的疑问"})
    t.post(
        "teacher/classes/K1/assignments",
        {"template": "A3", "title": "第二周", "confirm": True},
        201,
    )
    nxt = w.item()
    assert nxt["item_id"] != old["item_id"] and nxt["code"] == old["code"]
    assert w.put(nxt)["item_id"] == nxt["item_id"]
    assert (
        t.get("teacher/follow-up?class_id=K1")["questions"][0]["submission_id"]
        == sub["submission_id"]
    )
    t.post(
        "teacher/classes/K1/assignments",
        {"template": "A4", "title": "第三周", "confirm": True},
        201,
    )
    items = [w.item(idx=i) for i in (0, 1)]
    assert [it["code"] for it in items] == ["Q02", "Q03"]
    assert w.put(items[0], items[0]["starter_code"].replace("+= 1", "+= x"))["status"] == "passed"
    assert w.put(items[1], items[1]["starter_code"].replace("!= 0", "== 0"))["status"] == "passed"
    assert len(t.post("book/list")["books"]) == 4


def test_school_exit_filters_one_student_from_mixed_book(school):
    w, li, t = [school.user(a) for a in (WANG, LI, CHEN)]
    w.put(w.item())
    li.put(li.item())
    book = t.post("book/list")["books"][0]["id"]
    b = t.post("book/get", {"book": book})
    sids = list(b["students"])
    assert len(sids) == 2
    for n, sid in enumerate(sids):
        b = t.post(
            "book/save",
            {
                "book": book,
                "rev": b["rev"],
                "sid": sid,
                "score": 80 + n,
                "comment": "教师评语" + str(n),
            },
        )["book"]
    batch = {"book": book, "rev": b["rev"], "ids": sids, "confirm": True}
    b = t.post("book/release", batch)["book"]
    assert w.get("v1/me/archive")["items"][0]["score"] == 80
    assert li.get("v1/me/archive")["items"][0]["score"] == 81
    school.admin.post(
        "admin/students/" + w.me["user_id"] + "/transfer-out",
        {"confirm": True, "rev": w.me["rev"], "reason": "school_transfer"},
    )
    result = t.post("book/get", {"book": book})
    assert sids[0] not in str(result) and "教师评语0" not in str(result)
    assert list(result["students"]) == sids[1:]
    assert t.post("book/list")["books"][0]["n"] == 1
    assert "教师评语0" not in t.post("book/csv", {"book": book})["csv"]
    t.post("book/release", dict(batch, rev=b["rev"]), 404)
    assert result["published"][sids[1]]["version"] == 1
    assert "version" not in li.get("v1/me/archive")["items"][0]


def test_retry_and_old_tab(school):
    w = school.user(WANG)
    item = w.item()
    key = uuid4().hex
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: w.put(item, key=key), range(2)))
    assert results[0] == results[1]
    w.put(item, item["starter_code"].replace("> 60", ">= 60"), 409, key)
    assert len(w.get("v1/items/" + item["item_id"] + "/submissions")["items"]) == 1
    w.put(item, expected=409, expected_policy_rev=99)
    w.put(item, expected=409, expected_suite_id="T2")
    w.put(item, "print('out of scope')", 422)
    assert len(w.get("v1/items/" + item["item_id"] + "/submissions")["items"]) == 1
    a = school.admin
    a.patch("admin/classes/K1", {"rev": 1, "status": "archived"})
    w.put(item, key=key, expected=404)
    assert w.get("v1/courses")["items"] == []
