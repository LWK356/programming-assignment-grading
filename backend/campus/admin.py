"""人员与教学班管理。所有修改都在身份复核后与日志一同提交。"""

from typing import Annotated, Literal

from fastapi import APIRouter, Query

from ..student.catalog import ITEMS
from ..student.errors import Fault
from ..student.records import publication_time
from ..student.store import identifier
from . import contracts as c
from .auth import Admin
from .directory import (
    COUNTS,
    MEMBERS,
    OTHER_CLASS,
    USERS,
    check_rev,
    conflict,
    duplicate_class,
    forbidden,
    group,
    one,
    person,
    public,
)
from .security import password_hash

Page = Annotated[int, Query(ge=1, le=100000)]
Size = Annotated[int, Query(ge=1, le=100)]
Search = Annotated[str, Query(max_length=64)]


def page_of(db, sql, args, page, page_size, mapper=dict):
    total = db.execute("SELECT count(*) FROM (" + sql + ")", args).fetchone()[0]
    items = [
        mapper(row)
        for row in db.execute(sql + " LIMIT ? OFFSET ?", (*args, page_size, (page - 1) * page_size))
    ]
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def archive(ctx, uid, assignment_id=None):
    rows = ctx.db.execute(
        """WITH ranked AS (
           SELECT *,row_number() OVER (PARTITION BY item_id ORDER BY attempt_no DESC) position
           FROM room_visible WHERE owner=? AND (? IS NULL OR assignment_id=?)
        )
        SELECT v.course_id,a.class_id,k.label class_label,a.assignment_id,a.title,
        i.item_id,i.exercise_key,
        v.final_score score,v.comment,v.created_at at
        FROM ranked v JOIN class_assignments a USING(assignment_id)
        JOIN assignment_items i USING(assignment_id,item_id)
        JOIN teaching_classes k ON k.class_id=a.class_id
        WHERE position=1 ORDER BY v.created_at DESC,v.item_id""",
        (uid, assignment_id, assignment_id),
    )
    result = []
    for row in rows:
        record = dict(row)
        record["code"] = ITEMS[record.pop("exercise_key")].code
        record["effective"] = True
        record["at"] = publication_time(record["at"])
        result.append(record)
    return c.Archive(items=result)


