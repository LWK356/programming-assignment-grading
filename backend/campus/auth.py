"""三个角色共用一次登录。每个业务请求及事务都按当前用户、当前权限判断。"""

import secrets
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, Response

from ..student.errors import Fault
from ..student.store import csrf, digest, login_required
from . import contracts as c
from .directory import Context, active, forbidden, groups_for, person, public
from .security import check_token, current, password_hash, verify
from .store import CampusStore

PERMISSIONS = {
    "student": ["courses.read_own", "assignments.submit_own", "results.read_own"],
    "teacher": [
        "classes.read_assigned",
        "assignments.issue",
        "books.review",
        "grades.publish",
        "grades.export",
    ],
    "admin": ["users.manage", "classes.manage", "model.read", "audit.read"],
}
SESSION_SECONDS = 8 * 3600


def me(ctx, token, expires):
    actor = ctx.actor
    return c.Me(
        **public(actor).model_dump(),
        teaching_classes=groups_for(ctx.db, actor),
        permissions=PERMISSIONS[actor["role"]]
        + (
            ["roles.manage", "students.transfer_out", "archive.read"] if actor["privileged"] else []
        ),
        csrf_token=csrf(token),
        expires_at=expires,
    )


@dataclass
class Access:
    store: CampusStore
    token: str
    role: str | None

    @contextmanager
    def transaction(self, *, write=False):
        with self.store.connection(write=write) as (db, now):
            row, _ = current(db, self.token, now, self.role)
            yield Context(db, now, row)


def cookie(request):
    return request.cookies.get(request.app.state.student.cookie_name, "")


def guard(role):
    def require(
        request: Request, token: Annotated[str | None, Header(alias="X-CSRF-Token")] = None
    ):
        raw = cookie(request)
        store = request.app.state.student
        with store.connection() as (db, now):
            actor, _ = current(db, raw, now)
        if len(request.headers.getlist("x-csrf-token")) != 1:
            raise Fault(403, "CSRF_INVALID", "请携带本页会话校验值。")
        check_token(raw, token)
        if role and actor["role"] != role:
            raise forbidden()
        return Access(store, raw, role)

    return require


Admin = Annotated[Access, Depends(guard("admin"))]
Teacher = Annotated[Access, Depends(guard("teacher"))]
Student = Annotated[Access, Depends(guard("student"))]
Signed = Annotated[Access, Depends(guard(None))]


def router(store):
    r = APIRouter(prefix="/api/auth", tags=["统一登录"])

    @r.post("/login", response_model=c.Me, summary="AUTH-01 使用学号、工号或管理员账号登录")
    def login(body: c.Login, request: Request, response: Response):
        store.attempts.check(body.account)
        with store.connection() as (db, _):
            before = db.execute(
                "SELECT user_id,password_hash FROM users WHERE account=?", (body.account,)
            ).fetchone()
        good = verify(body.password.get_secret_value(), before["password_hash"] if before else None)
        result = None
        with store.connection(write=True) as (db, now):
            found = db.execute(
                "SELECT user_id,password_hash FROM users WHERE account=?", (body.account,)
            ).fetchone()
            actor = person(db, found[0]) if found else None
            ctx = Context(db, now, actor)
            if not good or not actor or tuple(found) != tuple(before) or not active(actor):
                ctx.log("auth.login", "session", denied=True)
            else:
                db.execute(
                    "DELETE FROM sessions WHERE digest=? OR expires_at<=?",
                    (digest(cookie(request)), now),
                )
                token = secrets.token_urlsafe(32)
                expiry = (
                    datetime.fromisoformat(now) + timedelta(seconds=SESSION_SECONDS)
                ).isoformat()
                db.execute("INSERT INTO sessions VALUES(?,?,?)", (digest(token), ctx.uid, expiry))
                ctx.log("auth.login", "session")
                result = me(ctx, token, expiry)
                response.set_cookie(
                    store.cookie_name,
                    token,
                    max_age=SESSION_SECONDS,
                    httponly=True,
                    path="/",
                    samesite="strict",
                    secure=request.url.scheme == "https",
                )
        if not result:
            raise Fault(401, "LOGIN_FAILED", "登录失败，请核对账号与密码或联系管理员。")
        return result

    @r.get("/me", response_model=c.Me, summary="AUTH-02 恢复当前身份、可见教学班及权限")
    def profile(request: Request):
        raw = cookie(request)
        with store.connection() as (db, now):
            row, expiry = current(db, raw, now)
            headers = request.headers.getlist("X-CSRF-Token")
            if headers and headers != [csrf(raw)]:
                raise login_required()
            return me(Context(db, now, row), raw, expiry)

    @r.post("/logout", response_model=c.OK, summary="AUTH-03 退出当前会话")
    def logout(body: c.Empty, access: Signed, response: Response):
        with access.transaction(write=True) as ctx:
            ctx.db.execute("DELETE FROM sessions WHERE digest=?", (digest(access.token),))
            ctx.log("auth.logout", "session")
        response.delete_cookie(store.cookie_name, path="/", httponly=True, samesite="strict")
        return c.OK()

    @r.post("/change-password", response_model=c.OK, summary="AUTH-04 本人改密并结束所有旧会话")
    def change(body: c.ChangePassword, access: Signed, response: Response):
        with access.transaction() as ctx:
            old = ctx.db.execute(
                "SELECT password_hash FROM users WHERE user_id=?", (ctx.uid,)
            ).fetchone()[0]
            account = ctx.actor["account"]
            rev = ctx.actor["rev"]
        if not verify(body.old_password.get_secret_value(), old):
            raise Fault(403, "CHECK_PASSWORD", "原密码校验失败。")
        if body.old_password == body.new_password:
            raise Fault(422, "PASSWORD_INVALID", "新密码需与原密码不同。")
        value = password_hash(body.new_password.get_secret_value(), account)
        with access.transaction(write=True) as ctx:
            if ctx.actor["rev"] != rev:
                raise login_required()
            ctx.db.execute("UPDATE users SET password_hash=? WHERE user_id=?", (value, ctx.uid))
            ctx.changed(ctx.uid, revoke=True)
            ctx.log("auth.change_password", ctx.uid)
        response.delete_cookie(store.cookie_name, path="/", httponly=True, samesite="strict")
        return c.OK()

    return r
