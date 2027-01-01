"""账号模式只打开独立的 campus.sqlite3，不升级既有课堂库。"""

import os
import secrets
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

from ..classroom.delivery import SCHEMA as CLASSROOM_SCHEMA
from ..student.catalog import ASSIGNMENTS, ITEMS, VARIANTS, Library
from ..student.errors import missing
from ..student.store import SCHEMA as STUDENT_SCHEMA
from ..student.store import Store, Work, identifier, now_local
from . import contracts as c
from .directory import Context, group
from .security import Attempts, check_token, current, password_hash

HERE = Path(__file__).parent
DEMO_FILE = "demo-accounts.txt"


def campus_dir(root: Path, demo_logins: bool) -> Path:
    return root / "demo" if demo_logins else root


def assign(ctx, aid, uid):
    membership = ctx.db.execute(
        """SELECT m.membership_id FROM class_memberships m
        JOIN class_assignments a ON m.class_id=a.class_id WHERE a.assignment_id=?
        AND m.user_id=? AND m.kind='student' AND m.ended_at IS NULL""",
        (aid, uid),
    ).fetchone()
    if not membership:
        raise missing()
    ctx.db.execute(
        "INSERT INTO assignment_roster VALUES(?,?,?,?,?)",
        (aid, uid, membership[0], "P" + secrets.token_hex(5), ctx.now),
    )


def issue(ctx, kid, title, template, max_attempts, days):
    group(ctx.db, kid, require_active=True)
    aid = identifier("A")
    due = (datetime.fromisoformat(ctx.now) + timedelta(days=days)).isoformat(timespec="seconds")
    ctx.db.execute("INSERT INTO policies VALUES(?,?,?,?,1)", (aid, ctx.now, due, max_attempts))
    ctx.db.execute("INSERT INTO class_assignments VALUES(?,?,?,?)", (aid, kid, title, template))
    for original in ASSIGNMENTS[template]:
        for key in (original, VARIANTS[original]):
            item_id = identifier("I")
            ctx.db.execute("INSERT INTO suites VALUES(?,'T1')", (item_id,))
            ctx.db.execute("INSERT INTO assignment_items VALUES(?,?,?)", (item_id, aid, key))
    for row in ctx.db.execute(
        """SELECT user_id FROM class_memberships WHERE
            class_id=? AND ended_at IS NULL AND kind='student'""",
        (kid,),
    ).fetchall():
        assign(ctx, aid, row[0])
    ctx.log("assignment.issue", aid)
    return aid


def library(db, uid, now):
    """仅取本人在读班级中已派发给自己的题。各次布置独立编号，不改全局题库。"""
    titles, groups, scopes = {}, {}, {}
    rows = db.execute(
        """SELECT a.assignment_id,a.title,k.course_id,k.label,c.title course,
               r.review_code,i.exercise_key,i.item_id
        FROM assignment_roster r JOIN class_assignments a USING(assignment_id)
        JOIN assignment_items i USING(assignment_id)
        JOIN policies p USING(assignment_id)
        JOIN teaching_classes k ON k.class_id=a.class_id JOIN courses c USING(course_id)
        JOIN class_memberships m ON m.class_id=k.class_id AND m.user_id=r.user_id
        WHERE r.user_id=? AND m.ended_at IS NULL AND m.kind='student'
        AND k.status='active' AND p.opens_at<=? ORDER BY a.rowid,i.rowid""",
        (uid, now),
    )
    for r in rows:
        aid = r["assignment_id"]
        groups.setdefault(aid, {})[r["exercise_key"]] = r["item_id"]
        titles[aid] = r["title"]
        label = " ".join(r["label"].split())
        scopes[aid] = (r["course_id"], r["course"] + " · " + label, r["review_code"])
    items, variants, assignments, assignment_of = {}, {}, {}, {}
    for aid, mapping in groups.items():
        originals = []
        for key, iid in mapping.items():
            original = ITEMS[key]
            parent = mapping[original.parent] if original.parent else None
            items[iid] = replace(original, item_id=iid, parent=parent)
            assignment_of[iid] = aid
            if parent:
                variants[parent] = iid
            else:
                originals.append(iid)
        assignments[aid] = tuple(originals)
    return Library(items, assignments, titles, variants, assignment_of, scopes)


class CampusWork(Work):
    def once(self, key, action, fields, operation):
        # 即使回执已经存在，先检查当前访问范围。
        kind, target = action.split("/", 1)
        if kind == "submit":
            item = target
        elif kind in ("hint", "ask"):
            row = self.db.execute(
                "SELECT item_id FROM submissions WHERE submission_id=? AND owner=?",
                (target, self.owner),
            ).fetchone()
            item = row[0] if row else None
        else:
            row = self.db.execute(
                """SELECT s.item_id FROM learning_rounds r JOIN submissions s
                ON s.submission_id=r.new_id WHERE r.round_id=? AND s.owner=?""",
                (target, self.owner),
            ).fetchone()
            item = row[0] if row else None
        if item not in self.library.items:
            raise missing()
        return super().once(key, action, fields, operation)


