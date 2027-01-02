"""账号模式只挂载显式允许的业务路由。不接收匿名会话、共享口令、旧成绩单链接。"""

import re
import sqlite3
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles

from ..boundary import LocalBoundary
from ..model import LocalModel, ModelError
from ..pages import campus_page
from ..provider import TeacherModel
from ..review import ExpiredReport, ReviewBusy, ReviewService
from ..siliconflow import SiliconFlow
from ..student import api as student
from ..student.errors import Fault
from ..student.schemas import ErrorBody
from ..student.store import now_local
from . import admin, auth, gradebook, inspection, teaching
from .store import CampusStore, campus_dir

STATIC = Path(__file__).resolve().parents[2] / "frontend" / "dist"
ERRORS = {code: {"model": ErrorBody} for code in (400, 401, 403, 404, 409, 413, 422, 429, 500, 503)}
SAFE_STUDENT = {
    "/me/inbox",
    "/me/inbox/{decision_id}/read",
    "/assignments/{assignment_id}",
    "/items/{item_id}/runs",
    "/items/{item_id}/submissions",
    "/submissions/{submission_id}",
    "/submissions/{submission_id}/support",
    "/submissions/{submission_id}/hints",
    "/submissions/{submission_id}/help-requests",
    "/assignments/{assignment_id}/progress",
    "/learning-rounds/{round_id}",
    "/learning-rounds/{round_id}/attempts",
    "/learning-rounds/{round_id}/explanations",
}