def router(model):
    r = APIRouter(prefix="/api/admin", tags=["管理员"])

    @r.get("/users", response_model=c.UserPage, summary="ADM-01 搜索本校用户")
    def users(
        access: Admin,
        q: Search = "",
        role: c.Role | None = None,
        status: c.Status | None = None,
        class_id: c.Id | None = None,
        available_for: c.Id | None = None,
        enrollment_status: Literal["active", "transferred_out"] | None = None,
        page: Page = 1,
        page_size: Size = 20,
    ):
        sql = (
            USERS
            + """ WHERE (? IS NULL OR u.role=?) AND (? IS NULL OR u.status=?)
          AND (? IS NULL OR p.enrollment_status=?)
          AND (? IS NULL OR EXISTS (SELECT 1 FROM class_memberships m WHERE m.user_id=u.user_id
              AND m.class_id=? AND m.ended_at IS NULL))
          AND (? IS NULL OR (u.role IN ('teacher','student') AND u.status='active'
              AND (u.role='teacher' OR p.enrollment_status='active')
              AND NOT EXISTS (SELECT 1 FROM class_memberships m WHERE m.user_id=u.user_id
                  AND m.class_id=? AND m.ended_at IS NULL)
              AND u.user_id NOT IN ("""
            + OTHER_CLASS
            + """)))
          AND instr(lower(u.account||' '||u.display_name||' '||coalesce(p.department,'')||' '||
              coalesce(p.major,'')||' '||coalesce(p.administrative_class,'')),lower(?))>0
          ORDER BY u.account,u.user_id"""
        )
        with access.transaction() as ctx:
            if available_for is not None:
                group(ctx.db, available_for, require_active=True)
            return page_of(
                ctx.db,
                sql,
                (
                    role,
                    role,
                    status,
                    status,
                    enrollment_status,
                    enrollment_status,
                    class_id,
                    class_id,
                    available_for,
                    available_for,
                    available_for,
                    q.strip(),
                ),
                page,
                page_size,
                public,
            )

    @r.get("/users/{uid}", response_model=c.Identity, summary="ADM-02 用户身份资料")
    def detail(uid: c.Id, access: Admin):
        with access.transaction() as ctx:
            return public(person(ctx.db, uid))

    @r.post("/users", status_code=201, response_model=c.Identity, summary="ADM-03 创建单个用户")
    def create(body: c.UserCreate, access: Admin):
        value = (
            password_hash(body.initial_password.get_secret_value(), body.account)
            if body.initial_password
            else None
        )
        with access.transaction(write=True) as ctx:
            return ctx.create_user(body, value)

    @r.patch("/users/{uid}", response_model=c.Identity, summary="ADM-04 修改显示名")
    def rename(uid: c.Id, body: c.Rename, access: Admin):
        with access.transaction(write=True) as ctx:
            ctx.target(uid, body.rev)
            ctx.db.execute(
                "UPDATE users SET display_name=? WHERE user_id=?", (body.display_name, uid)
            )
            ctx.log("user.rename", uid)
            return ctx.changed(uid)

    @r.patch(
        "/users/{uid}/status", response_model=c.Identity, summary="ADM-05 启停账号并令旧会话失效"
    )
    def disable(uid: c.Id, body: c.ChangeStatus, access: Admin):
        with access.transaction(write=True) as ctx:
            target = ctx.target(uid, body.rev)
            if target["status"] == body.status:
                raise conflict("账号已经处于目标状态。")
            ctx.db.execute("UPDATE users SET status=? WHERE user_id=?", (body.status, uid))
            ctx.log("user." + body.status, uid)
            return ctx.changed(uid, revoke=True)

    @r.post(
        "/users/{uid}/reset-password",
        response_model=c.Identity,
        summary="ADM-06 设置或重置用户密码",
    )
    def reset(uid: c.Id, body: c.Reset, access: Admin):
        with access.transaction() as ctx:
            account = ctx.target(uid, body.rev)["account"]
        value = password_hash(body.new_password.get_secret_value(), account)
        with access.transaction(write=True) as ctx:
            ctx.target(uid, body.rev)
            ctx.db.execute("UPDATE users SET password_hash=? WHERE user_id=?", (value, uid))
            ctx.log("user.reset_password", uid)
            return ctx.changed(uid, revoke=True)

    @r.patch(
        "/users/{uid}/role",
        response_model=c.Identity,
        summary="ADM-07 主管调整无任课关系的教职工角色",
    )
    def role(uid: c.Id, body: c.RoleChange, access: Admin):
        with access.transaction(write=True) as ctx:
            if not ctx.actor["privileged"]:
                raise forbidden()
            target = ctx.target(uid, body.rev)
            if "student" in (body.role, target["role"]) or body.role == target["role"]:
                raise conflict("学籍不能通过角色变更。仅支持教师与普通管理员互转。")
            if ctx.db.execute(
                "SELECT 1 FROM class_memberships WHERE user_id=? AND ended_at IS NULL", (uid,)
            ).fetchone():
                raise conflict("请先解除该教师的任课关系。")
            ctx.db.execute("UPDATE users SET role=? WHERE user_id=?", (body.role, uid))
            ctx.log("user.role", uid, body.role)
            return ctx.changed(uid, revoke=True)

    @r.post(
        "/users/import",
        status_code=201,
        response_model=c.Created,
        summary="ADM-08 批量录入学生名册，整批提交",
    )
    def bulk(body: c.Import, access: Admin):
        if any(x.role != "student" or x.initial_password for x in body.items):
            raise Fault(422, "INVALID_IMPORT", "仅接收不含密码的学生名册。")
        with access.transaction(write=True) as ctx:
            result = [ctx.create_user(x) for x in body.items]
            ctx.log("user.import", "roster")
            return {"items": result}

    @r.get("/courses", response_model=c.Courses, summary="ADM-09 查课程目录")
    def courses(access: Admin):
        with access.transaction() as ctx:
            return {
                "items": [
                    dict(x) for x in ctx.db.execute("SELECT * FROM courses ORDER BY course_code")
                ]
            }

    @r.get("/classes", response_model=c.Groups, summary="ADM-10 查教学班及名册人数")
    def classes(access: Admin, course_id: c.Id | None = None):
        with access.transaction() as ctx:
            return {
                "items": [
                    dict(x)
                    for x in ctx.db.execute(
                        COUNTS + " WHERE (? IS NULL OR g.course_id=?) ORDER BY g.term,g.class_code",
                        (course_id, course_id),
                    )
                ]
            }

    @r.post(
        "/classes", response_model=c.ClassInfo, status_code=201, summary="ADM-11 在指定课程下开班"
    )
    def create_class(body: c.NewClass, access: Admin):
        with access.transaction(write=True) as ctx:
            one(ctx.db, "SELECT 1 FROM courses WHERE course_id=?", (body.course_id,))
            if ctx.db.execute(
                """SELECT 1 FROM teaching_classes WHERE course_id=? AND class_code=?
                AND campus_term(term)=campus_term(?)""",
                (body.course_id, body.class_code, body.term),
            ).fetchone():
                raise conflict("同一课程同一学期已有该班号。")
            kid = identifier("K")
            ctx.db.execute(
                """INSERT INTO teaching_classes(class_id,course_id,term,class_code,label)
                VALUES(?,?,?,?,?)""",
                (kid, body.course_id, body.term, body.class_code, body.label),
            )
            ctx.log("class.create", kid)
            return group(ctx.db, kid)

    @r.patch("/classes/{kid}", response_model=c.ClassInfo, summary="ADM-12 更名、归档或恢复教学班")
    def edit(kid: c.Id, body: c.EditClass, access: Admin):
        with access.transaction(write=True) as ctx:
            old = group(ctx.db, kid)
            check_rev(old, body.rev)
            if (
                old["status"] == "archived"
                and body.status == "active"
                and ctx.overlapping_students(kid)
            ):
                raise duplicate_class()
            ctx.db.execute(
                "UPDATE teaching_classes SET label=?,status=?,rev=rev+1 WHERE class_id=?",
                (body.label or old["label"], body.status or old["status"], kid),
            )
            ctx.log("class.update", kid, body.status)
            return group(ctx.db, kid)

    @r.get(
        "/classes/{kid}/members", response_model=c.Members, summary="ADM-13 查看当前在读与任课关系"
    )
    def members(kid: c.Id, access: Admin):
        with access.transaction() as ctx:
            group(ctx.db, kid)
            return {
                "conflicting_student_ids": ctx.overlapping_students(kid),
                "items": [
                    dict(x)
                    for x in ctx.db.execute(
                        MEMBERS
                        + " WHERE class_id=? AND ended_at IS NULL ORDER BY kind DESC,account",
                        (kid,),
                    )
                ],
            }

    @r.post(
        "/classes/{kid}/members",
        response_model=c.Membership,
        status_code=201,
        summary="ADM-14 学生同课同期限一个教学班，教师可跨班任教",
    )
    def add_member(kid: c.Id, body: c.MemberAdd, access: Admin):
        with access.transaction(write=True) as ctx:
            return ctx.add(kid, body.user_id, body.kind)

    @r.patch(
        "/memberships/{mid}", response_model=c.Membership, summary="ADM-15 结束一段在读或任课关系"
    )
    def end_member(mid: c.Id, body: c.Confirm, access: Admin):
        with access.transaction(write=True) as ctx:
            return ctx.end(mid)

    @r.post("/class-transfers", response_model=c.Moved, summary="ADM-16 校内同课同期调班，一次提交")
    def transfer(body: c.Move, access: Admin):
        with access.transaction(write=True) as ctx:
            return ctx.transfer(body)

    @r.post(
        "/students/{uid}/renumber",
        response_model=c.Identity,
        summary="ADM-17 修改登录学号，保留内部身份",
    )
    def renumber(uid: c.Id, body: c.Renumber, access: Admin):
        with access.transaction(write=True) as ctx:
            target = ctx.target(uid, body.rev, student=True)
            ctx.db.execute("INSERT INTO account_history VALUES(?,?)", (body.new_account, uid))
            ctx.db.execute("UPDATE users SET account=? WHERE user_id=?", (body.new_account, uid))
            ctx.change(uid, "student.renumber", target["account"], body.new_account)
            return ctx.changed(uid, revoke=True)

    @r.patch(
        "/students/{uid}/academic-profile",
        response_model=c.Identity,
        summary="ADM-18 更新行政班与院系资料，不改教学班",
    )
    def academics(uid: c.Id, body: c.StudentEdit, access: Admin):
        with access.transaction(write=True) as ctx:
            target = ctx.target(uid, body.rev, student=True)
            data = body.profile.model_dump(exclude_unset=True)
            if not data:
                raise Fault(422, "EMPTY_UPDATE", "请填写要变更的资料。")
            values = {k: data.get(k, target[k]) for k in c.Academics.model_fields}
            ctx.db.execute(
                """UPDATE student_profiles SET department=:department,major=:major,
                grade=:grade,administrative_class=:administrative_class WHERE user_id=:uid""",
                dict(values, uid=uid),
            )
            ctx.change(uid, "student.profile", {k: target[k] for k in data}, data)
            return ctx.changed(uid)

    @r.post(
        "/students/{uid}/transfer-out",
        response_model=c.Identity,
        summary="ADM-19 转出本校，结束在读并注销全部会话",
    )
    def leave(uid: c.Id, body: c.Leave, access: Admin):
        with access.transaction(write=True) as ctx:
            if not ctx.actor["privileged"]:
                raise forbidden()
            return ctx.leave(uid, body)

    @r.post(
        "/archive-lookups",
        response_model=c.Archive,
        summary="ADM-20 主管查阅已转出学生仍有效的发布记录",
    )
    def lookup(body: c.Lookup, access: Admin):
        with access.transaction(write=True) as ctx:
            if not ctx.actor["privileged"]:
                ctx.log("archive.lookup", "restricted", denied=True)
            else:
                row = person(ctx.db, body.user_id)
                if row["enrollment_status"] != "transferred_out":
                    raise conflict("仅受理转出本校后的档案查询。")
                result = archive(ctx, body.user_id, body.assignment_id)
                ctx.log("archive.lookup", body.user_id, body.reason)
                return result
        raise forbidden()

    @r.get(
        "/model/status", response_model=c.ModelStatus, summary="ADM-21 只读当前推理模式与最近状态"
    )
    def model_state(access: Admin):
        with access.transaction():
            info = model.teacher_status()
            enabled = info["configured"]
            state = (
                "not_configured"
                if not enabled
                else "unverified"
                if not info["attempts"]
                else "available"
                if info["ok"]
                else "degraded"
            )
            return {
                "state": state,
                "configured": enabled,
                "mode": "local" if enabled else "rules",
                "fallback": "rules",
            }

    @r.get("/model/metrics", response_model=c.Metrics, summary="ADM-22 本次启动请求与格式有效次数")
    def metrics(access: Admin):
        with access.transaction():
            info = model.teacher_status()
            return {
                "attempts": info["attempts"],
                "valid_responses": info["valid_responses"],
                "window": "process",
            }

    @r.get(
        "/audit-logs", response_model=c.Events, summary="ADM-23 按操作、人员、对象、结果筛选日志"
    )
    def logs(
        access: Admin,
        action: Search = "",
        actor_id: c.Id | None = None,
        target_id: c.Id | None = None,
        outcome: Literal["ok", "denied"] | None = None,
        page: Page = 1,
        page_size: Size = 20,
    ):
        with access.transaction() as ctx:
            return page_of(
                ctx.db,
                """SELECT * FROM audit_logs WHERE instr(action,?)>0
                AND (? IS NULL OR actor_id=?) AND (? IS NULL OR target_id=?)
                AND (? IS NULL OR outcome=?) ORDER BY rowid DESC""",
                (action, actor_id, actor_id, target_id, target_id, outcome, outcome),
                page,
                page_size,
            )

    @r.get("/audit-logs/{eid}", response_model=c.Event, summary="ADM-24 查看脱敏操作记录")
    def log(eid: c.Id, access: Admin):
        with access.transaction() as ctx:
            return dict(one(ctx.db, "SELECT * FROM audit_logs WHERE event_id=?", (eid,)))

    return r
