"""演示包新增的权限、资源与统计验证。"""

from .test_flow import CHEN, LEE, WANG, open_book, review, sid_for


def test_one_entry(school):
    client = school.new().http
    page = client.get("/")
    assert page.status_code == 200 and "/ui/" in page.text and "EduGrade" in page.text
    for path in [
        "/teacher",
        "/teacher.html",
        "/student.html",
        "/admin",
        "/teacher/new",
        "/new",
        "/result",
        "/api/book/result",
        "/data/campus.sqlite3",
        "/ui/unknown.js",
    ]:
        assert client.get(path).status_code == 404


def test_current_insights(school):
    teacher, w, other = (school.user(n) for n in (CHEN, WANG, LEE))
    assignments = teacher.get("teacher/classes/K1/assignments")
    path = "teacher/assignments/" + assignments["items"][0]["assignment_id"] + "/insights"
    w.get(path, 403)
    other.get(path, 404)
    school.admin.get(path, 403)
    assert teacher.get(path)[0]["average"] is None
    i = w.item()
    one = w.put(i)
    two = w.put(i, i["starter_code"].replace("> 60", ">= 60"))
    b = open_book(teacher)
    for sub, score in [(one, 82), (two, 95)]:
        b = teacher.post("book/publish", dict(review(b, score), sid=sid_for(b, sub)))["book"]
    summary = teacher.get(path)[0]
    assert summary["buckets"] == [0, 0, 0, 1] and summary["average"] == 95
    assert summary["grades"] == summary["submitted"] == summary["corrected"] == 1
    teacher.post(
        "book/withdraw", dict(book=b["id"], rev=b["rev"], sid=sid_for(b, two), confirm=True)
    )
    assert teacher.get(path)[0]["average"] == 82
