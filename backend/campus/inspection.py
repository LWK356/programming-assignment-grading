"""教师质检。独立样例不写库，任教班只使用后端按权限读取的原稿。"""

from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Header
from pydantic import Field

from .. import schemas as api
from ..books import contracts as book
from ..books.feedback import suggest
from ..books.grading import event
from ..classroom.assessment import verify_scores
from ..codec import decode
from ..model import ModelError
from ..review import ReviewService
from ..student.errors import Fault, missing
from ..student.store import digest
from .auth import Teacher
from .directory import conflict, one
from .gradebook import Saved, VisibleBook, filtered, persist, read_book

CATALOGUE = Path(__file__).resolve().parents[1] / "data" / "legacy-tasks.json"


class Plan(book.Write):
    mode: api.Mode = "cpu"


class Scan(book.Write, api.ScanControls):
    """题面、测试和原稿均由服务端取出，客户端只确认检查工具及输入。"""


class Scanned(api.Record):
    book: VisibleBook
    report: api.ScanResponse


class Repair(book.Individual):
    token: str = Field(min_length=1, max_length=256)
    mode: Literal["manual", "model"]
    code: api.Source | None = None


def scope(access, book_id=None, rev=None, rows=()):
    # 只在内存保留会话摘要。课堂结果绑定当时的可见名册，独立样例不互通。
    return (digest(access.token), book_id, rev, tuple(sorted(rows)))


def current(access, body):
    with access.transaction() as ctx:
        raw, rows = read_book(ctx, body)
        if isinstance(body, book.Individual) and body.sid not in rows:
            raise missing()
        return filtered(raw, rows)


def check_rows(before, after):
    if set(before["students"]) != set(after):
        raise conflict("可复核名单已变化，请重新加载成绩册。")


def finish(access, body, before, action):
    # 隔离执行或等待推理期间不持有数据库事务。返回结果前再次确认身份、版本和名册。
    with access.transaction(write=True) as ctx:
        _, rows = read_book(ctx, body)
        check_rows(before, rows)
        target = rows[body.sid].submission_id if isinstance(body, book.Individual) else body.book
        ctx.log("book." + action, target)


def require_model(review, mode, consent):
    if mode == "model" and review.model.kind == "cloud" and consent != "confirmed":
        raise Fault(403, "CLOUD_CONFIRM_REQUIRED", "请核对外发内容，并在页面确认本次云端操作。")
    if mode == "model" and not review.model.name:
        raise ModelError("模型未配置")


def classroom_source(source):
    # 六行练习只含数字、运算和变量。评测副本移除个人注释，原稿保持原样。
    return "\n".join(line.partition("#")[0].rstrip() for line in source.splitlines())


