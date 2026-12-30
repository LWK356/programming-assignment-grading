"""在 FastAPI 解析表单之前限制来源和实际请求体大小。"""

import logging
import re
from secrets import token_hex
from time import monotonic

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .classroom.access import LOGIN, Classroom
from .classroom.followup import REPLY, REVIEW
from .codec import decode
from .student.errors import Fault

MAX_BYTES = 1_000_000
WRITES = {LOGIN, REPLY, REVIEW, "/api/new/plan", "/api/new/scan", "/api/new/repair"}
WRITES.update(
    "/api/book/" + name
    for name in (
        "list",
        "get",
        "create",
        "grade",
        "scan",
        "suggest",
        "save",
        "publish",
        "release",
        "withdraw",
        "result",
        "csv",
    )
)
PUBLIC = {"/api/tasks", "/openapi.json", "/healthz", "/api/teacher/status", *WRITES}
log = logging.getLogger("edugrade.http")


def error(status: int, detail: str):
    return JSONResponse(status_code=status, content={"error": detail})


def from_local_browser(headers: Headers) -> bool:
    if any(value.lower() == "cross-site" for value in headers.getlist("sec-fetch-site")):
        return False
    if len(headers.getlist("host")) != 1 or len(headers.getlist("origin")) > 1:
        return False
    host = headers["host"].lower()
    match = re.fullmatch(r"(?:127\.0\.0\.1|localhost)(?::([0-9]{1,5}))?", host)
    if not match or not 1 <= int(match[1] or 80) <= 65535:
        return False
    # Vite 保留 5173 的 Host。命令行客户端通常不发 Origin。
    origin = headers.get("origin")
    return origin is None or origin.lower() == "http://" + host


async def bounded_body(
    headers: Headers, receive: Receive, *, cloud: bool = False, student: bool = False
):
    media = headers.get("content-type", "").split(";", 1)[0].strip().lower()
    size = headers.get("content-length")
    if student and size and re.fullmatch(r"[0-9]{1,10}", size) and int(size) > 65536:
        raise Fault(413, "REQUEST_TOO_LARGE", "请求不能超过 64 KB。")
    if (
        len(headers.getlist("content-type")) != 1
        or media != "application/json"
        or headers.get("content-encoding", "identity").lower() != "identity"
        or len(headers.getlist("content-length")) > 1
        or (size is not None and (not re.fullmatch(r"[0-9]{1,10}", size) or int(size) >= MAX_BYTES))
    ):
        raise ValueError("请求要用 JSON，且不超过 1MB")
    data = bytearray()
    while True:
        part = await receive()
        if part["type"] == "http.disconnect":
            return None
        if student and len(data) + len(part["body"]) > 65536:
            raise Fault(413, "REQUEST_TOO_LARGE", "请求不能超过 64 KB。")
        if len(data) + len(part["body"]) >= MAX_BYTES:
            raise ValueError("请求要用 JSON，且不超过 1MB")
        data.extend(part["body"])
        if not part.get("more_body"):
            break
    if size is not None and len(data) != int(size):
        raise ValueError("请求长度不匹配")
    try:
        obj = decode(bytes(data))
    except (ValueError, RecursionError) as exc:
        raise ValueError("请求不是合法的 JSON，或对象存在重复字段") from exc
    if not isinstance(obj, dict):
        raise ValueError("请求体须是 JSON 对象")
    if (
        cloud
        and obj.get("mode") == "model"
        and headers.getlist("x-edugrade-cloud") != ["confirmed"]
    ):
        raise ValueError("云端请求需教师确认，请核对材料允许外发及可能产生的费用")
    return bytes(data)


class LocalBoundary:
    def __init__(
        self,
        app: ASGIApp,
        cloud: bool = False,
        classroom: Classroom | None = None,
        campus: bool = False,
    ):
        self.campus = campus
        self.classroom = classroom
        self.app = app
        self.cloud = cloud

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        start, status = monotonic(), 0
        headers = Headers(scope=scope)
        path = scope["path"]
        student = path.startswith("/api/v1/") or self.campus
        request_id = token_hex(12) if student else "-"
        route = "student" if student else path if path in PUBLIC else "unknown"
        if self.campus:
            route = "campus"

        def reject(code, name, detail):
            if student:
                return Fault(code, name, detail).response()
            return error(code, detail)

        async def send_response(message: Message):
            nonlocal status, request_id
            if message["type"] == "http.response.start":
                status = message["status"]
                response_headers = MutableHeaders(scope=message)
                if student:
                    request_id = response_headers.setdefault("X-Request-ID", request_id)
                response_headers["cache-control"] = "no-store"
                response_headers["x-content-type-options"] = "nosniff"
                policy = "default-src 'none'; base-uri 'none'; frame-ancestors 'none'"
                if response_headers.get("content-type", "").startswith("text/html"):
                    policy += (
                        "; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self';"
                        " img-src 'self' data:; connect-src 'self'; form-action 'none'"
                    )
                response_headers["content-security-policy"] = policy
                response_headers["referrer-policy"] = "no-referrer"
            await send(message)

        try:
            if not from_local_browser(headers):
                return await reject(403, "FORBIDDEN", "请从本机同一端口打开网页")(
                    scope, receive, send_response
                )
            if self.classroom:
                rejected = self.classroom.gate(scope)
                if rejected is not None:
                    return await rejected(scope, receive, send_response)
            if scope["method"] not in ({"POST", "PATCH"} if self.campus else {"POST"}) or (
                path not in WRITES and not student
            ):
                return await self.app(scope, receive, send_response)
            try:
                body = await bounded_body(headers, receive, student=student, cloud=self.cloud)
            except Fault as exc:
                return await exc.response()(scope, receive, send_response)
            except ValueError as exc:
                return await reject(400, "INVALID_REQUEST", str(exc))(scope, receive, send_response)
            if body is None:
                return None
            # 按 ASGI 协议把检查过的请求交给 FastAPI，保留自动文档和类型校验。
            consumed = False

            async def replay():
                nonlocal consumed
                if consumed:
                    return await receive()
                consumed = True
                return {"type": "http.request", "body": body, "more_body": False}

            return await self.app(scope, replay, send_response)
        except Exception as exc:
            # 禁止记录请求体或异常正文，其中可能含代码、身份或 token。
            log.error("route=%s failure=%s", route, type(exc).__name__)
            if not status:
                return await reject(500, "INTERNAL_ERROR", "服务处理异常，请稍后重试")(
                    scope, receive, send_response
                )
            raise
        finally:
            log.info(
                "route=%s status=%d ms=%d request_id=%s",
                route,
                status,
                round((monotonic() - start) * 1000),
                request_id,
            )
