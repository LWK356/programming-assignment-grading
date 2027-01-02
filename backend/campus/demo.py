"""只在全新的临时目录装入合成课堂。通过本机 API 产生原稿、测评和发布记录。"""

import http.client
import json
import sqlite3
from contextlib import closing
from uuid import uuid4

from ..selfcheck import require, temporary_server
from .app import create_app

DEMO_PASSWORD = "EduGrade2027"
WANG, LI = "202311012116", "202311012117"
CHEN, LEE = "T10001", "T10002"
ADMIN = "admin01"


class Client:
    def __init__(self, port, account):
        self.port, self.headers = port, {}
        self.me = self("auth/login", dict(account=account, password=DEMO_PASSWORD))

    def __call__(self, endpoint, data=None, *, expect=None):
        headers = dict(self.headers)
        content = None
        if data is not None:
            content = json.dumps(data, ensure_ascii=False).encode()
            headers.update({"Content-Type": "application/json", "Idempotency-Key": uuid4().hex})
        with closing(http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)) as conn:
            conn.request(
                "POST" if data is not None else "GET", "/api/" + endpoint, content, headers
            )
            reply = conn.getresponse()
            doc = json.loads(reply.read())
            if reply.status not in ((expect,) if expect else (200, 201)):
                raise RuntimeError(
                    f"{endpoint} · HTTP {reply.status} · {doc.get('message', '请求失败')}"
                )
            if endpoint == "auth/login":
                self.headers = {
                    "Cookie": reply.getheader("Set-Cookie").split(";", 1)[0],
                    "X-CSRF-Token": doc["csrf_token"],
                }
            return doc

    def submit(self, item, code):
        return self(
            f"v1/items/{item['item_id']}/submissions",
            dict(
                source=code,
                expected_policy_rev=item["policy_rev"],
                expected_suite_id=item["suite_id"],
            ),
        )

    def items(self, aid):
        return self("v1/assignments/" + aid)["items"]

    def book(self, aid):
        item = next(row for row in self("book/list", {})["books"] if row["assignment_id"] == aid)
        return self("book/get", dict(book=item["id"], rev=item["rev"]))


def ref(book):
    return dict(book=book["id"], rev=book["rev"])


def seed(folder):
    if (folder / "campus.sqlite3").exists():
        raise RuntimeError("初始化需要空目录，已有数据未更改。")
    app = create_app(folder, initial_password=DEMO_PASSWORD)
    with temporary_server(app) as port:
        admin = Client(port, ADMIN)
        for u in admin("admin/users")["items"]:
            if u["account"] != ADMIN:
                admin(
                    "admin/users/" + u["user_id"] + "/reset-password",
                    dict(rev=u["rev"], new_password=DEMO_PASSWORD),
                )
        teacher = Client(port, CHEN)
        # 两题练习先派发，单题再派发。最新布置的题默认排在最前。
        base = teacher("teacher/classes/K1/assignments")["items"][0]["assignment_id"]
        extras = []
        for i, name in enumerate(["林悦", "周航", "许宁", "叶澄"]):
            account = str(202311012118 + i)
            user = admin(
                "admin/users",
                dict(
                    account=account,
                    role="student",
                    display_name=name,
                    initial_password=DEMO_PASSWORD,
                    profile=dict(
                        department="计算机学院",
                        major="软件工程",
                        grade="2023",
                        administrative_class="软件一班",
                    ),
                ),
            )
            admin("admin/classes/K1/members", dict(user_id=user["user_id"], kind="student"))
            teacher(
                "teacher/assignments/" + base + "/supplement",
                dict(user_id=user["user_id"], confirm=True),
            )
            extras.append(account)

        # 同一学期保留一份基础练习，作为新提交演练；最新为教师复核案例。
        def issue(title, template):
            return teacher(
                "teacher/classes/K1/assignments",
                dict(title=title, template=template, confirm=True, days=90, max_attempts=20),
            )["assignment_id"]

        pair = issue("练习 02 · 累加与取模", "A4")
        focus = issue("练习 03 · 及格线与边界", "A3")
        w, li = Client(port, WANG), Client(port, LI)
        q2, q3 = w.items(pair)
        w.submit(q2, q2["starter_code"])
        w.submit(q2, q2["starter_code"].replace("n += 1", "n += x"))
        li.submit(q2, q2["starter_code"].replace("n += 1", "n += x"))
        li.submit(q3, q3["starter_code"].replace("!= 0", "== 0"))
        q = w.items(focus)[0]
        code = q["starter_code"]
        first = w.submit(q, code)
        correct = code.replace("> 60", ">= 60")
        other = li.submit(q, correct)
        for acc, cond in zip(extras[:3], ["> 60", ">= 60", ">= 59"], strict=True):
            Client(port, acc).submit(q, code.replace("> 60", cond))
        last = w.submit(q, code.replace("> 60", "% 100 >= 60"))
        require(
            last["status"] == "review_required" and last["provisional_score"] == 100,
            "补测案例不符合预期",
        )
        w(
            "v1/submissions/" + last["submission_id"] + "/help-requests",
            dict(text="原测都通过了，为什么还需要复核？取余会影响边界上的分数吗？"),
        )
        b = teacher.book(focus)

        def mark(sub, score, text, release):
            nonlocal b
            sid = next(
                s for s, r in b["reviews"].items() if r["submission_id"] == sub["submission_id"]
            )
            b = teacher(
                "book/" + ("publish" if release else "save"),
                dict(**ref(b), sid=sid, score=score, comment=text, confirm=release),
            )["book"]

        mark(other, 100, "正确处理了及格线和空列表。请试着说明循环中计数器的含义。", True)
        mark(first, 82, "请用只包含 60 的列表验证条件，注意题目中的“不低于”。", True)
        mark(
            last,
            95,
            "已经考虑到恰好及格的情况。请再检查取余运算会怎样影响最高分，并补充一组边界测试。",
            False,
        )
        require(w("v1/me/archive")["items"][0]["score"] == 82, "未发布草稿影响了成绩")
        progress = next(
            x
            for x in teacher("teacher/classes/K1/assignments")["items"]
            if x["assignment_id"] == pair
        )
        require((progress["submitted"], progress["completed"]) == (2, 1), "多题作业计数异常")
        for who in (admin, teacher, w, li):
            who("auth/logout", {})
    with closing(sqlite3.connect(folder / "campus.sqlite3")) as db, db:
        db.execute("DELETE FROM sessions")
        require(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "演示库校验未通过")
        require(not db.execute("PRAGMA foreign_key_check").fetchall(), "课堂记录关联异常")


