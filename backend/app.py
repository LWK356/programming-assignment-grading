"""四个教师端接口。只管 HTTP 转换，实际的业务流程在 review.py。"""

import json
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException

from . import schemas as api
from .boundary import LocalBoundary, error
from .model import LocalModel, ModelError
from .review import ReviewService

CATALOG = Path(__file__).with_name("data") / "legacy-tasks.json"

# 文档列出的 400 格式包含参数错误。避免对前端额外暴露默认的 422 错误结构。
ERRORS = {
    400: {"model": api.Error, "description": "参数、评测条件或报告状态不符合约定"},
    403: {"model": api.Error, "description": "本机 Host 与 Origin 不匹配"},
    "4XX": {"model": api.Error, "description": "地址或方法不正确"},
    500: {"model": api.Error, "description": "服务异常"},
}
MODEL_ERRORS = {502: {"model": api.Error, "description": "本机模型不可用或协议不匹配"}}


def _invalid_request(request: Request, exc: RequestValidationError):
    detail = exc.errors()[0]
    loc = detail["loc"]
    field = loc[1] if len(loc) > 1 else ""
    if field == "task" and len(loc) > 2:
        return error(400, "请核对题包的函数、测试、参考解和输入域格式")
    messages = {
        "task": "请上传作业",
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


def create_app(model: LocalModel | None = None) -> FastAPI:
    app = FastAPI(
        title="EduGrade 教师端复查",
        version="0.1.0",
        description="赛前本机联调。先 plan，再确认并 scan，最后用对应 token 和 id 试改。",
        responses=ERRORS,
        docs_url=None,
        redoc_url=None,
        redirect_slashes=False,
    )
    app.add_middleware(LocalBoundary)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    service = ReviewService(model or LocalModel())
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    app.state.review = service

    @app.exception_handler(HTTPException)
    async def routing_error(_request, exc):
        if exc.status_code in (404, 405):
            return error(404, "没有这个地址")
        return error(exc.status_code, "请求不符合接口约定")

    @app.exception_handler(ValueError)
    async def business_error(_request, exc):
        return error(400, str(exc))

    @app.exception_handler(ModelError)
    async def upstream_error(_request, exc):
        return error(502, str(exc))

    @app.get("/api/tasks", response_model=api.TasksResponse, summary="读取本机模型状态和旧演示题")
    def tasks():
        return {**catalog, "model": service.model.status()}

    # 普通 def 端点让框架在线程池执行阻塞工作，保持事件循环能及时答复忙提示。
    @app.post(
        "/api/new/plan",
        response_model=api.PlanResponse,
        responses=MODEL_ERRORS,
        summary="提出工具和输入建议，等待教师确认",
    )
    def plan(body: api.PlanRequest):
        return service.plan(body.task.model_dump(exclude_unset=True), body.mode)

    @app.post(
        "/api/new/scan",
        response_model=api.ScanResponse,
        summary="全班复查、搁置或恢复，生成一份新报告",
    )
    def scan(body: api.ScanRequest):
        # 保留教师显式设置的 null。例如 expected=null 是函数应返回 None。
        return service.scan(body.model_dump(exclude_unset=True))

    @app.post(
        "/api/new/repair",
        response_model=api.Verified | api.Rejected,
        responses=MODEL_ERRORS,
        summary="试改一份提交，用可见和独立留出测试复验",
    )
    def repair(body: api.RepairRequest):
        return service.repair(body.token, body.id, body.mode, body.code)

    return app
