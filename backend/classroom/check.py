"""无需 pytest 即可检查联调课堂。临时身份和课程库随检查结束清除。"""

import json
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory

from ..app import create_app
from ..selfcheck import HOST, require, temporary_server
from ..student.catalog import ITEMS
from .access import LOGIN, Classroom


class Client:
    def __init__(self, port, *, teacher=False):
        self.port = port
        self.headers = {
            "Host": f"{'localhost' if teacher else HOST}:{port}",
            "Content-Type": "application/json",
        }

    def request(self, path, payload=None, status=200):
        conn = HTTPConnection(HOST, self.port, timeout=10)
        try:
            conn.request(
                "GET" if payload is None else "POST",
                path,
                json.dumps(payload) if payload is not None else None,
                self.headers,
            )
            response = conn.getresponse()
            require(response.status == status, f"接口 {path} 返回 {response.status}，应为 {status}")
            cookie = response.getheader("Set-Cookie")
            if cookie:
                self.headers["Cookie"] = cookie.split(";", 1)[0]
            data = json.loads(response.read())
            if "csrf_token" in data:
                self.headers["X-CSRF-Token"] = data["csrf_token"]
            return data
        finally:
            conn.close()


def main():
    v1 = "/api/v1"
    inbox = v1 + "/me/inbox"
    teacher = "/api/book/"
    with TemporaryDirectory() as folder:
        room = Classroom()
        app = create_app(data_dir=Path(folder), classroom=room)
        with temporary_server(app) as port:
            student = Client(port)
            other = Client(port)
            t = Client(port, teacher=True)
            for c in (student, other):
                c.request(v1 + "/practice/session", {})
            student.request(teacher + "list", {}, 403)
            t.request(teacher + "list", {}, 403)
            t.request(LOGIN, {"code": room.code})
            print("通过  未解锁教师台和学生均不能读取全班成绩册")
            body = {
                "source": ITEMS["I1"].starter,
                "expected_suite_id": "T1",
                "expected_policy_rev": 1,
            }
            student.headers["Idempotency-Key"] = "classroom-submit-1"
            path = v1 + "/items/I1/submissions"
            record = student.request(path, body, 201)
            require(record == student.request(path, body, 201), "同一提交出现多个回执")
            listing = t.request(teacher + "list", {})["books"]
            (match,) = [row for row in listing if row["source"] == "学生提交"]
            book = t.request(teacher + "get", {"book": match["id"]})
            sid = record["review_code"]
            require(book["students"] == {sid: body["source"]}, "教师未收到正确的原稿")
            require(book["auto"][sid]["score"] == record["provisional_score"] == 60, "两端试算不同")
            print("通过  同键提交两次只记一份，原稿一致，试算均为 60 分")

            def change(action, **kwargs):
                nonlocal book
                book = t.request(
                    teacher + action, dict(book=book["id"], rev=book["rev"], sid=sid, **kwargs)
                )["book"]

            change("save", score=98, comment="草稿")
            require(not student.request(inbox)["items"], "学生看到草稿")
            change("publish", score=95.75, comment="请用边界值解释思路。", confirm=True)
            (message,) = student.request(inbox)["items"]
            require(
                message["final_score"] == 95.75
                and message["submission_id"] == record["submission_id"],
                "成绩不匹配",
            )
            require(not other.request(inbox)["items"], "另一身份看到了他人的评语")
            change("save", score=99, comment="修改草稿")
            require(student.request(inbox)["items"] == [message], "保存草稿覆盖了正式分")
            print("通过  草稿不外发，发布 95.75 分只送达对应学生")
            token = student.headers["Cookie"]
        again = Classroom()
        with temporary_server(create_app(data_dir=Path(folder), classroom=again)) as port:
            student = Client(port)
            student.headers["Cookie"] = token
            require(student.request(inbox)["items"] == [message], "重启后未读到成绩")
            t = Client(port, teacher=True)
            t.request(LOGIN, {"code": again.code})
            change("withdraw", confirm=True)
            require(not student.request(inbox)["items"], "撤回后收件箱仍有成绩")
            require(student.request(path)["effective_grade"] is None, "撤回后历史仍有成绩")
            print("通过  重启后仍可查看，教师撤回后收件箱和历史同步更新")
    print("师生联调检查完成，仅使用本机临时数据。")


if __name__ == "__main__":
    main()
