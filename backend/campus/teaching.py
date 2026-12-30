"""三端的班级衔接。课程按在读关系展示，成绩按本人归属与当前发布状态展示。"""

from typing import Literal

from fastapi import APIRouter
from pydantic import Field

from ..student import records
from ..student.errors import missing
from ..student.schemas import AssignmentCard
from ..student.store import Work
from . import contracts as c
from .admin import archive
from .auth import Student, Teacher
from .directory import MEMBERS, groups_for, one
from .store import assign, issue, library


class MyClass(c.Group):
    role: Literal["student"] = "student"
    class_label: str


class Mine(c.Strict):
    items: list[MyClass]
    next_cursor: None = None


class ClassCards(c.Strict):
    items: list[AssignmentCard]
    next_cursor: None = None


class Issue(c.Confirm):
    template: Literal["A3", "A4"]
    title: c.Name
    max_attempts: int = Field(default=10, ge=1, le=100)
    days: int = Field(default=30, ge=1, le=365)


class Supplement(c.Confirm):
    user_id: c.Id


class Issued(c.Strict):
    assignment_id: c.Id
    class_id: c.Id
    title: str
    due_at: str
    expected: int
    submitted: int
    submissions: int


class MyWork(c.Strict):
    items: list[Issued]


class Roster(c.Strict):
    items: list[c.Membership]


def check_class(ctx, kid):
    one(
        ctx.db,
        """SELECT 1 FROM teaching_classes k JOIN class_memberships m USING(class_id)
        WHERE k.class_id=? AND k.status='active' AND m.user_id=? AND m.kind='teacher'
        AND m.ended_at IS NULL""",
        (kid, ctx.uid),
    )


def find_assignment(ctx, aid):
    row = one(
        ctx.db,
        """SELECT a.class_id,a.assignment_id,a.title,p.due_at FROM class_assignments a
        JOIN policies p USING(assignment_id) WHERE a.assignment_id=?""",
        (aid,),
    )
    check_class(ctx, row["class_id"])
    return row


def stats(ctx, aid):
    row = find_assignment(ctx, aid)
    totals = ctx.db.execute(
        """SELECT count(DISTINCT s.owner) submitted,count(*) submissions
        FROM submissions s JOIN assignment_items i USING(item_id)
        WHERE i.assignment_id=? AND s.parent_round_id IS NULL""",
        (aid,),
    ).fetchone()
    n = ctx.db.execute(
        "SELECT count(*) FROM assignment_roster WHERE assignment_id=?", (aid,)
    ).fetchone()[0]
    return Issued(**dict(row), expected=n, **dict(totals))


def router():
    r = APIRouter(tags=["教学衔接"])

    @r.get("/api/v1/courses", response_model=Mine, summary="我的教学班，无成员清单或人数")
    def courses(access: Student):
        with access.transaction() as ctx:
            return {
                "items": [dict(k, class_label=k["label"]) for k in groups_for(ctx.db, ctx.actor)]
            }

    @r.get(
        "/api/v1/courses/{course_id}/assignments",
        response_model=ClassCards,
        summary="指定教学班中已派给本人的作业",
    )
    def cards(course_id: c.Id, class_id: c.Id, access: Student):
        with access.transaction() as ctx:
            if not any(
                g["course_id"] == course_id and g["class_id"] == class_id
                for g in groups_for(ctx.db, ctx.actor)
            ):
                raise missing()
            work = Work(ctx.db, ctx.uid, ctx.now, True, library(ctx.db, ctx.uid, ctx.now))
            rows = ctx.db.execute(
                """SELECT p.* FROM class_assignments a JOIN policies p USING(assignment_id)
                WHERE a.class_id=? ORDER BY a.rowid DESC""",
                (class_id,),
            )
            return {
                "items": [
                    records.card(work, row)
                    for row in rows
                    if row["assignment_id"] in work.library.assignments
                ]
            }

    @r.get(
        "/api/v1/me/archive",
        response_model=c.Archive,
        summary="本人在本校仍有效的成绩和已发布评价，含转班前",
    )
    def history(access: Student):
        with access.transaction() as ctx:
            return archive(ctx, ctx.uid)

    @r.get(
        "/api/teacher/classes/{kid}/members",
        response_model=Roster,
        summary="任教班的在读学生，包括尚未提交的同学",
    )
    def roster(kid: c.Id, access: Teacher):
        with access.transaction() as ctx:
            check_class(ctx, kid)
            return {
                "items": [
                    dict(x)
                    for x in ctx.db.execute(
                        MEMBERS
                        + " WHERE m.class_id=? AND kind='student' AND m.ended_at IS NULL ORDER BY account",
                        (kid,),
                    )
                ]
            }

    @r.get(
        "/api/teacher/classes/{kid}/assignments",
        response_model=MyWork,
        summary="任教班作业，人数与原稿数分开",
    )
    def tasks(kid: c.Id, access: Teacher):
        with access.transaction() as ctx:
            check_class(ctx, kid)
            return {
                "items": [
                    stats(ctx, row[0])
                    for row in ctx.db.execute(
                        "SELECT assignment_id FROM class_assignments WHERE class_id=? ORDER BY rowid DESC",
                        (kid,),
                    )
                ]
            }

    @r.post(
        "/api/teacher/classes/{kid}/assignments",
        response_model=Issued,
        status_code=201,
        summary="任课教师按当前名册开放练习",
    )
    def open_task(kid: c.Id, body: Issue, access: Teacher):
        with access.transaction(write=True) as ctx:
            check_class(ctx, kid)
            return stats(
                ctx, issue(ctx, kid, body.title, body.template, body.max_attempts, body.days)
            )

    @r.post(
        "/api/teacher/assignments/{aid}/supplement",
        response_model=Issued,
        summary="为新入班学生补派",
    )
    def supplement(aid: c.Id, body: Supplement, access: Teacher):
        with access.transaction(write=True) as ctx:
            row = find_assignment(ctx, aid)
            if row["due_at"] <= ctx.now:
                raise missing()
            assign(ctx, aid, body.user_id)
            ctx.log("assignment.supplement", aid)
            return stats(ctx, aid)

    return r
