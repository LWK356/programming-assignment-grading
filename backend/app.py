"""EduGrade 本机联调入口。教师复查与学生练习共享 HTTP 边界，业务数据分别管理。"""

import json
import sqlite3
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from starlette.exceptions import HTTPException

from . import schemas as api
from .books.routes import routes
from .books.store import DEFAULT_DATA, BookStore
from .boundary import LocalBoundary, error
from .classroom.access import Classroom
from .classroom.delivery import prepare_room
from .classroom.followup import followup
from .cloud import CloudModel
from .model import LocalModel, ModelError
from .pages import DIST, install_pages
from .preview import UI, mount_preview
from .provider import TeacherModel
from .review import ReviewService
from .student import api as student
from .student.errors import Fault
from .student.store import Store, now_local

CATALOG = Path(__file__).with_name("data") / "legacy-tasks.json"

# 文档列出的 400 格式包含参数错误。避免对前端额外暴露默认的 422 错误结构。
ERRORS = {
    400: {"model": api.Error, "description": "参数、评测条件或报告状态不符合约定"},
    403: {"model": api.Error, "description": "本机 Host 与 Origin 不匹配"},
    "4XX": {"model": api.Error, "description": "地址或方法不正确"},
    500: {"model": api.Error, "description": "服务异常"},
}
MODEL_ERRORS = {502: {"model": api.Error, "description": "模型不可用或协议不匹配"}}


def _invalid_request(request: Request, exc: RequestValidationError):
    if request.url.path.startswith(student.PREFIX + "/"):
        return student.invalid(request, exc)
    detail = exc.errors()[0]
    loc = detail["loc"]
    field = loc[1] if len(loc) > 1 else ""
    if field == "task" and len(loc) > 2:
        return error(400, "请核对题包的函数、测试、参考解和输入域格式")
    messages = {
        "task": "请上传作业",
        "book": "请选择作业",
        "rev": "需要最新的作业版本号，请刷新",
        "confirm": "请核对并确认本次操作",
        "trusted": "请确认代码来源可信且处于隔离练习环境",
        "score": "请填写 0 至 100 的分数",
        "sid": "提交编号不存在",
        "ids": "请确认发布范围",
        "course": "课程名需要 1 至 60 字",
        "comment": "评语最长 1200 字",
        "key": "请使用当前有效的成绩单链接",
        "confirmed": "请确认可信来源、工具和输入域",
        "tools": "含未授权的工具",
        "students": "每批需有 1 至 200 个不重名的提交，每份最多 10000 字",
        "probes": "附加输入超出已确认范围",
        "exclude": "最多搁置 96 组补测",
        "token": "报告已过期，请重新复查",
        "id": "仅能试改有明确证据的提交",
        "mode": "请指定修复方式" if request.url.path.endswith("/repair") else "未知分析方式",
        "code": "请提供不超过 10000 字的完整函数",
    }
    return error(400, messages.get(field, "请求参数不符合接口约定"))


