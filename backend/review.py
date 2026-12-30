"""教师复查工作流。根据 v8.2 openwork/api.py 重组，报告仅在当前服务进程内有效。"""

import secrets
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass

from . import planning
from .engine.checks import audit, cases
from .engine.spec import allowed, compatible, dump, need, prepare
from .model import LocalModel
from .repair import verify

MAX_REPORTS = 5
TTL = 30 * 60


class ExpiredReport(ValueError):
    """令牌已失效，或不属于当前登录会话和成绩册版本。"""


class ReviewBusy(ValueError):
    """当前只有一个评测执行槽。"""


@dataclass(frozen=True, repr=False)
class Report:
    """只给本机复验使用。响应单独组装，禁止把快照整体变成 JSON 返回。"""

    created: float
    task: dict
    tools: list[str]
    students: dict[str, str]
    visible: list[dict]
    hidden: list[dict]
    rows: list[dict]


class ReviewService:
    def __init__(self, model: LocalModel, clock: Callable[[], float] = time.monotonic):
        self.model = model
        self._clock = clock
        self._reports: dict[tuple[tuple, str], Report] = {}
        self._gate = threading.Lock()

    @contextmanager
    def _operation(self):
        # 互斥范围包括模型调用和执行器。第二个请求立即得到明确的忙提示。
        if not self._gate.acquire(blocking=False):
            raise ReviewBusy("已有操作在执行，请稍候")
        try:
            self._expire()
            yield
        finally:
            self._gate.release()

    def _expire(self):
        now = self._clock()
        self._reports = {k: r for k, r in self._reports.items() if now - r.created < TTL}

    def plan(self, task: dict, mode: str):
        with self._operation():
            return planning.plan(self.model, task, mode)

    def grade(self, task: dict, students: dict):
        with self._operation():
            s = prepare(task)
            tests, _ = cases(s, [], originals_only=True)
            return audit(s, students, ["output"], tests)["rows"]

    def draft(self, messages, schema):
        with self._operation():
            return self.model.ask(messages, schema, temp=0.2, max_tokens=450)

    def scan(self, batch: dict, *, scope: tuple = ()):
        with self.staged_scan(batch, scope=scope) as report:
            return report

    @contextmanager
    def staged_scan(self, batch: dict, *, scope: tuple = ()):
        """先产生复核证据。仅在调用方成功保存后才开放试改，冲突不挤掉旧令牌。"""
        with self._operation():
            evidence, snapshot = self._scan(batch)
            token = secrets.token_urlsafe(18)
            yield {**evidence, "token": token}
            if len(self._reports) >= MAX_REPORTS:
                self._reports.pop(next(iter(self._reports)))
            self._reports[scope, token] = snapshot

    def _scan(self, batch):
        need(batch.get("confirmed") is True, "请确认可信来源、工具和输入域")
        s = prepare(batch["task"])
        options = allowed(s)
        tools = list(dict.fromkeys(batch["tools"]))
        need("output" in tools and set(tools) <= options.keys(), "含未授权的工具")
        students = batch["students"]
        need(
            1 <= len(students) <= 200
            and all(
                1 <= len(k) <= 100 and k.strip() and len(v) <= 10000 for k, v in students.items()
            ),
            "每批需有 1 至 200 个不重名的提交，每份最多 10000 字",
        )
        probes = batch.get("probes", [])
        need(len(probes) <= 8 and all(compatible(s, x) for x in probes), "附加输入超出已确认范围")

        visible, hidden = cases(s, probes)
        excluded = batch.get("exclude", [])
        need(len(excluded) <= 96, "最多搁置 96 组补测")
        # 每次按完整请求重算。不能使用上一批的输入去搁置本题的原测或教师补测。
        keys = {dump(x) for x in excluded}
        pool = {dump(z["args"]) for z in visible if z["source"] == "补测"}
        need(keys <= pool, "只能搁置本轮自动补测")
        visible = [z for z in visible if z["source"] != "补测" or dump(z["args"]) not in keys]
        result = audit(s, students, tools, visible)

        snapshot = Report(self._clock(), s, tools, students, visible, hidden, result["rows"])
        return {
            **result,
            "known": sum("expected" in z for z in visible),
            "total": len(visible),
            "holdout": len(hidden),
            "reference": bool(s["reference"]),
            "tools": {**options, "state": "调用后状态"},
            "excluded": excluded,
            "dropped": s.get("dropped", 0),
            "original": len(s["tests"]),
            "extra": sum(z["source"] == "补测" for z in visible),
            "relations": s["relations"],
            "compare": s["compare"],
            "multiple": s["multiple"],
        }, snapshot

    def repair(
        self, token: str, sid: str, mode: str, code: str | None = None, *, scope: tuple = ()
    ):
        with self._operation():
            report = self._reports.get((scope, token))
            if report is None:
                raise ExpiredReport("报告已过期，请重新复查")
            row = next((r for r in report.rows if r["id"] == sid), None)
            need(
                row is not None and row["status"] in ("flag", "old"),
                "仅能试改有明确证据的提交",
            )
            need(
                report.hidden,
                "没有独立留出输入。先提供参考解或补充教师保留测试并重新运行",
            )
            need(mode in ("manual", "model"), "请指定修复方式")
            if mode == "manual":
                need(isinstance(code, str) and code.strip(), "请提供手动试改的完整函数")
            # 只向候选模块传递本人的源码，决不把整班提交或快照令牌交给模型。
            return verify(
                self.model,
                report.task,
                report.tools,
                report.students[sid],
                row["hits"],
                report.visible,
                report.hidden,
                mode,
                code,
            )