def create_app(
    directory: Path,
    *,
    initial_password=None,
    clock=now_local,
    demo=True,
    demo_logins: bool = False,
    frontend_dist: Path | None = None,
    model: LocalModel | SiliconFlow | None = None,
):
    if model is not None and not isinstance(model, (LocalModel, SiliconFlow)):
        raise ValueError("不支持该模型适配器")
    page = campus_page(frontend_dist)
    if page and campus_dir(directory, demo_logins).resolve().is_relative_to(
        (page.parent / "assets").resolve()
    ):
        raise ValueError("请将 --data-dir 设在公开的前端资源目录之外。")
    store = CampusStore(
        directory,
        clock=clock,
        initial_password=initial_password,
        demo=demo,
        demo_logins=demo_logins,
    )
    app = FastAPI(
        title="EduGrade · 统一登录与教学班",
        version="0.6.2",
        docs_url=None,
        redoc_url=None,
        redirect_slashes=False,
        description="赛前本机虚构数据。所有业务请求使用同站 Cookie 和 X-CSRF-Token。",
    )
    app.add_middleware(LocalBoundary)
    app.state.student = store
    app.state.model = TeacherModel(model or LocalModel())
    app.state.review = ReviewService(app.state.model)
    app.include_router(auth.router(store), responses=ERRORS)
    app.include_router(admin.router(app.state.model), responses=ERRORS)
    app.include_router(teaching.router(), responses=ERRORS)
    app.include_router(gradebook.router(), responses=ERRORS)
    app.include_router(
        inspection.router(app.state.review), responses=ERRORS | {502: {"model": ErrorBody}}
    )
    # 复用受限评测和幂等检查。统一登录版的学生响应不含教师使用的稿次。
    exercise = student.router(store, campus=True)
    allowed = APIRouter()
    allowed.routes.extend(
        route
        for route in exercise.routes
        if route.path.removeprefix(student.PREFIX) in SAFE_STUDENT
    )
    app.include_router(allowed, dependencies=[Depends(auth.guard("student"))])

    @app.get("/healthz", include_in_schema=False)
    def health():
        return {"app": "EduGrade-Campus", "ok": True}

    # 只挂校园入口和编译资源。旧教师页、练习页与本地数据目录不属于这个站点。
    app.state.campus_page = page
    if page:
        app.mount("/assets", StaticFiles(directory=page.parent / "assets"), name="campus-assets")

    @app.get("/campus.html", include_in_schema=False)
    @app.get("/", include_in_schema=False)
    def panel():
        return FileResponse(page or STATIC / "index.html", media_type="text/html")

    @app.get("/ui/{asset}", include_in_schema=False)
    def file(asset: str):
        if not re.fullmatch(r"[A-Za-z0-9_-]+\.(?:css|js)", asset):
            raise Fault(404, "NOT_FOUND", "当前资源不存在。")
        source = STATIC / "ui" / asset
        if not source.is_file():
            raise Fault(404, "NOT_FOUND", "当前资源不存在。")
        return FileResponse(
            source, media_type="text/css" if asset.endswith(".css") else "text/javascript"
        )

    @app.exception_handler(Fault)
    async def fault(_request, exc):
        return exc.response()

    @app.exception_handler(ExpiredReport)
    async def report_expired(_request, _exc):
        return Fault(409, "REPORT_EXPIRED", "报告不可用，请重新质检后再试改。").response()

    @app.exception_handler(ReviewBusy)
    async def busy_review(_request, _exc):
        return Fault(503, "REVIEW_BUSY", "正在处理另一份报告，请稍后再试。").response()

    @app.exception_handler(ModelError)
    async def unavailable_model(_request, _exc):
        return Fault(
            502,
            "MODEL_UNAVAILABLE",
            str(_exc)
            if app.state.model.kind == "cloud"
            else "本机模型未返回有效结果，可改用规则或手动试改。",
        ).response()

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc):
        if request.url.path.startswith("/api/v1/"):
            return student.invalid(request, exc)
        fields = exc.errors()[0]["loc"]
        field = next(
            (
                k
                for k in fields
                if k
                in {
                    "rev",
                    "account",
                    "role",
                    "new_account",
                    "profile",
                    "display_name",
                    "password",
                    "initial_password",
                    "new_password",
                    "page",
                    "page_size",
                    "label",
                    "term",
                    "items",
                    "class_code",
                    "comment",
                    "score",
                    "confirm",
                    "reason",
                    "kind",
                    "max_attempts",
                    "days",
                }
            ),
            None,
        )
        return Fault(422, "INVALID_REQUEST", "请检查请求字段、长度和类型。", field).response()

    @app.exception_handler(HTTPException)
    async def missing_path(_request, exc):
        return Fault(404, "NOT_FOUND", "未开放此入口。").response()

    @app.exception_handler(sqlite3.IntegrityError)
    async def conflict(_request, exc):
        return Fault(409, "CONFLICT", "账号、班号或成员关系重复，未保存本次变更。").response()

    @app.exception_handler(sqlite3.Error)
    async def busy(_request, exc):
        return Fault(503, "UNAVAILABLE", "数据暂不可用，请稍后重试。").response()

    @app.exception_handler(ValidationError)
    async def internal(_request, exc):
        return Fault(500, "INTERNAL_ERROR", "记录结构异常，请联系维护人员。").response()

    @app.exception_handler(ValueError)
    async def invalid_value(request: Request, exc):
        # 只向教师展示已知的处置建议。不要把异常中的源码、输入或服务器路径回显给用户。
        if request.url.path in {"/api/new/scan", "/api/book/scan"}:
            if str(exc).startswith("参考解与教师预期冲突"):
                return Fault(
                    422, "REFERENCE_CONFLICT", "参考解与教师预期冲突，请核对用例后重试。"
                ).response()
            return Fault(
                422, "INVALID_SCAN", "请检查输入范围、参考解、检查工具和搁置清单。"
            ).response()
        return Fault(422, "INVALID_REQUEST", "请检查操作条件及输入内容。").response()

    # 描述实际的认证行为。运行时允许依赖先接收缺少的头，以便统一返回 403。
    generate_schema = app.openapi

    def contract():
        spec = generate_schema()
        auth_scheme = spec["components"]["securitySchemes"]["APIKeyCookie"]
        auth_scheme["description"] = (
            "浏览器自动携带本库的 HttpOnly Cookie。请勿硬编码名称或自行拼接。"
        )
        for path, methods in spec["paths"].items():
            if path == "/api/auth/login":
                continue
            for operation in methods.values():
                operation["security"] = [{"APIKeyCookie": []}]
                for header in operation.get("parameters", []):
                    if header["name"] == "X-CSRF-Token":
                        header.update(
                            required=True,
                            schema={"type": "string", "minLength": 1, "maxLength": 256},
                            description="来自同一页面登录或恢复身份的 csrf_token",
                        )
        return spec

    app.openapi = contract
    return app
