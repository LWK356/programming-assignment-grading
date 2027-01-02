from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from secrets import token_urlsafe

import pytest
from backend.campus.app import create_app

WANG = "202311012116"


def test_auth_change_and_logout(school):
    a = school.admin
    a.get("auth/me")
    assert a.me["teaching_classes"] == []
    c = school.new()
    c.get("auth/me", 401)
    c.get("admin/users", 401)
    c.login("admin01", token_urlsafe(20), 401)
    person = school.users[WANG]
    c.login(WANG, token_urlsafe(20), 401)
    assert not person["password_set"]
    one, two = school.user(WANG), school.user(WANG)
    new = token_urlsafe(18)
    one.post(
        "auth/change-password", {"old_password": school.credentials[WANG], "new_password": new}
    )
    one.get("auth/me", 401)
    two.get("auth/me", 401)
    two.login(WANG, school.credentials[WANG], 401)
    two.login(WANG, new)
    two.post("auth/logout")
    two.get("auth/me", 401)
    school.now += timedelta(hours=9)
    a.get("auth/me", 401)


def test_credentials_not_exposed_and_legacy_disabled(school):
    a = school.admin
    c = school.new()
    for path in ("v1/practice/session", "teacher/login", "book/result", "book/create"):
        c.post(path, expected=404)
    c.post("new/scan", expected=401)
    a.post("new/scan", expected=403)
    a.get("admin/users", 403, headers={"X-CSRF-Token": "old"})
    a.get("admin/users", 403, headers={"Origin": "http://elsewhere.invalid"})
    p = school.password
    error = a.post(
        "admin/users", {"account": "T10000", "initial_password": p, "server_given": "invalid"}, 422
    )
    payload = str(error) + str(a.get("admin/users")) + str(a.get("admin/audit-logs"))
    assert p not in payload and "password_hash" not in payload and a.me["csrf_token"] not in payload
    response = a.http.patch(
        "/api/admin/users/any",
        content=b'{"rev":1,"rev":2}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 400
    response = a.http.post(
        "/api/admin/users/import",
        content=b" " * 70000,
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 413


def test_role_and_assignment_limits(school):
    a = school.admin
    teacher = school.user("T10001")
    uid = teacher.me["user_id"]
    path = "admin/users/" + uid
    a.patch(path + "/role", {"role": "admin", "rev": teacher.me["rev"]}, 409)
    a.patch("admin/memberships/" + school.mid("T10001"), {"confirm": True})
    changed = a.patch(path + "/role", {"role": "admin", "rev": teacher.me["rev"]})
    teacher.get("auth/me", 401)
    teacher.login("T10001", school.credentials["T10001"])
    assert teacher.me["role"] == "admin" and "archive.read" not in teacher.me["permissions"]
    teacher.patch(path + "/role", {"role": "teacher", "rev": changed["rev"]}, 403)
    primary = "admin/users/" + a.me["user_id"]
    a.patch(primary + "/status", {"rev": 1, "status": "disabled"}, 403)
    teacher.post(primary + "/reset-password", {"rev": 1, "new_password": token_urlsafe(12)}, 403)
    teacher.post(
        "admin/users", {"display_name": "越级", "account": "admin05", "role": "admin"}, 403
    )
    teacher.post(
        "admin/archive-lookups",
        {"user_id": school.users[WANG]["user_id"], "reason": "verified_request", "confirm": True},
        403,
    )
    assert a.get("admin/audit-logs?outcome=denied&action=archive.lookup")["total"] == 1
    teacher.post(
        "admin/students/" + school.users[WANG]["user_id"] + "/transfer-out",
        {"rev": 1, "reason": "school_transfer", "confirm": True},
        403,
    )
    a.patch(path + "/role", {"role": "teacher", "rev": changed["rev"]})
    teacher.get("auth/me", 401)


def test_student_number_profile_and_status(school):
    a = school.admin
    w = school.user(WANG)
    item = w.item()
    sub = w.put(item)
    uid = w.me["user_id"]
    path = "admin/users/" + uid
    acad = "admin/students/" + uid
    mid = school.mid(WANG)
    s = a.patch(
        acad + "/academic-profile",
        {"rev": w.me["rev"], "profile": {"major": "软件工程", "administrative_class": "软件一班"}},
    )
    assert s["profile"]["department"] == "计算机学院" and s["profile"]["major"] == "软件工程"
    assert school.mid(WANG) == mid
    a.patch(path, {"rev": 1, "display_name": "同姓王"}, 409)
    s = a.patch(path, {"rev": s["rev"], "display_name": "王同学"})
    s = a.post(acad + "/renumber", {"rev": s["rev"], "new_account": "00112233"})
    assert s["account"] == "00112233" and s["user_id"] == uid
    w.get("auth/me", 401)
    w.login(WANG, school.credentials[WANG], 401).login("00112233", school.credentials[WANG])
    assert w.get("v1/submissions/" + sub["submission_id"])["item_id"] == item["item_id"]
    assert a.get(path)["profile"]["student_no"] == "00112233"
    a.post("admin/users", {"account": WANG, "role": "student", "display_name": "旧号复用"}, 409)
    s = a.patch(path + "/status", {"rev": s["rev"], "status": "disabled"})
    w.get("auth/me", 401)
    assert s["profile"]["enrollment_status"] == "active"
    assert school.mid("00112233") == mid
    a.patch(path + "/status", {"rev": s["rev"], "status": "active"})
    w.get("auth/me", 401)
    w.login("00112233", school.credentials[WANG])
    assert w.get("v1/submissions/" + sub["submission_id"]) == sub


def test_users_import_and_class_crud(school):
    a = school.admin
    data = {"account": "0000100", "role": "student", "display_name": "叶同学"}
    a.post("admin/users/import", {"items": [data, dict(data, account=WANG)]}, 409)
    assert a.get("admin/users?q=0000100")["total"] == 0
    a.post(
        "admin/users/import", {"items": [data, dict(data, role="teacher", account="T10500")]}, 422
    )
    a.post("admin/users", dict(data, account="T10500"), 422)
    a.post("admin/users", dict(data, role="student", account="000000", extra="bad"), 422)
    result = a.post("admin/users/import", {"items": [data, dict(data, account="0000101")]}, 201)[
        "items"
    ]
    assert len(result) == 2
    assert a.get("admin/users?q=00001&page_size=1&page=2")["total"] == 2
    assert a.get("admin/users?class_id=K1&role=student")["total"] == 2
    course = a.get("admin/courses")["items"][0]
    body = {
        "course_id": course["course_id"],
        "term": "2026 秋季",
        "class_code": "03",
        "label": "三班",
    }
    k = a.post("admin/classes", body, 201)
    a.post("admin/classes", body, 409)
    base = "admin/classes/" + k["class_id"]
    a.patch(base, {"label": "Python 三班", "rev": 1})
    a.patch(base, {"label": "再次修改", "rev": 1}, 409)
    target = {"user_id": result[0]["user_id"], "kind": "student"}
    a.post(base + "/members", dict(target, kind="teacher"), 409)
    a.post(base + "/members", target, 201)
    a.post(base + "/members", target, 409)
    a.patch(base, {"rev": 2, "status": "archived"})
    a.post(base + "/members", {"kind": "student", "user_id": result[1]["user_id"]}, 409)
    assert a.get("admin/audit-logs?action=class.")["total"] == 3
    event = a.get("admin/audit-logs?action=class.create")["items"][0]
    assert a.get("admin/audit-logs/" + event["event_id"]) == event
    assert a.get("admin/model/status")["state"] == "not_configured"
    assert a.get("admin/model/metrics")["attempts"] == 0


def test_login_cookie_and_same_tab(school):
    w = school.user(WANG)
    token = w.me["csrf_token"]
    w.login("admin01", school.password)
    w.get("auth/me", 401, headers={"X-CSRF-Token": token})
    w.get("admin/users", 403, headers={"X-CSRF-Token": token})
    w.get("v1/me/archive", 403)
    assert not any("token" in cookie.value for cookie in w.http.cookies.jar)
    assert all(cookie.has_nonstandard_attr("HttpOnly") for cookie in w.http.cookies.jar)
    w.http.headers.pop("X-CSRF-Token")
    w.get("auth/me")
    w.get("admin/users", 403)


def test_reopen(school, open_client):
    st = school.user(WANG)
    sub = st.put(st.item())
    app = create_app(school.root, clock=lambda: school.now)
    with open_client(app) as c:
        r = c.post("/api/auth/login", json={"account": WANG, "password": school.credentials[WANG]})
        assert r.status_code == 200
        assert r.json()["user_id"] == st.me["user_id"]
        r = c.get(
            "/api/v1/submissions/" + sub["submission_id"],
            headers={"X-CSRF-Token": r.json()["csrf_token"]},
        )
        assert r.status_code == 200 and r.json() == sub and "attempt_no" not in r.json()
    with app.state.student.connection() as (db, _):
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("SELECT count(*) FROM users").fetchone()[0] == 6


def test_login_rate(school):
    c = school.new()
    for _ in range(10):
        c.login("0000000", token_urlsafe(12), 401)
    c.login("0000000", token_urlsafe(12), 429)


def test_other_database_not_reused(tmp_path):
    import sqlite3
    from contextlib import closing

    path = tmp_path / "campus.sqlite3"
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE unrelated (id INTEGER PRIMARY KEY)")
    old = path.read_bytes()
    with pytest.raises(ValueError):
        create_app(tmp_path, initial_password=token_urlsafe(12))
    assert old == path.read_bytes()


def test_concurrent_status(school):
    st = school.user(WANG)
    url = "/api/admin/users/" + st.me["user_id"] + "/status"

    def change(_):
        return school.admin.http.patch(
            url, json={"status": "disabled", "rev": st.me["rev"]}
        ).status_code

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(change, range(2))) == [200, 409]
    st.get("auth/me", 401)