def create_app(
    model: LocalModel | CloudModel | None = None,
    *,
    data_dir: Path | None = None,
    student_db: Path | None = None,
    clock: Callable[[], datetime] = now_local,
    pages: Path | None = DIST,
    preview_dir: Path | None = None,
    classroom: Classroom | None = None,
) -> FastAPI:
    app = FastAPI(
        title="EduGrade 教师成绩册与学生练习 · Team83",
        version="0.3.0",
        description="赛前本机联调。独立质检不入库。成绩册写操作需使用最新 rev，发布须教师确认。",
        docs_url=None,
        redoc_url=None,
        redirect_slashes=False,
    )
    if classroom and (student_db is not None or isinstance(model, CloudModel)):
        raise ValueError("联调课堂使用专用数据库，只支持离线模式")
    app.add_middleware(LocalBoundary, cloud=isinstance(model, CloudModel), classroom=classroom)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    service = ReviewService(TeacherModel(model or LocalModel()))
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    app.state.review = service
    app.state.books = BookStore(data_dir or DEFAULT_DATA, classroom=bool(classroom))
    app.state.student = Store(
        app.state.books.file if classroom else student_db, clock, classroom=bool(classroom)
    )
    auth = []
    if classroom:
        prepare_room(app.state.books, app.state.student)
        auth.append(classroom.install(app))
    teacher = APIRouter(dependencies=auth)
    if classroom:
        teacher.include_router(followup(app.state.student), responses=ERRORS)
    teacher.include_router(routes(app.state.books, service), responses=ERRORS)
    if pages is not None:
        install_pages(app, pages)
    mount_preview(app, service.model, preview_dir or UI, classroom=bool(classroom))

    @app.get("/healthz", include_in_schema=False)
    def health():
        return {"ok": True, "app": "EduGrade-Team83"}

    app.include_router(student.router(app.state.student))

    @app.exception_handler(Fault)
    async def student_error(_request, exc):
        return exc.response()

    @app.exception_handler(HTTPException)
    async def routing_error(_request, exc):
        if _request.url.path.startswith(student.PREFIX + "/"):
            return Fault(404, "NOT_FOUND", "没有这个地址。").response()
        if exc.status_code in (404, 405):
            return error(404, "没有这个地址")
        return error(exc.status_code, "请求不符合接口约定")

    @app.exception_handler(sqlite3.Error)
    async def database_error(_request, exc):
        if _request.url.path.startswith(student.PREFIX + "/"):
            return Fault(500, "INTERNAL_ERROR", "数据未保存，请稍后重试。").response()
        if getattr(exc, "sqlite_errorcode", None) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            return error(500, "成绩册暂时被占用，请先刷新核对再重试")
        return error(500, "成绩册读写失败，请保留数据库并检查存储目录")

    @app.exception_handler(ValidationError)
    async def invalid_record(_request, _exc):
        if _request.url.path.startswith(student.PREFIX + "/"):
            return Fault(500, "INTERNAL_ERROR", "练习记录格式异常，请联系教师。").response()
        # 内部结构异常可能含原稿、成绩和凭据，不能把异常详情序列化给页面。
        return error(500, "记录结构不符合约定，请保留原文件并检查版本")

    @app.exception_handler(ValueError)
    async def business_error(_request, exc):
        if _request.url.path.startswith(student.PREFIX + "/"):
            return Fault(400, "INVALID_REQUEST", "请求不符合接口约定。").response()
        return error(400, str(exc))

    @app.exception_handler(ModelError)
    async def upstream_error(_request, exc):
        return error(502, str(exc))

    @teacher.get(
        "/api/tasks",
        response_model=api.TasksResponse,
        responses=ERRORS,
        summary="读取本机模型状态和旧演示题",
    )
    def tasks():
        return {**catalog, "model": service.model.status()}

    # 普通 def 端点让框架在线程池执行阻塞工作，保持事件循环能及时答复忙提示。
    @teacher.post(
        "/api/new/plan",
        response_model=api.PlanResponse,
        responses=ERRORS | MODEL_ERRORS,
        summary="提出工具和输入建议，等待教师确认",
    )
    def plan(body: api.PlanRequest):
        return service.plan(body.task.model_dump(exclude_unset=True), body.mode)

    @teacher.post(
        "/api/new/scan",
        response_model=api.ScanResponse,
        responses=ERRORS,
        summary="全班复查、搁置或恢复，生成一份新报告",
    )
    def scan(body: api.ScanRequest):
        # 保留教师显式设置的 null。例如 expected=null 是函数应返回 None。
        return service.scan(body.model_dump(exclude_unset=True))

    @teacher.post(
        "/api/new/repair",
        response_model=api.Verified | api.Rejected,
        responses=ERRORS | MODEL_ERRORS,
        summary="试改一份提交，用可见和独立留出测试复验",
    )
    def repair(body: api.RepairRequest):
        return service.repair(body.token, body.id, body.mode, body.code)

    app.include_router(teacher)
    return app
