"""使用教师工作台随附的 Q01 公开题包验证手动联调。只传合成示例。"""

from backend.selfcheck import read
from backend.student.catalog import ITEMS


def test_q01_anonymous_review_does_not_publish(student, correct):
    record = student.submit(correct)
    before = student.get("/items/I1/submissions")
    pack = read("q01-review")
    codes = pack.pop("students")
    assert [row["args"][0] for row in pack["tests"]] == [list(case) for case in ITEMS["I1"].public]
    assert pack["reference"] == correct
    plan = student.http.post("/api/new/plan", json={"task": pack, "mode": "cpu"})
    assert plan.status_code == 200 and not plan.json()["inferred"]
    # 复制本人选中的版本后，教师另行分配匿名编号，无须发送 Cookie、分数或隐藏测试。
    codes["S04"] = student.get("/submissions/" + record["submission_id"])["source"]
    report = student.http.post(
        "/api/new/scan",
        json={
            "task": pack,
            "students": codes,
            "confirmed": True,
            "tools": ["output"],
            "exclude": [],
            "probes": [[[61]]],
        },
    )
    assert report.status_code == 200
    assert {row["id"]: row["status"] for row in report.json()["rows"]} == {
        "S01": "old",
        "S02": "old",
        "S03": "old",
        "S04": "clear",
    }
    assert student.get("/items/I1/submissions") == before
    assert before["effective_grade"] is None
