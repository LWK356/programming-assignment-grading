"""兼容 Team83 的 books(id, rev, body) 表。一次写操作只提交一个完整版本。"""

import json
import secrets
import sqlite3
import threading
from contextlib import closing
from datetime import datetime
from pathlib import Path

from ..codec import decode
from ..engine.spec import need, prepare
from .contracts import Book

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATA = ROOT / "private"
SEEDS = {
    "demo": ("teacher-demo", "图书逾期判断"),
    "peak": ("peak", "传感器连续报警"),
    "pairs": ("pairs", "相邻相同字符对"),
    "prime12": ("prime12", "判断质数 · 12 份"),
    "prime196": ("prime196", "判断质数 · 196 份"),
}
RESERVED = frozenset(
    [
        "__proto__",
        "constructor",
        "prototype",
        "toString",
        "hasOwnProperty",
        "valueOf",
        "toLocaleString",
        "isPrototypeOf",
        "propertyIsEnumerable",
        "__defineGetter__",
        "__defineSetter__",
        "__lookupGetter__",
        "__lookupSetter__",
    ]
)
CONFLICT = "数据已更新，请刷新本页后重试"


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def sample(key):
    stem = SEEDS[key][0]
    return decode((ROOT / "examples" / (stem + ".json")).read_bytes())


def new_book(course, task, students, source="导入题包"):
    need(course.strip() and course.isprintable(), "请填写有效课程名")
    title = task.get("title", "")
    need(title.strip() and title.isprintable(), "请填写有效作业名")
    prepare(task)
    for sid, code in students.items():
        need(
            sid and sid.strip() == sid and sid.isprintable() and sid not in RESERVED,
            "请使用有效的匿名提交编号，如 S01",
        )
        need(code.strip(), "学生代码不能为空")
    need(len(encode([task, students]).encode()) < 980_000, "题包过大，请按班拆分")
    return {
        "course": course.strip(),
        "task": task,
        "students": students,
        "source": source,
        "created": now(),
        "auto": {},
        "marks": {},
        "published": {},
        "history": [],
        "report": None,
        "run": 0,
    }


def dump_book(book):
    # 先校验对前端承诺的结构，再写库。避免提交后响应序列化失败。
    Book.model_validate(book)
    return encode({k: v for k, v in book.items() if k not in ("id", "rev")})


class BookStore:
    def __init__(self, directory: Path, *, classroom: bool = False):
        self.file = directory / ("classroom.sqlite3" if classroom else "teacher.sqlite3")
        self._ready = False
        self._lock = threading.Lock()

    def initialize(self):
        with self._lock:
            if self._ready:
                return
            self.file.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.file)) as db, db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS books(id TEXT PRIMARY KEY, rev INTEGER NOT NULL, body TEXT NOT NULL)"
                )
                existing = {row[0] for row in db.execute("SELECT id FROM books")}
                for key, (_, title) in SEEDS.items():
                    if key in existing:
                        continue
                    task = sample(key)
                    students = task.pop("students")
                    task["title"] = title
                    public = key.startswith("prime")
                    book = new_book(
                        "公开数据实验课" if public else "Python 程序设计",
                        task,
                        students,
                        "ProgFeed · CC BY 4.0" if public else "合成练习",
                    )
                    db.execute(
                        "INSERT OR IGNORE INTO books(id,rev,body) VALUES(?,1,?)",
                        (key, dump_book(dict(book, id=key, rev=1))),
                    )
            self._ready = True

    def _open(self):
        if not self._ready:
            self.initialize()
        return closing(sqlite3.connect(self.file, timeout=5))

    def catalogue(self):
        # 列表不读取学生代码或链接到 Python，课程切换也不会把其他班原稿发给浏览器。
        sql = """
            SELECT id, json_extract(body,'$.course') course, json_extract(body,'$.task.title') title,
                   json_extract(body,'$.source') source,
                   (SELECT count(*) FROM json_each(body,'$.students')) n,
                   (SELECT count(*) FROM json_each(body,'$.auto')
                        WHERE json_extract(value,'$.score') IS NOT NULL) graded,
                   (SELECT count(*) FROM json_each(body,'$.marks')) reviewed,
                   (SELECT count(*) FROM json_each(body,'$.published')) released,
                   json_extract(body,'$.report.counts.flag') flag
              FROM books ORDER BY rowid
        """
        with self._open() as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute(sql)]

    def create(self, course, task, students):
        key = secrets.token_hex(8)
        book = dict(new_book(course, task, students), id=key, rev=1)
        with self._open() as db, db:
            db.execute("INSERT INTO books(id,rev,body) VALUES(?,1,?)", (key, dump_book(book)))
        return key

    def get(self, key, rev=None):
        with self._open() as db:
            row = db.execute("SELECT rev,body FROM books WHERE id=?", (key,)).fetchone()
        need(row is not None, "找不到这次作业")
        need(rev is None or row[0] == rev, CONFLICT)
        # Team83 旧文件可能还在 JSON 内重复存了一份 id 和 rev，以表列为准。
        return dict(decode(row[1]), id=key, rev=row[0])

    def commit(self, book):
        # 评分期间不占数据库写锁。若另一窗口已更新，整个操作失败，不能覆盖新数据。
        updated = dict(book, rev=book["rev"] + 1)
        body = dump_book(updated)
        with self._open() as db, db:
            result = db.execute(
                "UPDATE books SET body=?,rev=rev+1 WHERE id=? AND rev=?",
                (body, book["id"], book["rev"]),
            )
            need(result.rowcount == 1, CONFLICT)
        return updated
