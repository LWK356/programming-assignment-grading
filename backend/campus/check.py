"""在空闲回环端口、临时账号库内真实请求所有已公开的接口。可导出脱敏交接材料。"""

import argparse
import json
import re
import secrets
import tempfile
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

import httpx

from ..books.store import sample
from ..selfcheck import temporary_server
from .app import create_app


def clean(value):
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key == "token":
                result[key] = "DEMO_REPORT_NOT_VALID"
            elif key == "csrf_token":
                result[key] = "DEMO_CSRF_NOT_VALID"
            elif key in {"password", "new_password", "initial_password", "old_password"}:
                result[key] = "DEMO_INPUT_ONLY"
            elif key == "request_id":
                result[key] = "DEMO_REQUEST"
            else:
                result[key] = clean(item)
        return result
    if isinstance(value, list):
        return [clean(item) for item in value]
    return value


def exercise():
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="edugrade-campus-")))
        pw = secrets.token_urlsafe(20)
        second = secrets.token_urlsafe(20)
        app = create_app(root, initial_password=pw)
        port = stack.enter_context(temporary_server(app))

        def client():
            return stack.enter_context(
                httpx.Client(base_url=f"http://127.0.0.1:{port}/api/", trust_env=False, timeout=30)
            )

        admin, student, teacher, other = client(), client(), client(), client()
        spec = json.loads(json.dumps(app.openapi()))
        spec["components"]["securitySchemes"]["APIKeyCookie"]["name"] = "edu_campus_DEMO"
        examples = {}
        covered = set()
        operations = {
            (method.upper(), path): op
            for path, methods in spec["paths"].items()
            for method, op in methods.items()
        }

        def call(c, path, body=None, *, method=None, name=None, error=None):
            method = method or ("POST" if body is not None else "GET")
            template = next(
                (
                    p
                    for m, p in operations
                    if m == method
                    and re.fullmatch(
                        re.sub(r"\{[^}]+\}", r"[^/]+", p), "/api/" + path.partition("?")[0]
                    )
                ),
                None,
            )
            if not template:
                raise RuntimeError(f"缺少接口定义 {method} {path}")
            op = operations[method, template]
            summary = op["summary"]
            alias = name or summary.split(" ")[0]
            headers = {}
            if any(x["name"] == "Idempotency-Key" for x in op.get("parameters", [])):
                headers["Idempotency-Key"] = uuid4().hex
            resp = c.request(method, path, json=body, headers=headers)
            expected = error or (201 if "201" in op["responses"] else 200)
            if resp.status_code != expected:
                raise RuntimeError(
                    f"{alias} 应为 {expected}，实际 {resp.status_code}，请核对 {template}"
                )
            obj = resp.json()
            if not error:
                covered.add((method, template))
            if name not in ("skip",) and alias not in examples:
                examples[alias] = clean(
                    {
                        "method": method,
                        "path": template,
                        "url": "/api/" + path,
                        "summary": summary,
                        "request": body,
                        "status": resp.status_code,
                        "response": obj,
                    }
                )
            if path == "auth/login" and not error:
                c.headers["X-CSRF-Token"] = obj["csrf_token"]
            return obj

        def patch(path, body):
            return call(admin, path, body, method="PATCH")

        def login(c, user, password, name=None):
            return call(c, "auth/login", {"account": user, "password": password}, name=name)

        def require(condition):
            if not condition:
                raise RuntimeError("联调结果与权限或业务预期不一致。")

        call(other, "auth/me", name="ERR-401", error=401)
        login(admin, "admin01", pw)
        call(admin, "auth/me")
        users = call(admin, "admin/users")["items"]
        people = {p["account"]: p for p in users}

        def reset(account):
            user = people[account]
            value = secrets.token_urlsafe(20)
            people[account] = call(
                admin,
                "admin/users/" + user["user_id"] + "/reset-password",
                {"rev": user["rev"], "new_password": value},
            )
            return value

        w = "202311012116"
        t = "T10001"
        wpass = reset(w)
        tpass = reset(t)
        wp = login(student, w, wpass, "ME-STUDENT")
        login(teacher, t, tpass, "ME-TEACHER")
        call(student, "admin/users", name="ERR-403", error=403)
        call(teacher, "teacher/classes/K2/members", name="ERR-404", error=404)
        call(admin, "admin/users", {"account": "校验不通过"}, name="ERR-422", error=422)
        call(admin, "admin/courses")
        call(admin, "admin/classes")
        group = call(
            admin,
            "admin/classes",
            {"course_id": "C1", "term": "2026 秋季", "class_code": "03", "label": "Python 三班"},
        )
        patch("admin/classes/" + group["class_id"], {"rev": 1, "label": "Python 三班 · 实验"})
        call(
            admin,
            "admin/classes/" + group["class_id"],
            {"rev": 1, "label": "旧版"},
            method="PATCH",
            name="ERR-409",
            error=409,
        )
        temp = call(
            admin, "admin/users", {"account": "T10005", "display_name": "周老师", "role": "teacher"}
        )
        u = "admin/users/" + temp["user_id"]
        call(admin, u)
        patch(u, {"rev": 1, "display_name": "周老师（代课）"})
        patch(u + "/status", {"rev": 2, "status": "disabled"})
        patch(u + "/role", {"rev": 3, "role": "admin"})
        new = call(
            admin,
            "admin/users/import",
            {
                "items": [
                    {"account": "0001235", "role": "student", "display_name": "叶同学"},
                    {"account": "0001236", "role": "student", "display_name": "林同学"},
                ]
            },
        )["items"][0]
        s = "admin/students/" + new["user_id"]
        patch(
            s + "/academic-profile",
            {
                "rev": 1,
                "profile": {
                    "department": "计算机学院",
                    "major": "软件工程",
                    "grade": "2023",
                    "administrative_class": "软件一班",
                },
            },
        )
        call(admin, s + "/renumber", {"rev": 2, "new_account": "0001237"})
        join = call(
            admin, "admin/classes/K1/members", {"user_id": new["user_id"], "kind": "student"}
        )
        duplicate = call(
            admin,
            "admin/classes/K2/members",
            {"user_id": new["user_id"], "kind": "student"},
            name="ERR-COURSE-TERM",
            error=409,
        )
        require(duplicate["code"] == "COURSE_TERM_CONFLICT")
        candidates = call(admin, "admin/users?role=student&available_for=K2", name="ADM-ELIGIBLE")
        require(new["user_id"] not in {x["user_id"] for x in candidates["items"]})
        call(admin, "admin/classes/K1/members", name="MEMBERS-AFTER-ADD")
        call(admin, "admin/memberships/" + join["membership_id"], {"confirm": True}, method="PATCH")
        members = call(admin, "admin/classes/K1/members")["items"]
        m = next(r for r in members if r["user_id"] == wp["user_id"])

        call(student, "v1/courses", name="STU-04")
        a = call(student, "v1/courses/C1/assignments?class_id=K1", name="STU-05")["items"][0]
        aid = a["assignment_id"]
        i = call(student, "v1/assignments/" + aid, name="STU-06")["items"][0]
        route = "v1/items/" + i["item_id"]
        call(
            student, route + "/runs", {"mode": "public", "source": i["starter_code"]}, name="STU-07"
        )
        payload = {"source": i["starter_code"], "expected_suite_id": "T1", "expected_policy_rev": 1}
        sub = call(student, route + "/submissions", payload, name="STU-08")
        subpath = "v1/submissions/" + sub["submission_id"]
        call(student, subpath, name="STU-10")
        call(student, subpath + "/hints", {"level": 1}, name="STU-HINT")
        q = call(
            student, subpath + "/help-requests", {"text": "为什么边界处会少计？"}, name="STU-ASK"
        )
        call(teacher, "teacher/follow-up?class_id=K1", name="T-QUEUE")
        call(
            teacher,
            "teacher/reply",
            {
                "submission_id": sub["submission_id"],
                "help_id": q["help_id"],
                "text": "试试输入只有一个及格分数的情况。",
                "confirm": True,
            },
            name="T-REPLY",
        )
        call(student, subpath + "/support", name="STU-SUPPORT")
        fixed = call(
            student,
            route + "/submissions",
            dict(payload, source=i["starter_code"].replace("> 60", ">= 60")),
            name="STU-FIX",
        )
        call(student, route + "/submissions", name="STU-09")
        rpath = "v1/learning-rounds/" + fixed["round_id"]
        learning = call(student, rpath, name="STU-25")
        result = call(
            student,
            rpath + "/attempts",
            {
                "round_rev": learning["rev"],
                "kind": "peek",
                "challenge_id": learning["challenge"]["challenge_id"],
            },
            name="STU-26",
        )
        ex = call(
            student,
            rpath + "/explanations",
            {"text": "及格包含恰好 60 分。", "round_rev": result["round_rev"]},
            name="STU-27",
        )
        call(
            teacher,
            "teacher/review-explanation",
            {
                "submission_id": fixed["submission_id"],
                "explanation_id": ex["explanation_id"],
                "review_rev": 0,
                "action": "confirm",
                "confirm": True,
            },
            name="T-REVIEW",
        )
        call(student, "v1/assignments/" + aid + "/progress", name="STU-24")
        call(teacher, "teacher/classes/K1/members", name="T-MEMBERS")
        call(teacher, "teacher/classes/K1/assignments", name="T-TASKS")
        rows = call(teacher, "teacher/assignments/" + aid + "/roster", name="T-ROSTER")
        require(sorted(x["originals"] for x in rows["items"]) == [0, 2])
        call(
            teacher,
            "teacher/classes/K1/assignments",
            {"title": "再次练习", "template": "A3", "confirm": True},
            name="T-ISSUE",
        )
        call(teacher, "teacher/status", name="QC-STATUS")
        call(teacher, "tasks", name="QC-TASKS")
        demo = sample("demo")
        original = demo.pop("students")
        call(teacher, "new/plan", {"task": demo, "mode": "cpu"}, name="QC-PLAN")
        scratch = call(
            teacher,
            "new/scan",
            {"task": demo, "students": original, "tools": ["output", "boolean"], "confirmed": True},
            name="QC-SCAN",
        )
        require(scratch["counts"]["flag"] == 3)
        trial = call(
            teacher,
            "new/repair",
            {
                "token": scratch["token"],
                "id": "S02",
                "mode": "manual",
                "code": "def is_overdue(days):\n    return days > 14",
            },
            name="QC-REPAIR",
        )
        require(trial["ok"])
        head = call(teacher, "book/list", {}, name="T-LIST")["books"][0]
        b = call(teacher, "book/get", {"book": head["id"]}, name="T-BOOK")
        bid = b["id"]
        ref = {"book": bid, "rev": b["rev"]}
        call(teacher, "book/grade", dict(ref, trusted=True), name="T-GRADE")
        call(teacher, "book/plan", dict(ref, mode="cpu"), name="T-PLAN")
        scanned = call(
            teacher, "book/scan", dict(ref, tools=["output"], confirmed=True), name="T-SCAN"
        )
        b = scanned["book"]
        require(not {"attempt_no", "review_code", "decisions"}.intersection(sub))
        by_submission = {row["submission_id"]: sid for sid, row in b["reviews"].items()}
        first = by_submission[sub["submission_id"]]
        sid = by_submission[fixed["submission_id"]]
        require(b["auto"][first]["score"] == 60)
        require(b["auto"][sid]["score"] == 100)
        test = {"book": bid, "rev": b["rev"], "sid": first}
        checked = call(
            teacher,
            "book/repair",
            dict(
                test,
                mode="manual",
                token=scanned["report"]["token"],
                code=i["starter_code"].replace("> 60", ">= 60"),
            ),
            name="T-REPAIR",
        )
        require(checked["ok"])
        call(teacher, "book/suggest", dict(test, mode="rule"), name="T-SUGGEST")
        b = call(
            teacher,
            "book/publish",
            dict(test, score=82, comment="试试刚好及格的输入。", confirm=True),
            name="T-FIRST",
        )["book"]
        draft = {
            "book": bid,
            "rev": b["rev"],
            "sid": sid,
            "score": 95,
            "comment": "边界已处理，再验证一个相邻输入。",
        }
        b = call(teacher, "book/save", draft, name="T-SAVE")["book"]
        b = call(
            teacher, "book/publish", dict(draft, rev=b["rev"], confirm=True), name="T-PUBLISH"
        )["book"]
        require(b["reviews"][first]["current_grade"] == {"score": 95, "attempt_no": 2})
        b = call(
            teacher,
            "book/withdraw",
            {"book": bid, "rev": b["rev"], "sid": sid, "confirm": True},
            name="T-WITHDRAW",
        )["book"]
        require(b["reviews"][sid]["current_grade"] == {"score": 82, "attempt_no": 1})
        restored = call(student, "v1/me/archive", name="STU-RESTORED")["items"]
        require(len(restored) == 1 and restored[0]["score"] == 82)
        require(
            not {"attempt_no", "version", "review_code", "submission_id"}.intersection(restored[0])
        )
        insight = call(teacher, "teacher/assignments/" + aid + "/insights", name="T-INSIGHTS")[0]
        require(insight["grades"] == 1 and insight["average"] == 82 and insight["corrected"] == 1)
        b = call(
            teacher,
            "book/release",
            {"book": bid, "rev": b["rev"], "ids": [sid], "confirm": True},
            name="T-RELEASE",
        )["book"]
        call(teacher, "book/csv", {"book": bid, "rev": b["rev"]}, name="T-CSV")
        box = call(student, "v1/me/inbox", name="STU-INBOX")
        require(box["unread"] == 2)
        call(
            student, "v1/me/inbox/" + box["items"][0]["decision_id"] + "/read", {}, name="STU-READ"
        )
        call(
            admin,
            "admin/class-transfers",
            {"membership_id": m["membership_id"], "to_class_id": "K2", "confirm": True},
        )
        history = call(student, "v1/me/archive", name="STU-ARCHIVE")
        require(len(history["items"]) == 1 and history["items"][0]["score"] == 95)
        login(other, "T10002", reset("T10002"), "skip")
        second_aid = call(other, "teacher/classes/K2/assignments", name="skip")["items"][0][
            "assignment_id"
        ]
        call(
            other,
            "teacher/assignments/" + second_aid + "/supplement",
            {"user_id": wp["user_id"], "confirm": True},
            name="T-SUPPLEMENT",
        )
        call(
            admin,
            "admin/students/" + wp["user_id"] + "/transfer-out",
            {"rev": wp["rev"], "reason": "school_transfer", "confirm": True},
        )
        call(student, "auth/me", name="skip", error=401)
        call(
            admin,
            "admin/archive-lookups",
            {"user_id": wp["user_id"], "reason": "verified_request", "confirm": True},
        )
        call(admin, "admin/model/status")
        call(admin, "admin/model/metrics")
        event = call(admin, "admin/audit-logs?page_size=5")["items"][0]
        call(admin, "admin/audit-logs/" + event["event_id"])
        call(other, "auth/logout", {})
        call(admin, "auth/change-password", {"old_password": pw, "new_password": second})
        call(admin, "auth/me", name="skip", error=401)
        require(set(operations) == covered)
        require(all(f"ADM-{i:02d}" in examples for i in range(1, 25)))
        require(all(f"AUTH-{i:02d}" in examples for i in range(1, 5)))
        raw = json.dumps(examples)
        require(
            not any(
                secret in raw
                for secret in (
                    pw,
                    second,
                    wpass,
                    tpass,
                    wp["csrf_token"],
                    scratch["token"],
                    scanned["report"]["token"],
                )
            )
        )
        with app.state.student.connection() as (db, _):
            require(not db.execute("PRAGMA foreign_key_check").fetchall())
            require(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok")
        return spec, examples


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", type=Path)
    args = parser.parse_args()
    schema, examples = exercise()
    count = sum(len(x) for x in schema["paths"].values())
    if args.export:
        args.export.mkdir(parents=True, exist_ok=True)
        for name, data in [("openapi.json", schema), ("mock.json", examples)]:
            (args.export / name).write_text(
                json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
    print(f"通过 · {count} 项 HTTP 操作 · {len(examples)} 组脱敏样例 · 临时库已关闭")


if __name__ == "__main__":
    main()
