"""错误只带公开提示，不夹带异常堆栈、输入值或学生身份。"""

from secrets import token_hex

from starlette.responses import JSONResponse


class Fault(Exception):
    def __init__(self, status: int, code: str, message: str, field: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.field = field

    def response(self) -> JSONResponse:
        data = {
            "code": self.code,
            "message": str(self),
            "request_id": token_hex(12),
            "retryable": self.status in (429, 500, 503),
        }
        if self.field:
            data["field"] = self.field
        return JSONResponse(
            data, status_code=self.status, headers={"X-Request-ID": data["request_id"]}
        )


def missing() -> Fault:
    return Fault(404, "NOT_FOUND", "找不到这条记录或没有查看权限。")


def stale_round() -> Fault:
    return Fault(409, "ROUND_STALE", "学习记录已更新，请刷新后再操作。")