def router(review: ReviewService):
    teacher = APIRouter(tags=["教师新题质检"])
    catalog = decode(CATALOGUE.read_bytes())

    @teacher.get(
        "/api/teacher/status", response_model=book.Status, summary="教师查看本进程模型状态"
    )
    def status(access: Teacher):
        return {"model": review.model.teacher_status()}

    @teacher.get("/api/tasks", response_model=api.TasksResponse, summary="教师读取演练题与模型状态")
    def tasks(access: Teacher):
        result = review.model.status()
        with access.transaction():
            return {**catalog, "model": result}

    @teacher.post("/api/new/plan", response_model=api.PlanResponse, summary="分析教师导入的演练题")
    def plan(
        body: api.PlanRequest,
        access: Teacher,
        consent: str | None = Header(
            default=None,
            alias="X-EduGrade-Cloud",
            description="只有云端模型操作需要，教师确认后传 confirmed",
        ),
    ):
        require_model(review, body.mode, consent)
        result = review.plan(body.task.model_dump(exclude_unset=True), body.mode)
        with access.transaction():
            return result

    @teacher.post(
        "/api/new/scan", response_model=api.ScanResponse, summary="教师新题质检，不写入班级"
    )
    def scan(body: api.ScanRequest, access: Teacher):
        with (
            review.staged_scan(body.model_dump(exclude_unset=True), scope=scope(access)) as report,
            access.transaction(),
        ):
            return api.ScanResponse.model_validate(report)

    @teacher.post(
        "/api/new/repair",
        response_model=api.Verified | api.Rejected,
        summary="试改本次会话的演练原稿",
    )
    def repair(
        body: api.RepairRequest,
        access: Teacher,
        consent: str | None = Header(
            default=None,
            alias="X-EduGrade-Cloud",
            description="只有云端模型操作需要，教师确认后传 confirmed",
        ),
    ):
        require_model(review, body.mode, consent)
        result = review.repair(body.token, body.id, body.mode, body.code, scope=scope(access))
        with access.transaction():
            return result

    classroom = APIRouter(prefix="/api/book", tags=["任教班质检"])

    @classroom.post(
        "/grade",
        response_model=Saved,
        response_model_exclude_unset=True,
        summary="按提交时版本核对原测，不覆盖分数",
    )
    def grade(body: book.Grade, access: Teacher):
        if not body.trusted:
            raise Fault(422, "CONFIRM_REQUIRED", "请确认仅复核可信来源的课堂练习。")
        with access.transaction() as ctx:
            data = filtered(*read_book(ctx, body))
            key = one(
                ctx.db,
                "SELECT exercise_key FROM assignment_items WHERE item_id=?",
                (data["practice"]["item_id"],),
            )[0]
        verify_scores(data, exercise_key=key)
        finish(access, body, data, "grade")
        return Saved(book=data)

    @classroom.post(
        "/plan", response_model=api.PlanResponse, summary="分析本次布置的题目，不发学生名单"
    )
    def book_plan(
        body: Plan,
        access: Teacher,
        consent: str | None = Header(
            default=None,
            alias="X-EduGrade-Cloud",
            description="只有云端模型操作需要，教师确认后传 confirmed",
        ),
    ):
        data = current(access, body)
        require_model(review, body.mode, consent)
        result = review.plan(data["task"], body.mode)
        finish(access, body, data, "plan")
        return result

    @classroom.post(
        "/scan",
        response_model=Scanned,
        response_model_exclude_unset=True,
        summary="核查任教班原稿，保存证据并锁定本组，不改初分",
    )
    def book_scan(body: Scan, access: Teacher):
        before = current(access, body)
        batch = body.model_dump(exclude={"book", "rev"})
        batch["task"] = before["task"]
        batch["students"] = {k: classroom_source(v) for k, v in before["students"].items()}
        key = scope(access, body.book, body.rev + 1, before["students"])
        with (
            review.staged_scan(batch, scope=key) as report,
            access.transaction(write=True) as ctx,
        ):
            raw, rows = read_book(ctx, body)
            check_rows(before, rows)
            raw["practice"]["frozen"] = True
            raw["report"] = {k: v for k, v in report.items() if k != "token"}
            raw["reviewConfig"] = {k: batch[k] for k in ("tools", "probes", "exclude")}
            raw["run"] += 1
            event(raw, "教师质检", f"{len(rows)} 份")
            persist(ctx, raw)
            ctx.log("book.scan", body.book)
            return Scanned(book=filtered(raw, rows), report=report)

    @classroom.post(
        "/repair",
        response_model=api.Verified | api.Rejected,
        summary="对本组指定原稿试改并复验，不改原稿和成绩",
    )
    def book_repair(
        body: Repair,
        access: Teacher,
        consent: str | None = Header(
            default=None,
            alias="X-EduGrade-Cloud",
            description="只有云端模型操作需要，教师确认后传 confirmed",
        ),
    ):
        data = current(access, body)
        require_model(review, body.mode, consent)
        result = review.repair(
            body.token,
            body.sid,
            body.mode,
            body.code,
            scope=scope(access, body.book, body.rev, data["students"]),
        )
        finish(access, body, data, "repair")
        return result

    @classroom.post(
        "/suggest",
        response_model=book.Suggestion,
        response_model_exclude_unset=True,
        summary="按指定原稿生成候选评语，教师决定是否使用",
    )
    def book_suggest(
        body: book.Suggest,
        access: Teacher,
        consent: str | None = Header(
            default=None,
            alias="X-EduGrade-Cloud",
            description="只有云端模型操作需要，教师确认后传 confirmed",
        ),
    ):
        data = current(access, body)
        require_model(review, body.mode, consent)
        result = suggest(review, data, body.sid, body.mode)
        finish(access, body, data, "suggest")
        return result

    teacher.include_router(classroom)
    return teacher
