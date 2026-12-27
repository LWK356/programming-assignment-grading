"""显式声明 Team83 路由，保持前端字段和 OpenAPI 一致。"""

from fastapi import APIRouter

from ..engine.spec import need
from ..review import ReviewService
from ..schemas import Error
from . import contracts as api
from . import grading
from .feedback import suggest
from .store import BookStore


def routes(store: BookStore, review: ReviewService) -> APIRouter:
    router = APIRouter(tags=["教师成绩册"])
    # 省略未提供的题包字段，尤其不能给每条测试补上 after=null 或 accepted=[]。
    book = APIRouter(prefix="/api/book")
    detail = {"response_model_exclude_unset": True}

    def current(body):
        b = store.get(body.book, body.rev)
        if isinstance(body, api.Individual):
            need(body.sid in b["students"], "提交编号不存在")
        return b

    @router.get("/api/teacher/status", summary="教师台模型模式和结构化响应计数")
    def status() -> api.Status:
        return {"model": review.model.teacher_status()}

    @book.post("/list", summary="列出课程及作业统计")
    def list_books(body: api.ListBooks) -> api.Catalogue:
        return {"books": store.catalogue()}

    @book.post("/create", summary="导入独立作业，不改动原班级")
    def create(body: api.Create) -> api.Created:
        return {
            "id": store.create(body.course, body.task.model_dump(exclude_unset=True), body.students)
        }

    @book.post("/get", summary="教师读取整份作业和最新复核证据", **detail)
    def get(body: api.Read) -> api.Book:
        return store.get(body.book)

    @book.post("/grade", summary="仅按原测全班评分", **detail)
    def grade(body: api.Grade) -> api.Updated:
        b = current(body)
        grading.grade(review, b, body.trusted)
        return {"book": store.commit(b)}

    @book.post("/scan", summary="复核并保存可见证据，试改令牌仅本次返回", **detail)
    def scan(body: api.Scan) -> api.Scanned:
        b = current(body)
        batch = body.model_dump(exclude={"book", "rev"}, exclude_unset=True)
        return grading.scan(review, b, batch, store)

    @book.post(
        "/suggest",
        summary="为单份提交起草评语，不写入成绩册",
        responses={502: {"model": Error, "description": "模型不可用或响应不符合约定"}},
        **detail,
    )
    def suggestion(body: api.Suggest) -> api.Suggestion:
        b = current(body)
        result = suggest(review, b, body.sid, body.mode)
        # 如果等待模型时另一个窗口已改动批改依据，这条建议不再适用。
        if body.mode == "model":
            store.get(body.book, body.rev)
        return result

    @book.post("/save", summary="保存教师草稿，已发布成绩保持原值", **detail)
    def save(body: api.Save) -> api.Updated:
        b = current(body)
        grading.save(b, body.sid, body.score, body.comment)
        return {"book": store.commit(b)}

    @book.post("/publish", summary="确认并发布本次提交的分数与评语", **detail)
    def publish(body: api.Publish) -> api.Updated:
        b = current(body)
        grading.save(b, body.sid, body.score, body.comment)
        grading.publish(b, [body.sid])
        return {"book": store.commit(b)}

    @book.post("/release", summary="一次发布指定的已审核草稿，全部成功才保存", **detail)
    def release(body: api.Release) -> api.Updated:
        b = current(body)
        grading.publish(b, body.ids)
        return {"book": store.commit(b)}

    @book.post("/withdraw", summary="撤回单个已发布版本，保留草稿", **detail)
    def withdraw(body: api.Withdraw) -> api.Updated:
        b = current(body)
        grading.withdraw(b, body.sid)
        return {"book": store.commit(b)}

    @book.post("/result", summary="凭当前查询码读取单人成绩单")
    def result(body: api.ReceiptRequest) -> api.Receipt:
        return grading.receipt(store.get(body.book), body.key)

    @book.post("/csv", summary="导出教师成绩 CSV，不包含查询码或源码")
    def export(body: api.Read) -> api.Export:
        return {"csv": grading.csv_text(store.get(body.book))}

    router.include_router(book)
    return router
