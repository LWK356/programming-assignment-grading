"""统一登录学生视图。旧课堂的内部编号、评阅历史与稿次不会进入本协议。"""

from typing import Literal

from . import inbox as messages
from . import records
from .errors import missing
from .schemas import CodeSummary, Identifier, PublicResult, Score, Source, Strict
from .store import Work, digest


class CurrentGrade(Strict):
    final_score: Score
    created_at: str


class CampusSubmission(CodeSummary):
    source: Source
    public_results: list[PublicResult]
    round_id: Identifier | None = None
    effective_grade: CurrentGrade | None


class CampusPage(Strict):
    items: list[CodeSummary]
    next_cursor: Identifier | None
    effective_grade: CurrentGrade | None
    latest_action: Literal["publish"] | None


class Message(Strict):
    decision_id: Identifier
    course_id: Identifier
    assignment_id: Identifier
    item_id: Identifier
    comment: str
    created_at: str
    read: bool


class GradeMessage(Message):
    final_score: Score
    effective: Literal[True]


class ReplyMessage(Message):
    question: str


class CampusInbox(Strict):
    enabled: bool
    items: list[GradeMessage | ReplyMessage]
    unread: int


def fields(row, schema):
    # 白名单投影。后续在评测、教师或匿名课堂中新增的内部字段不会自动对学生可见。
    return {key: row[key] for key in schema.model_fields if key in row}


def grade(row):
    current = row["effective_grade"]
    return fields(current, CurrentGrade) if current else None


def detail(work: Work, submission_id: str) -> dict:
    row = records.detail(work, submission_id)
    data = fields(row, CampusSubmission)
    data["effective_grade"] = grade(row)
    return CampusSubmission.model_validate(data).model_dump(exclude_unset=True)


def page(work: Work, key: str, cursor: str | None, limit: int) -> dict:
    result = records.page(work, key, cursor, limit)
    return {
        "items": [fields(row, CodeSummary) for row in result["items"]],
        "next_cursor": result["next_cursor"],
        "effective_grade": grade(result),
        "latest_action": result["latest_action"],
    }


def visible_messages(work: Work):
    # 已读表继续使用旧库的内部键。对外只发稳定的消息标识，撤回或被替代后不可再标记。
    for row in messages.inbox(work)["items"]:
        if not row.get("effective", True):
            continue
        internal = row["decision_id"]
        public = fields(row, ReplyMessage if "question" in row else GradeMessage)
        public["decision_id"] = "M" + digest(f"campus/inbox/{work.owner}/{internal}")[:32]
        yield internal, public


def inbox(work: Work) -> dict:
    items = [public for _, public in visible_messages(work)]
    return {"enabled": True, "items": items, "unread": sum(not row["read"] for row in items)}


def mark_read(work: Work, decision_id: str) -> dict:
    for internal, public in visible_messages(work):
        if public["decision_id"] == decision_id:
            messages.mark_read(work, internal)
            return {"decision_id": decision_id, "read": True}
    raise missing()
