"""无需前端和 pytest，用临时数据库重演 Q01 → 追问 → V01，结束即清理。"""

import json
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from pathlib import Path
from tempfile import TemporaryDirectory

from ..app import create_app
from ..selfcheck import HOST, require, temporary_server


def exercise(port: int) -> None:
    headers = {"Content-Type": "application/json"}
    calls = 0

    def request(path, body=None, key=None, status=200):
        nonlocal calls
        calls += 1
        with_headers = {**headers, **({"Idempotency-Key": key} if key else {})}
        connection = HTTPConnection(HOST, port, timeout=10)
        try:
            connection.request(
                "GET" if body is None else "POST",
                "/api/v1" + path,
                None if body is None else json.dumps(body),
                with_headers,
            )
            response = connection.getresponse()
            data = json.loads(response.read())
            require(response.status == status, f"第 {calls} 次请求失败，HTTP {response.status}")
            if response.getheader("Set-Cookie"):
                cookie = SimpleCookie(response.getheader("Set-Cookie"))
                headers["Cookie"] = "edu_session=" + cookie["edu_session"].value
                headers["X-CSRF-Token"] = data["csrf_token"]
            return data
        finally:
            connection.close()

    request("/practice/session", {})
    initial = request("/assignments/A3")["items"][0]
    starter = initial["starter_code"]
    run = request("/items/I1/runs", {"mode": "public", "source": starter})
    require(run["results"][1]["actual"] == 1 and not run["counted"], "公开试跑异常")
    require(not request("/items/I1/submissions")["items"], "试跑不应进入提交历史")
    print("通过  读题和公开试跑，不扣正式提交次数")
    for i, (condition, status, score) in enumerate(
        [
            ("> 60", "needs_fix", 60),
            ("% 100 >= 60", "review_required", 100),
            (">= 60", "passed", 100),
        ],
        1,
    ):
        payload = {
            "source": starter.replace("> 60", condition),
            "expected_suite_id": "T1",
            "expected_policy_rev": 1,
        }
        saved = request("/items/I1/submissions", payload, f"click-0{i}", 201)
        require(
            (saved["status"], saved["provisional_score"], saved["attempt_no"])
            == (status, score, i),
            "试算结果错误",
        )
        require(saved["effective_grade"] is None, "不能自动发布正式分")
        require(
            request("/items/I1/submissions", payload, f"click-0{i}", 201) == saved, "重试重复扣次"
        )
        print(f"通过  第 {i} 次试算 {score}，状态 {status}。相同请求重试返回原记录")
    require(len(request("/items/I1/submissions")["items"]) == 3, "历史条数不正确")
    require(request("/submissions/" + saved["submission_id"]) == saved, "历史详情错误")
    rid = saved["round_id"]
    path = "/learning-rounds/" + rid
    prompt = request(path)["challenge"]
    choice = sum(x >= 60 for x in prompt["input"])
    request(
        path + "/attempts",
        {"round_rev": 1, "kind": "predict", "challenge_id": prompt["challenge_id"], "pick": choice},
        "practice-predict",
        201,
    )
    proof = request(
        path + "/attempts",
        {"round_rev": 2, "kind": "example", "input": [100]},
        "practice-example",
        201,
    )
    require(proof["progress"]["predict_example"] == "passed", "反例验证失败")
    note = request(
        path + "/explanations",
        {"round_rev": 3, "text": "我比较了新旧代码的判断条件。"},
        "practice-explain",
        201,
    )
    require(note["state"] == "pending", "不能代替教师确认自述")
    variant = request("/assignments/A3")["items"][1]
    request(
        "/items/V1/submissions",
        {
            "source": variant["starter_code"].replace("> 99", ">= 99"),
            "expected_suite_id": variant["suite_id"],
            "expected_policy_rev": variant["policy_rev"],
            "parent_round_id": rid,
        },
        "practice-variant",
        201,
    )
    progress = request("/assignments/A3/progress")["items"][0]
    require(
        progress["variant"] == "passed" and progress["explanation_state"] == "pending",
        "学习进度不一致",
    )
    print("通过  预测、反例、自述待确认、变式通过")
    print(f"完成  {calls} 次本机 HTTP 请求，未访问真实模型或个人练习库。")


def main() -> None:
    with TemporaryDirectory() as folder:
        app = create_app(student_db=Path(folder) / "check.sqlite3")
        with temporary_server(app) as port:
            exercise(port)


if __name__ == "__main__":
    main()
