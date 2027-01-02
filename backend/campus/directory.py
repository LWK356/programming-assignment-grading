"""在同一个 SQLite 事务里变更人员、班级与操作记录。"""

import sqlite3
import unicodedata
from dataclasses import dataclass

from ..student.errors import Fault, missing
from ..student.store import encode, identifier
from . import contracts as c

USERS = """SELECT u.user_id,u.account,u.display_name,u.role,u.status,u.privileged,u.rev,
             u.password_hash IS NOT NULL AS password_set,
             p.department,p.major,p.grade,p.administrative_class,p.enrollment_status
             FROM users u LEFT JOIN student_profiles p USING(user_id)"""
GROUPS = """SELECT k.class_id,k.class_code,k.label,k.term,k.status,k.rev,
            a.course_id,a.course_code,a.title
            FROM teaching_classes k JOIN courses a USING(course_id)"""
COUNTS = (
    """SELECT g.*,
            (SELECT count(*) FROM class_memberships m WHERE m.class_id=g.class_id
             AND m.kind='student' AND m.ended_at IS NULL) students,
            (SELECT count(*) FROM class_memberships m WHERE m.class_id=g.class_id
             AND m.kind='teacher' AND m.ended_at IS NULL) teachers
            FROM ("""
    + GROUPS
    + """) g"""
)
MEMBERS = """SELECT m.membership_id,m.class_id,m.user_id,m.kind,m.started_at,m.ended_at,
             u.display_name,u.account FROM class_memberships m JOIN users u USING(user_id)"""

# 归档只暂停访问，未结束的成员关系仍占用名额，否则恢复班级会产生双重在读。
OTHER_CLASS = """SELECT m.user_id FROM class_memberships m
    JOIN teaching_classes k USING(class_id)
    JOIN teaching_classes d ON d.class_id=? AND d.course_id=k.course_id
      AND campus_term(d.term)=campus_term(k.term)
    WHERE m.kind='student' AND m.ended_at IS NULL AND m.class_id<>d.class_id"""


def term_key(term):
    return "".join(unicodedata.normalize("NFKC", term).split()).casefold()


def duplicate_class():
    return Fault(
        409,
        "COURSE_TERM_CONFLICT",
        "同一课程、同一学期只能在一个教学班。请从原班调班，或先核对未结束的成员关系。",
    )


def conflict(message="记录已变化，请刷新后重试。"):
    return Fault(409, "CONFLICT", message)


def forbidden():
    return Fault(403, "FORBIDDEN", "当前身份无权执行此操作。")


def one(db, sql, args):
    row = db.execute(sql, args).fetchone()
    if not row:
        raise missing()
    return row


def person(db, uid):
    return one(db, USERS + " WHERE u.user_id=?", (uid,))


def public(row):
    profile = None
    if row["role"] == "student":
        profile = c.Profile(
            student_no=row["account"],
            enrollment_status=row["enrollment_status"],
            **{k: row[k] for k in c.Academics.model_fields},
        )
    return c.Identity(
        user_id=row["user_id"],
        account=row["account"],
        display_name=row["display_name"],
        role=row["role"],
        status=row["status"],
        profile=profile,
        rev=row["rev"],
        password_set=bool(row["password_set"]),
    )


def active(row):
    return row["status"] == "active" and row["enrollment_status"] != "transferred_out"


def group(db, kid, *, require_active=False):
    result = one(db, COUNTS + " WHERE g.class_id=?", (kid,))
    if require_active and result["status"] != "active":
        raise conflict("教学班已归档。")
    return dict(result)


def member(db, mid, *, require_active=False):
    result = one(db, MEMBERS + " WHERE membership_id=?", (mid,))
    if require_active and result["ended_at"]:
        raise conflict("成员关系已经结束，请刷新名单。")
    return dict(result)


def groups_for(db, row):
    return [
        dict(k)
        for k in db.execute(
            GROUPS
            + """
        JOIN class_memberships m ON k.class_id=m.class_id
        WHERE m.user_id=? AND m.kind=? AND m.ended_at IS NULL AND k.status='active'
        ORDER BY k.term,k.class_code""",
            (row["user_id"], row["role"]),
        )
    ]


def check_rev(row, rev):
    if row["rev"] != rev:
        raise conflict()


