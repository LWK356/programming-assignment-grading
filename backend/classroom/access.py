"""本机演示用教师口令。两种站点分开，cookie 跟主机走，不能只换端口当隔离。"""

import secrets
from pathlib import Path

from fastapi import Depends, FastAPI, Response
from fastapi.security import APIKeyCookie
from pydantic import Field
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, RedirectResponse

from ..schemas import Error, Record
from .cookies import cookie_name

HERE = Path(__file__).resolve().parent
LOGIN = "/api/teacher/login"
COOKIE = "edu_room_teacher"


class Credentials(Record):
    code: str = Field(min_length=1, max_length=80)


class LoginResult(Record):
    ok: bool


def denied():
    return JSONResponse({"error": "仅限已解锁的本机教师工作台。"}, status_code=403)


class Classroom:
    """只在启动进程内保留口令和教师凭证，绝不放进 URL、SQLite、日志或学生响应。"""

    def __init__(self):
        self.code = secrets.token_hex(6)
        self._token = secrets.token_urlsafe(32)
        self.scope = ""

    def gate(self, scope):
        request = Request(scope)
        path = scope["path"]
        if path == "/healthz":
            return None
        student = path in ("/student", "/student.html") or path.startswith(("/api/v1/", "/assets/"))
        if request.url.hostname == "127.0.0.1":
            if path == "/":
                return RedirectResponse("/student.html")
            return None if student else denied()
        if student:
            return denied()
        if path in ("/teacher/login", "/teacher/login.js", LOGIN):
            return None
        name = cookie_name(request.cookies, COOKIE, self.scope)
        if not secrets.compare_digest(request.cookies.get(name, "").encode(), self._token.encode()):
            if path in ("/", "/teacher", "/teacher/new"):
                return RedirectResponse("/teacher/login", status_code=303)
            return denied()
        if path == "/":
            return RedirectResponse("/teacher")
        return None

    def install(self, app: FastAPI):
        self.scope = app.state.student.room_scope

        @app.get("/teacher/login", include_in_schema=False)
        def landing():
            return FileResponse(HERE / "login.html", media_type="text/html")

        @app.get("/teacher/login.js", include_in_schema=False)
        def script():
            return FileResponse(HERE / "login.js", media_type="text/javascript")

        @app.get("/teacher/follow-up", include_in_schema=False)
        def student_requests():
            return FileResponse(HERE / "followup.html", media_type="text/html")

        @app.get("/teacher/follow-up.js", include_in_schema=False)
        def student_script():
            return FileResponse(HERE / "followup.js", media_type="text/javascript")

        @app.post(
            LOGIN,
            summary="在 localhost 使用本次启动口令解锁教师工作台",
            response_model=LoginResult,
            responses={
                400: {"model": Error},
                403: {"model": Error, "description": "口令错误或未使用教师站点"},
                "4XX": {"model": Error},
            },
        )
        def unlock(body: Credentials, request: Request, response: Response):
            if not secrets.compare_digest(body.code.strip().encode(), self.code.encode()):
                return denied()
            name = cookie_name(request.cookies, COOKIE, self.scope, self._token)
            response.set_cookie(name, self._token, httponly=True, samesite="strict", path="/")
            return {"ok": True}

        # gate 在处理请求体之前执行鉴权。此依赖将同一约束展示给接口使用者。
        return Depends(
            APIKeyCookie(
                name=COOKIE,
                scheme_name="TeacherCookie",
                auto_error=False,
                description="仅 localhost。先 POST /api/teacher/login，保留服务签发的 Cookie，多课堂时名称可带后缀。",
            )
        )