def check(folder):
    """演示机自检，调用独立临时库，不接触平时使用的数据库。"""
    seed(folder)
    with temporary_server(create_app(folder)) as port:
        teacher, student, admin = Client(port, CHEN), Client(port, WANG), Client(port, ADMIN)
        student("admin/users", expect=403)
        admin("book/list", {}, expect=403)
        require(not admin("admin/model/metrics")["attempts"], "规则模式不应有推理请求")
        aid = teacher("teacher/classes/K1/assignments")["items"][0]["assignment_id"]
        b = teacher.book(aid)
        sid = next(k for k, v in b["reviews"].items() if v["status"] == "review_required")
        candidate = b["students"][sid].replace("s % 100 >= 60", "s >= 60")
        teacher("book/grade", dict(**ref(b), trusted=True))
        scan = teacher(
            "book/scan",
            dict(**ref(b), confirmed=True, tools=["output"], probes=[[[100]]], exclude=[]),
        )
        b = scan["book"]
        result = teacher(
            "book/repair",
            dict(**ref(b), sid=sid, mode="manual", token=scan["report"]["token"], code=candidate),
        )
        require(result["ok"], "试改复验失败")
        draft = b["marks"][sid]

        def visible(score):
            a = student("v1/me/archive")["items"]
            require(
                len(a) == 1 and a[0]["score"] == score and "attempt_no" not in a[0],
                "学生可见成绩异常",
            )

        visible(82)
        b = teacher(
            "book/publish",
            dict(**ref(b), sid=sid, score=draft["score"], comment=draft["comment"], confirm=True),
        )["book"]
        visible(95)
        m = next(m for m in admin("admin/classes/K1/members")["items"] if m["account"] == WANG)
        admin("admin/classes/K2/members", dict(user_id=m["user_id"], kind="student"), expect=409)
        admin(
            "admin/class-transfers",
            dict(membership_id=m["membership_id"], to_class_id="K2", confirm=True),
        )
        visible(95)
        b = teacher("book/withdraw", dict(**ref(b), sid=sid, confirm=True))["book"]
        visible(82)
        require(
            b["reviews"][sid]["current_grade"] == dict(score=82, attempt_no=1), "教师回退稿次错误"
        )
        q = teacher("teacher/follow-up?class_id=K1")["questions"][0]
        teacher(
            "teacher/reply",
            dict(
                submission_id=q["submission_id"],
                help_id=q["help_id"],
                text="请对照取余前后的输入。",
                confirm=True,
            ),
        )
        require("请对照取余" in str(student("v1/me/inbox")), "原班答疑未送达")
        print(
            "PASS   三端登录、角色权限、原测、补测、手动试改、两题计数、同课互斥、转班答疑、正式分 82 → 95 → 82。"
        )