@dataclass
class Context:
    db: sqlite3.Connection
    now: str
    actor: sqlite3.Row | None = None

    def __post_init__(self):
        self.db.create_function("campus_term", 1, term_key, deterministic=True)

    def overlapping_students(self, kid):
        """旧库可能已有同课重复在读。只提示管理员核定，不能代替教务决定去留。"""
        return [
            r[0]
            for r in self.db.execute(
                """SELECT user_id FROM class_memberships
                WHERE class_id=? AND kind='student' AND ended_at IS NULL
                INTERSECT """
                + OTHER_CLASS,
                (kid, kid),
            )
        ]

    @property
    def uid(self):
        return self.actor["user_id"] if self.actor else None

    def log(self, action, target, reason=None, *, denied=False):
        event = identifier("E")
        self.db.execute(
            "INSERT INTO audit_logs VALUES(?,?,?,?,?,?,?)",
            (event, self.uid, action, target, self.now, "denied" if denied else "ok", reason),
        )
        return event

    def change(self, uid, action, old, new):
        eid = self.log(action, uid)
        self.db.execute(
            "INSERT INTO academic_changes VALUES(?,?,?,?)", (eid, uid, encode(old), encode(new))
        )

    def create_user(self, body: c.UserCreate, password_hash=None):
        if body.role == "admin" and (not self.actor or not self.actor["privileged"]):
            raise forbidden()
        uid = identifier("U")
        self.db.execute(
            """INSERT INTO users(user_id,account,display_name,role,password_hash)
                           VALUES(?,?,?,?,?)""",
            (uid, body.account, body.display_name, body.role, password_hash),
        )
        self.db.execute("INSERT INTO account_history VALUES(?,?)", (body.account, uid))
        if body.role == "student":
            self.db.execute("INSERT INTO students(owner) VALUES(?)", (uid,))
            self.db.execute(
                """INSERT INTO student_profiles
                (user_id,department,major,grade,administrative_class) VALUES(?,?,?,?,?)""",
                (uid, *(body.profile or c.Academics()).model_dump().values()),
            )
        self.log("user.create", uid)
        return public(person(self.db, uid))

    def target(self, uid, rev, *, student=False, allow_left=False):
        row = person(self.db, uid)
        if student and row["role"] != "student":
            raise missing()
        if (
            uid == self.uid
            or row["privileged"]
            or (row["role"] == "admin" and not self.actor["privileged"])
        ):
            raise forbidden()
        check_rev(row, rev)
        if row["enrollment_status"] == "transferred_out" and not allow_left:
            raise conflict("已转出本校，不能通过账号操作恢复学籍。")
        return row

    def changed(self, uid, *, revoke=False):
        self.db.execute("UPDATE users SET rev=rev+1 WHERE user_id=?", (uid,))
        if revoke:
            self.db.execute("DELETE FROM sessions WHERE user_id=?", (uid,))
        return public(person(self.db, uid))

    def add(self, kid, uid, kind):
        group(self.db, kid, require_active=True)
        row = person(self.db, uid)
        if row["role"] != kind or not active(row):
            raise conflict("成员角色不匹配，或账号当前不可用。")
        # 分班与调班共用此入口，检查和写入始终处于同一个 BEGIN IMMEDIATE 事务。
        if (
            kind == "student"
            and self.db.execute(OTHER_CLASS + " AND m.user_id=?", (kid, uid)).fetchone()
        ):
            raise duplicate_class()
        mid = identifier("M")
        self.db.execute(
            "INSERT INTO class_memberships VALUES(?,?,?,?,?,NULL)", (mid, uid, kid, kind, self.now)
        )
        self.log("membership.add", mid)
        return member(self.db, mid)

    def end(self, mid):
        member(self.db, mid, require_active=True)
        self.db.execute(
            "UPDATE class_memberships SET ended_at=? WHERE membership_id=?", (self.now, mid)
        )
        self.log("membership.end", mid)
        return member(self.db, mid)

    def transfer(self, body):
        row = member(self.db, body.membership_id, require_active=True)
        src = group(self.db, row["class_id"])
        dst = group(self.db, body.to_class_id, require_active=True)
        if (
            row["kind"] != "student"
            or src["class_id"] == dst["class_id"]
            or src["course_id"] != dst["course_id"]
            or term_key(src["term"]) != term_key(dst["term"])
        ):
            raise conflict("请选择同一课程、同一学期的另一个学生教学班。")
        previous = self.end(row["membership_id"])
        current = self.add(dst["class_id"], row["user_id"], "student")
        self.change(row["user_id"], "student.transfer", src["class_id"], dst["class_id"])
        return {"previous": previous, "current": current}

    def leave(self, uid, body):
        self.target(uid, body.rev, student=True)
        for m in self.db.execute(
            "SELECT membership_id FROM class_memberships WHERE user_id=? AND ended_at IS NULL",
            (uid,),
        ).fetchall():
            self.end(m[0])
        self.db.execute(
            "UPDATE student_profiles SET enrollment_status='transferred_out',left_at=? WHERE user_id=?",
            (self.now, uid),
        )
        self.db.execute("UPDATE users SET status='disabled' WHERE user_id=?", (uid,))
        self.change(uid, "student.transfer_out", "active", "transferred_out")
        return self.changed(uid, revoke=True)
