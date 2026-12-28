"""本机教师回应学生提问、确认自述。反馈独立于成绩，旧窗口不能对新稿作决定。"""

from typing import Literal

from fastapi import APIRouter
from pydantic import Field
from starlette.responses import JSONResponse

from ..books.contracts import Confirmation
from ..engine.spec import need
from ..schemas import Record
from ..student.catalog import ITEMS
from ..student.schemas import Identifier
from ..student.store import Store

REPLY = "/api/teacher/reply"
REVIEW = "/api/teacher/review-explanation"


class Reply(Confirmation):
    submission_id: Identifier
    help_id: Identifier
    text: str = Field(min_length=1, max_length=500)


class Review(Confirmation):
    submission_id: Identifier
    explanation_id: Identifier
    review_rev: int = Field(ge=0)
    action: Literal["confirm", "revoke"]


class Entry(Record):
    submission_id: Identifier
    book_id: Identifier
    sid: Identifier
    title: str
    attempt_no: int
    suite_id: Identifier
    source: str
    created_at: str
    text: str


class OpenQuestion(Entry):
    help_id: Identifier


class Statement(Entry):
    explanation_id: Identifier
    old_source: str
    from_starter: bool
    rev: int
    review_rev: int
    state: Literal["pending", "confirmed", "revoked"]


class Queue(Record):
    questions: list[OpenQuestion]
    explanations: list[Statement]


class FollowupResult(Record):
    state: Literal["replied", "confirmed", "revoked"]


def stale():
    return JSONResponse(
        {"error": "学生的提交、问题或自述已更新，请刷新后重新核对。"}, status_code=409
    )


def entry(row, *, statement=False):
    data = dict(row)
    item = ITEMS[data.pop("item_id")]
    if statement:
        data["from_starter"] = bool(data["from_starter"])
    return dict(data, title=f"{item.code} {item.title}")


def followup(store: Store):
    teacher = APIRouter(tags=["联调课堂 · 教师跟进"])
    errors = {409: {"description": "提交、求助或自述修订已变化"}}

    @teacher.get("/api/teacher/follow-up", summary="待答问题和当前原稿的最新自述")
    def queue() -> Queue:
        with store.connection() as (db, _):
            questions = db.execute(
                """SELECT s.submission_id,s.item_id,s.attempt_no,s.suite_id,s.source,
                          e.book_id,e.sid,q.help_id,q.text,q.created_at
                   FROM room_questions q JOIN room_entries e ON e.submission_id=q.submission_id
                   JOIN submissions s ON s.submission_id=q.submission_id
                   WHERE q.state='open' ORDER BY q.rowid DESC"""
            )
            explanations = db.execute(
                """SELECT s.submission_id,s.item_id,s.attempt_no,s.suite_id,s.source,
                          e.book_id,e.sid,x.explanation_id,x.text,x.created_at,x.rev,x.review_rev,
                          x.state,r.old_source,r.old_id IS NULL AS from_starter
                   FROM explanations x JOIN learning_rounds r ON r.round_id=x.round_id
                   JOIN submissions s ON s.submission_id=r.new_id
                   JOIN room_entries e ON e.submission_id=s.submission_id
                   WHERE NOT EXISTS (SELECT 1 FROM submissions n WHERE n.owner=s.owner
                       AND n.item_id=s.item_id AND n.attempt_no>s.attempt_no)
                     AND NOT EXISTS (SELECT 1 FROM explanations y
                       WHERE y.round_id=x.round_id AND y.rev>x.rev)
                   ORDER BY x.state='pending' DESC,x.rowid DESC"""
            )
            return {
                "questions": [entry(row) for row in questions],
                "explanations": [entry(row, statement=True) for row in explanations],
            }

    @teacher.post(REPLY, summary="回复这份原稿对应的求助，不发布成绩", responses=errors)
    def answer(body: Reply) -> FollowupResult:
        text = body.text.strip()
        need(text, "请写下回复内容")
        with store.connection(write=True) as (db, now):
            result = db.execute(
                """UPDATE room_questions SET state='replied',reply=?,replied_at=?
                   WHERE help_id=? AND submission_id=? AND state='open'""",
                (text, now, body.help_id, body.submission_id),
            )
            if result.rowcount != 1:
                return stale()
            return {"state": "replied"}

    @teacher.post(REVIEW, summary="只确认或撤销对最新自述的认可，不改分", responses=errors)
    def review(body: Review) -> FollowupResult:
        confirm = body.action == "confirm"
        state = "confirmed" if confirm else "revoked"
        with store.connection(write=True) as (db, now):
            result = db.execute(
                """UPDATE explanations SET state=?,review_rev=review_rev+1
                   WHERE explanation_id=? AND review_rev=? AND (state='confirmed')=?
                   AND NOT EXISTS (SELECT 1 FROM explanations y
                       WHERE y.round_id=explanations.round_id AND y.rev>explanations.rev)
                   AND EXISTS (
                       SELECT 1 FROM learning_rounds r JOIN submissions s ON r.new_id=s.submission_id
                       JOIN room_entries e ON e.submission_id=s.submission_id
                       WHERE r.round_id=explanations.round_id AND s.submission_id=?
                       AND NOT EXISTS(SELECT 1 FROM submissions n WHERE n.owner=s.owner
                           AND n.item_id=s.item_id AND n.attempt_no>s.attempt_no))""",
                (state, body.explanation_id, body.review_rev, int(not confirm), body.submission_id),
            )
            if result.rowcount != 1:
                return stale()
            db.execute(
                "INSERT INTO room_reviews VALUES(?,?,?,?)",
                (body.explanation_id, body.review_rev + 1, state, now),
            )
            return {"state": state}

    return teacher