class CampusStore(Store):
    def __init__(
        self,
        directory: Path,
        *,
        clock=now_local,
        initial_password=None,
        demo=True,
        demo_logins=False,
    ):
        if demo_logins and (not demo or initial_password is not None):
            raise ValueError("独立演示库只使用自动生成的虚构账号。")
        super().__init__(
            campus_dir(directory, demo_logins) / "campus.sqlite3", clock, classroom=True
        )
        self.attempts = Attempts()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=4)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            objects = {
                r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            if objects and "campus_meta" not in objects:
                raise ValueError("目录中已有其他格式的库，拒绝改写。请换用空目录。")
            if not objects and not (initial_password or demo_logins):
                raise ValueError("首次启动需要设置管理员密码。")
            if not objects:
                sql = "\n".join(
                    p.read_text(encoding="utf-8")
                    for p in (HERE / "schema.sql", STUDENT_SCHEMA, CLASSROOM_SCHEMA)
                )
                db.executescript("BEGIN IMMEDIATE;\n" + sql)
                if not db.execute("SELECT 1 FROM campus_meta").fetchone():
                    self._bootstrap(db, initial_password, demo, demo_logins)
            meta = db.execute("SELECT scope,schema_version FROM campus_meta WHERE id=1").fetchone()
            if not meta or meta["schema_version"] != 1:
                raise ValueError("账号库版本不匹配，原库未修改。")
            self.cookie_name = "edu_campus_" + meta["scope"]
        self.ready = True

    def _initialize(self):
        if not self.ready or not self.path.is_file():
            raise RuntimeError("账号库不可用，请先恢复服务")

    def _bootstrap(self, db, initial_password, demo, demo_logins):
        # 仅在新库的初始化事务内执行。复用数据库时不重设口令、不补写名单。
        accounts = []

        def credential(account):
            if demo_logins:
                password = secrets.token_urlsafe(15)
                accounts.append(f"{account}\t{password}\n")
                return password_hash(password, account)
            return password_hash(initial_password, account) if account == "admin01" else None

        now = self.clock().isoformat(timespec="seconds")
        db.execute("INSERT INTO campus_meta VALUES(1,1,?)", (secrets.token_hex(8),))
        db.execute("INSERT INTO courses VALUES('C1','PY101','Python 程序设计')")
        admin_id = identifier("U")
        db.execute(
            """INSERT INTO users(user_id,account,display_name,role,password_hash,privileged)
            VALUES(?,'admin01','教务管理员','admin',?,1)""",
            (admin_id, credential("admin01")),
        )
        db.execute("INSERT INTO account_history VALUES('admin01',?)", (admin_id,))
        ctx = Context(db, now)
        ctx.log("campus.initialize", admin_id)
        if not demo:
            return
        for kid, code, label in (("K1", "01", "Python 一班"), ("K2", "02", "Python 二班")):
            db.execute(
                """INSERT INTO teaching_classes(class_id,course_id,term,class_code,label)
                VALUES(?,'C1','2026 秋季',?,?)""",
                (kid, code, label),
            )
        for account, display, kind, kid in [
            ("T10001", "陈老师", "teacher", "K1"),
            ("T10002", "李老师", "teacher", "K2"),
            ("202311012116", "小王", "student", "K1"),
            ("202311012117", "小李", "student", "K1"),
            ("202311012218", "小吴", "student", "K2"),
        ]:
            profile = None
            if kind == "student":
                profile = c.Academics(
                    department="计算机学院",
                    major="计算机科学",
                    grade="2023",
                    administrative_class="计科一班" if kid == "K1" else "计科二班",
                )
            obj = ctx.create_user(
                c.UserCreate(account=account, display_name=display, role=kind, profile=profile),
                password_hash=credential(account),
            )
            ctx.add(kid, obj.user_id, kind)
        for kid in ("K1", "K2"):
            issue(ctx, kid, "条件与循环 · 统计及格人数", "A3", 10, 30)
        if demo_logins:
            path = self.path.with_name(DEMO_FILE)
            try:
                with open(
                    path, "x", encoding="utf-8", opener=lambda p, flags: os.open(p, flags, 0o600)
                ) as out:
                    out.writelines(accounts)
            except FileExistsError as exc:
                raise ValueError("已有演示口令文件，拒绝覆盖。请用新的 --data-dir。") from exc

    @contextmanager
    def use(self, session, *, write=False, check_csrf=False):
        with self.connection(write=write) as (db, now):
            row, _ = current(db, session.cookie, now, "student")
            if write or check_csrf:
                check_token(session.cookie, session.csrf_token)
            yield CampusWork(db, row["user_id"], now, True, library(db, row["user_id"], now))

    def practice(self, *args):
        raise missing()

    def profile(self, *args):
        raise missing()
