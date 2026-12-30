"""把已评测的原题原稿放入教师成绩册。调用方持有学生提交事务，不在这里另开连接。"""

import sqlite3
from pathlib import Path

from ..books.grading import event
from ..books.store import BookStore, dump_book, encode, new_book
from ..codec import decode
from ..engine.spec import need
from ..student.catalog import DEFAULT, Exercise
from ..student.store import Work, identifier
from .assessment import assessment

SCHEMA = Path(__file__).with_name("schema.sql")
COURSE = "C1"
# 为教师质检准备可复验的参考函数。初分仍取各次提交绑定的完整测试版本。
RULES = {"Q01": (">= 60", "1"), "Q02": ("> 0", "x"), "Q03": ("% 2 == 0", "1")}


def prepare_room(books: BookStore, students) -> None:
    if books.file != students.path or not students.classroom:
        raise ValueError("联调课堂必须使用同一个专用数据库")
    books.initialize()
    with students.connection(write=True) as (db, _):
        db.executescript(SCHEMA.read_text(encoding="utf-8"))
        students.room_scope = db.execute("SELECT scope FROM room_identity WHERE id=1").fetchone()[0]


def public_task(item: Exercise, suite: str, volume: int) -> dict:
    condition, step = RULES[item.code]
    reference = item.starter.replace(item.condition, condition).replace("n += 1", f"n += {step}")
    count = len(item.cases(suite))
    return {
        "title": f"{item.code} {item.title} · {suite} · 第 {volume} 组",
        "function": item.function,
        "prompt": f"{item.statement} {item.input_rule}",
        "rubric": (
            f"初分按提交时的 {count} 组测试四舍五入。下方仅列公开样例，质检只用于复核。"
            "同一学生的每次提交单独批改，编号末尾 v01 表示第 1 次。"
        ),
        "domain": [
            {"type": "int[]", "min": item.low, "max": item.high, "minLen": 0, "maxLen": 100}
        ],
        "tests": [
            {"args": [list(values)], "expected": item.reference(values)} for values in item.public
        ],
        "reference": reference,
    }


def _volume(
    db: sqlite3.Connection,
    item: Exercise,
    suite: str,
    source: str,
    assignment,
    course,
    course_title,
):
    scope = (course, assignment, item.item_id, suite)
    row = db.execute(
        """SELECT b.id,b.rev,b.body,r.volume FROM room_books r JOIN books b ON b.id=r.book_id
           WHERE r.course_id=? AND r.assignment_id=? AND r.item_id=? AND r.suite_id=?
           ORDER BY r.volume DESC LIMIT 1""",
        scope,
    ).fetchone()
    if row:
        book = dict(decode(row["body"]), id=row["id"], rev=row["rev"])
        # 已质检的名单保持冻结。分组为教师请求的大小和每批人数留出空间。
        size = len(encode([book["task"], book["students"], source]).encode("utf-8"))
        frozen = book["report"] is not None or book["practice"].get("frozen", False)
        if not frozen and len(book["students"]) < 200 and size < 870_000:
            return book, None
    volume = row["volume"] + 1 if row else 1
    task = public_task(item, suite, volume)
    book = new_book(course_title, task, {}, "学生提交")
    book.update(id=identifier("B"), rev=0, practice={"item_id": item.item_id, "suite_id": suite})
    return book, (*scope, volume)


def deliver(work: Work, item: Exercise, summary: dict, public: list[dict], source: str) -> None:
    db = work.db
    # 学生已提交新原稿时，旧的未回复问题留在历史中，避免教师错回新版本。
    db.execute(
        """UPDATE room_questions SET state='superseded' WHERE state='open'
           AND submission_id IN (SELECT submission_id FROM submissions WHERE owner=? AND item_id=?)""",
        (work.owner, item.item_id),
    )
    assignment = work.library.assignment_of[item.item_id]
    if work.library is DEFAULT:
        db.execute(
            "INSERT OR IGNORE INTO room_members(course_id,owner) VALUES(?,?)", (COURSE, work.owner)
        )
        number = db.execute(
            "SELECT member_no FROM room_members WHERE course_id=? AND owner=?", (COURSE, work.owner)
        ).fetchone()[0]
        course, course_title, anonymous = COURSE, "Python 程序设计 · 本机练习班", f"S{number:03d}"
    else:
        course, course_title, anonymous = work.library.scopes[assignment]
    sid = f"{anonymous}-v{summary['attempt_no']:02d}"
    book, scope = _volume(db, item, summary["suite_id"], source, assignment, course, course_title)
    need(sid not in book["students"], "该次提交已经登记，请刷新查看")
    book["students"][sid] = source
    book["auto"][sid] = assessment(summary, public)
    event(book, "收到学生原稿", sid, score=summary["provisional_score"])
    book["rev"] += 1
    body = dump_book(book)
    if scope:
        db.execute("INSERT INTO books(id,rev,body) VALUES(?,1,?)", (book["id"], body))
        db.execute("INSERT INTO room_books VALUES(?,?,?,?,?,?)", (book["id"], *scope))
    else:
        changed = db.execute(
            "UPDATE books SET rev=rev+1,body=? WHERE id=? AND rev=?",
            (body, book["id"], book["rev"] - 1),
        )
        need(changed.rowcount == 1, "作业已更新，请重试")
    db.execute(
        "INSERT INTO room_entries(submission_id,book_id,sid) VALUES(?,?,?)",
        (summary["submission_id"], book["id"], sid),
    )
