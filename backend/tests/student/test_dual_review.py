"""用合成数据回放双端复核中实际出现的问题，不访问用户的课堂库。"""

from contextlib import ExitStack

import httpx
import pytest
from backend.app import create_app
from backend.classroom.access import Classroom
from backend.student.catalog import ITEMS
from backend.student.evaluator import grade
from test_classroom import books, change, get


@pytest.mark.parametrize(
    "item,old,new,own",
    [
        ("I1", "> 60", ">= 60", [60]),
        ("I2", "+= 1", "+= x", [7]),
        ("I3", "!= 0", "== 0", [0, 2]),
    ],
)
def test_replaying_a_supplied_example_is_not_new_evidence(room_clients, item, old, new, own):
    with room_clients() as (s, _, _teacher):
        code = ITEMS[item].starter
        s.submit(code, item=item)
        good = s.submit(code.replace(old, new), item=item)
        path = "/learning-rounds/" + good["round_id"]
        first = s.get(path)["challenge"]
        peek = s.post(
            path + "/attempts",
            {"kind": "peek", "round_rev": 1, "challenge_id": first["challenge_id"]},
        )
        challenge = peek["next_challenge"]
        result = s.post(
            path + "/attempts",
            {
                "kind": "predict",
                "round_rev": 2,
                "challenge_id": challenge["challenge_id"],
                "pick": ITEMS[item].reference(challenge["input"]),
            },
        )
        assert result["attempt"]["verdict"] == "pass"
        supplied = [
            first["input"],
            challenge["input"],
            challenge["input"][::-1],
            list(ITEMS[item].public[1])[::-1],
        ]
        for rev, values in enumerate(supplied + [own, own], 3):
            record = s.post(
                path + "/attempts", {"kind": "example", "input": values, "round_rev": rev}
            )
            if rev < 7:
                assert record["attempt"]["verdict"] == "copied"
                assert record["progress"]["predict_example"] == "attempted"
            else:
                assert record["attempt"]["verdict"] == "pass"
                assert record["progress"]["predict_example"] == "passed"
        assert s.get(path)["progress"]["predict_example"] == "passed"


def test_invalid_new_submission_does_not_consume_an_attempt(room_clients, correct):
    with room_clients() as (s, _, t):
        for raw in [
            correct.replace("    n = 0", "\tn = 0"),
            correct.replace(" n ", " __number ").replace("return n", "return __number"),
            correct.replace("for s in", "for input in").replace("if s ", "if input "),
            correct.replace("for s in", "for _eg_s in").replace("if s ", "if _eg_s "),
        ]:
            trial = s.post("/items/I1/runs", {"mode": "public", "source": raw}, 422)
            assert trial["code"] == "UNSUPPORTED_SYNTAX"
            assert s.submit(raw, expect=422)["code"] == trial["code"]
            # 老记录仍能读回当时的受限解释结果，不能通过 API 要求按旧规则提交。
            assert grade(ITEMS["I1"], "T1", raw, historical=True)[0]["status"] == "passed"
        assert not books(t)
        tabs = "# 说明\n" + correct.replace("    ", "\t")
        good = s.submit(tabs)
        assert good["attempt_no"] == 1 and good["source"] == tabs
        b = get(t)
        checked = change(
            t,
            b,
            "scan",
            task=b["task"],
            students=b["students"],
            tools=["output"],
            probes=[],
            confirmed=True,
        )
        assert checked["report"]["rows"][0]["status"] == "clear"


def test_regrade_keeps_the_reviewed_roster_closed(room_clients, correct):
    with room_clients() as (s, _, t):
        a = s.submit()
        original = get(t)
        scanned = change(
            t,
            original,
            "scan",
            task=original["task"],
            students=original["students"],
            tools=["output"],
            probes=[],
            confirmed=True,
        )
        marked = change(
            t, scanned, "publish", sid=a["review_code"], score=61, comment="已复核", confirm=True
        )
        new = change(t, marked, "grade", trusted=True)
        assert new["report"] is None and new["practice"]["frozen"]
        s.submit(correct)
        assert [item["n"] for item in books(t)] == [1, 1]
        assert get(t, original["id"]) == new
        assert s.get("/me/inbox")["items"][0]["final_score"] == 61


def test_same_browser_keeps_both_classrooms_across_ports_and_restarts(tmp_path, open_client):
    def open_site(stack, subdir):
        room = Classroom()
        app = create_app(data_dir=tmp_path / subdir, classroom=room)
        c = stack.enter_context(open_client(app))
        return str(c.base_url).rstrip("/"), room.code

    with httpx.Client(trust_env=False, timeout=20) as browser:

        def enter(url, password):
            profile = (
                browser.post(url + "/api/v1/practice/session", json={}).raise_for_status().json()
            )
            teacher = url.replace("127.0.0.1", "localhost")
            browser.post(teacher + "/api/teacher/login", json={"code": password}).raise_for_status()
            return profile["user_id"], teacher

        with ExitStack() as stack:
            one, pass_a = open_site(stack, "one")
            two, pass_b = open_site(stack, "two")
            first, a = enter(one, pass_a)
            second, b = enter(two, pass_b)
            assert first != second
            for url, owner, staff in ((one, first, a), (two, second, b)):
                assert browser.get(url + "/api/v1/me").json()["user_id"] == owner
                assert browser.post(staff + "/api/book/list", json={}).status_code == 200
                assert browser.post(url + "/api/book/list", json={}).status_code == 403
        with ExitStack() as stack:
            for folder, owner in (("two", second), ("one", first)):
                url, password = open_site(stack, folder)
                staff = url.replace("127.0.0.1", "localhost")
                assert browser.post(staff + "/api/book/list", json={}).status_code == 403
                assert browser.get(url + "/api/v1/me").json()["user_id"] == owner
                assert enter(url, password)[0] == owner


def test_old_tab_cannot_mix_the_next_profiles_data(room_clients):
    with room_clients() as (old, current, _teacher):
        original = old.submit()
        other = current.submit()
        path = "/api/v1"
        held = old.profile["csrf_token"]
        assert held != current.profile["csrf_token"]
        for suffix in [
            "/me",
            "/me/inbox",
            "/items/I1/submissions",
            "/submissions/" + other["submission_id"],
        ]:
            response = current.http.get(path + suffix, headers={"X-CSRF-Token": held})
            assert response.status_code == 401
            assert response.json()["code"] == "UNAUTHENTICATED"
            assert other["submission_id"] not in response.text and held not in response.text
        assert (
            current.get("/items/I1/submissions")["items"][0]["submission_id"]
            == other["submission_id"]
        )
        assert (
            old.get("/items/I1/submissions")["items"][0]["submission_id"]
            == original["submission_id"]
        )
        del current.http.headers["X-CSRF-Token"]
        assert current.get("/me")["user_id"] == current.profile["user_id"]


def test_openapi_distinguishes_both_sites(tmp_path):
    paths = create_app(data_dir=tmp_path, classroom=Classroom()).openapi()["paths"]
    assert not paths["/api/teacher/login"]["post"].get("security")
    assert not paths["/api/v1/practice/session"]["post"].get("security")
    for key, methods in paths.items():
        if key in ("/api/teacher/login", "/api/v1/practice/session"):
            continue
        scheme = "APIKeyCookie" if key.startswith("/api/v1/") else "TeacherCookie"
        for op in methods.values():
            assert op["security"] == [{scheme: []}]
    standalone = create_app(data_dir=tmp_path / "standalone").openapi()["paths"]
    assert "/api/teacher/login" not in standalone
    assert not standalone["/api/book/get"]["post"].get("security")
