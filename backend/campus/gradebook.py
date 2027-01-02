"""只允许任教班教师读写关联的课堂册。独立导入报告、旧查询码不写入班级。"""

from typing import Literal

from fastapi import APIRouter
from pydantic import Field

from ..books import contracts as book
from ..books import grading
from ..books.store import dump_book
from ..classroom import followup
from ..codec import decode
from ..student.errors import missing
from ..student.schemas import Observation, Score
from . import contracts as c
from .auth import Teacher
from .directory import check_rev, conflict, one
from .teaching import check_class, find_assignment


class Publication(book.Draft):
    version: int


class EffectiveGrade(c.Strict):
    attempt_no: int
    score: Score


class SubmissionReview(c.Strict):
    """只供任课教师复核。只读取补测差异，绝不加载整组隐藏用例。"""

    submission_id: c.Id
    review_code: c.Id
    attempt_no: int
    current_grade: EffectiveGrade | None = Field(
        description="同一学生同一题当前生效的稿次和成绩，跨组、跨测试版本；未发布时为空"
    )
    submitted_at: str
    suite_id: c.Id
    status: Literal["passed", "needs_fix", "review_required"]
    probe_status: Literal["not_run", "conflict", "clear"]
    probe: Observation | None = Field(description="额外补测的首个差异，仅供教师核查")


class VisibleBook(book.Book):
    published: dict[str, Publication]
    reviews: dict[str, SubmissionReview]


class Saved(c.Strict):
    book: VisibleBook


class CatalogueRow(book.Summary):
    assignment_id: c.Id
    assignment_title: str
    opens_at: str
    due_at: str
    suite_id: str
    volume: int
    review_required_count: int
    class_id: c.Id
    item_id: c.Id
    rev: int


class Catalogue(c.Strict):
    books: list[CatalogueRow]


class RosterEntry(c.Strict):
    user_id: c.Id
    display_name: str
    account: str
    review_code: str
    originals: int
    submitted_items: int
    enrolled: bool


class Expected(c.Strict):
    items: list[RosterEntry]


# 一次操作中授权与成绩变更共用一个事务。只包含资格有效的任教关系。
SCOPED = """FROM books b JOIN room_books r ON r.book_id=b.id
    JOIN class_assignments a ON a.assignment_id=r.assignment_id
    JOIN teaching_classes k ON a.class_id=k.class_id
    JOIN class_memberships m ON m.class_id=k.class_id
    WHERE m.user_id=? AND m.kind='teacher' AND m.ended_at IS NULL AND k.status='active'"""
ENTRIES = """ FROM room_entries e JOIN submissions s ON s.submission_id=e.submission_id
    JOIN student_profiles p ON p.user_id=s.owner
    JOIN assignment_items i ON i.item_id=s.item_id
    JOIN class_assignments a ON a.assignment_id=i.assignment_id
    JOIN teaching_classes k ON k.class_id=a.class_id
    JOIN class_memberships m ON m.class_id=k.class_id """
CONDITION = """m.user_id=? AND m.ended_at IS NULL AND m.kind='teacher' AND k.status='active'
    AND p.enrollment_status='active'"""


def read_book(ctx, body):
    row = one(ctx.db, "SELECT b.id,b.rev,b.body " + SCOPED + " AND b.id=?", (ctx.uid, body.book))
    if body.rev is not None:
        check_rev(row, body.rev)
    raw = dict(decode(row["body"]), id=row["id"], rev=row["rev"])
    rows = ctx.db.execute(
        """WITH current AS (
           SELECT owner, item_id, attempt_no, final_score,
             row_number() OVER (PARTITION BY owner ORDER BY attempt_no DESC) position
           FROM room_visible WHERE item_id=(SELECT item_id FROM room_books WHERE book_id=?)
        )
           SELECT e.sid,s.submission_id,s.attempt_no,s.submitted_at,s.suite_id,s.status,
                  g.attempt_no current_attempt,g.final_score current_score,
                  r.review_code,json_extract(s.summary,'$.probe_status') probe_status,
                  CASE WHEN s.status='review_required'
                       THEN json_extract(s.private_evidence,'$.conflict') END probe"""
        + ENTRIES
        + """ JOIN assignment_roster r ON r.assignment_id=a.assignment_id AND r.user_id=s.owner
              LEFT JOIN current g ON g.owner=s.owner AND g.item_id=s.item_id AND g.position=1
              WHERE """
        + CONDITION
        + " AND e.book_id=?",
        (body.book, ctx.uid, body.book),
    )
    allowed = {}
    for item in rows:
        values = dict(item)
        sid = values.pop("sid")
        attempt, score = values.pop("current_attempt"), values.pop("current_score")
        values["current_grade"] = (
            EffectiveGrade(attempt_no=attempt, score=score) if attempt is not None else None
        )
        if values["probe"] is not None:
            values["probe"] = decode(values["probe"])
        allowed[sid] = SubmissionReview(**values)
    if not allowed:
        raise missing()
    return raw, allowed


def filtered(raw, allowed):
    data = dict(raw)
    for key in ("students", "auto", "marks", "published", "versions"):
        data[key] = {sid: value for sid, value in raw.get(key, {}).items() if sid in allowed}
    data["published"] = {
        sid: {k: v for k, v in item.items() if k != "key"}
        for sid, item in data["published"].items()
    }
    data["history"] = [h for h in raw["history"] if h["who"] in allowed]
    data["reviews"] = allowed
    # 转校后旧报告的分布、数量也会携带已不可见行的信息，整份报告待重新生成。
    if data["report"] and {r["id"] for r in data["report"]["rows"]} != set(allowed):
        data["report"] = None
        data["reviewConfig"] = None
    return data


def update(access, body, action):
    with access.transaction(write=True) as ctx:
        raw, allowed = read_book(ctx, body)
        recipients = body.ids if action == "release" else [body.sid]
        if not set(recipients).issubset(allowed):
            raise missing()
        if action in ("save", "publish"):
            grading.save(raw, body.sid, body.score, body.comment)
        if action in ("publish", "release"):
            grading.publish(raw, recipients)
        elif action == "withdraw":
            grading.withdraw(raw, body.sid)
        persist(ctx, raw)
        if action != "save":
            # 同一事务按写入后的发布状态读取。前一稿可能在另一个冻结组或测试版本下。
            _, allowed = read_book(ctx, book.Read(book=body.book, rev=raw["rev"]))
        for sid in set(recipients):
            ctx.log("book." + action, allowed[sid].submission_id)
        return Saved(book=filtered(raw, allowed))


def persist(ctx, raw):
    changed = ctx.db.execute(
        "UPDATE books SET body=?,rev=rev+1 WHERE id=? AND rev=?",
        (dump_book(raw), raw["id"], raw["rev"]),
    )
    if changed.rowcount != 1:
        raise conflict()
    raw["rev"] += 1


def router():
    r = APIRouter(tags=["任教班复核"])

    @r.get(
        "/api/teacher/assignments/{aid}/roster",
        response_model=Expected,
        summary="本次应交名单与每人的原题提交份数",
    )
    def expected(aid: c.Id, access: Teacher):
        with access.transaction() as ctx:
            find_assignment(ctx, aid)
            rows = ctx.db.execute(
                """SELECT u.user_id,u.display_name,u.account,r.review_code,
                EXISTS(SELECT 1 FROM class_memberships m WHERE m.user_id=u.user_id AND
                  m.kind='student' AND m.class_id=a.class_id AND m.ended_at IS NULL) enrolled,
                (SELECT count(*) FROM submissions s JOIN assignment_items i USING(item_id)
                 WHERE s.owner=u.user_id AND i.assignment_id=r.assignment_id AND s.parent_round_id IS NULL) originals,
                (SELECT count(DISTINCT s.item_id) FROM submissions s JOIN assignment_items i USING(item_id)
                 WHERE s.owner=u.user_id AND i.assignment_id=r.assignment_id AND s.parent_round_id IS NULL) submitted_items
                FROM assignment_roster r JOIN users u ON r.user_id=u.user_id
                JOIN student_profiles p ON p.user_id=u.user_id JOIN class_assignments a USING(assignment_id)
                WHERE r.assignment_id=? AND p.enrollment_status='active' ORDER BY account""",
                (aid,),
            )
            return {"items": [dict(x, enrolled=bool(x["enrolled"])) for x in rows]}

    @r.post("/api/book/list", response_model=Catalogue, summary="任教班成绩册列表")
    def books(body: book.ListBooks, access: Teacher):
        with access.transaction() as ctx:
            # 先按任课范围限定，再只计算本校可复核行的统计；不向前端发送全班原稿。
            rows = ctx.db.execute(
                """SELECT b.id,b.rev,a.assignment_id,a.class_id,r.item_id,r.suite_id,r.volume,
              a.title assignment_title,pol.opens_at,pol.due_at,
              count(*) FILTER (WHERE s.status='review_required') review_required_count,
              json_extract(b.body,'$.course') course,json_extract(b.body,'$.task.title') title,
              json_extract(b.body,'$.source') source, count(e.sid) n,
              count(json_extract(b.body,'$.auto.'||e.sid||'.score')) graded,
              count(json_extract(b.body,'$.marks.'||e.sid)) reviewed,
              count(json_extract(b.body,'$.published.'||e.sid)) released,
              CASE WHEN json_array_length(b.body,'$.report.rows')=count(e.sid)
                THEN json_extract(b.body,'$.report.counts.flag') END flag
              FROM books b JOIN room_books r ON r.book_id=b.id
              JOIN room_entries e ON e.book_id=b.id JOIN submissions s USING(submission_id)
              JOIN student_profiles p ON p.user_id=s.owner
              JOIN class_assignments a ON a.assignment_id=r.assignment_id
              JOIN policies pol ON pol.assignment_id=a.assignment_id
              JOIN teaching_classes k ON k.class_id=a.class_id
              JOIN class_memberships m ON m.class_id=k.class_id WHERE """
                + CONDITION
                + " GROUP BY b.id ORDER BY b.rowid DESC",
                (ctx.uid,),
            )
            return {"books": [dict(x) for x in rows]}

    @r.post(
        "/api/book/get",
        response_model=VisibleBook,
        response_model_exclude_unset=True,
        summary="读取任教班内可复核的课堂册",
    )
    def load(body: book.Read, access: Teacher):
        with access.transaction() as ctx:
            return filtered(*read_book(ctx, body))

    @r.post(
        "/api/book/save",
        response_model=Saved,
        response_model_exclude_unset=True,
        summary="保存草稿",
    )
    def save(body: book.Save, access: Teacher):
        return update(access, body, "save")

    @r.post(
        "/api/book/publish",
        response_model=Saved,
        response_model_exclude_unset=True,
        summary="按稿发布",
    )
    def publish(body: book.Publish, access: Teacher):
        return update(access, body, "publish")

    @r.post(
        "/api/book/release",
        response_model=Saved,
        response_model_exclude_unset=True,
        summary="批量发布已确认草稿",
    )
    def release(body: book.Release, access: Teacher):
        return update(access, body, "release")

    @r.post(
        "/api/book/withdraw",
        response_model=Saved,
        response_model_exclude_unset=True,
        summary="撤回当前发布版本",
    )
    def withdraw(body: book.Withdraw, access: Teacher):
        return update(access, body, "withdraw")

    @r.post("/api/book/csv", response_model=book.Export, summary="导出任教班匿名成绩并留痕")
    def export(body: book.Read, access: Teacher):
        with access.transaction(write=True) as ctx:
            csv = grading.csv_text(filtered(*read_book(ctx, body)), include_attempts=True)
            ctx.log("book.csv", body.book)
            return {"csv": csv}

    @r.get(
        "/api/teacher/follow-up",
        response_model=followup.Queue,
        summary="当前任教班的待回答问题和最新自述",
    )
    def questions(access: Teacher, class_id: c.Id):
        with access.transaction() as ctx:
            check_class(ctx, class_id)
            cols = """SELECT s.submission_id,e.book_id,e.sid,s.attempt_no,s.suite_id,s.source,
                      i.exercise_key item_id,"""
            questions = ctx.db.execute(
                cols
                + "q.help_id,q.created_at,q.text"
                + ENTRIES
                + "JOIN room_questions q ON q.submission_id=s.submission_id WHERE "
                + CONDITION
                + " AND a.class_id=? AND q.state='open' ORDER BY q.rowid DESC",
                (ctx.uid, class_id),
            )
            statements = ctx.db.execute(
                cols
                + """x.explanation_id,r.old_source,r.old_id IS NULL from_starter,
                x.rev,x.review_rev,x.state,x.created_at,x.text"""
                + ENTRIES
                + """JOIN learning_rounds r ON r.new_id=s.submission_id
                JOIN explanations x ON x.round_id=r.round_id WHERE """
                + CONDITION
                + """ AND a.class_id=? AND NOT EXISTS (SELECT 1 FROM submissions n WHERE n.owner=s.owner
                    AND n.item_id=s.item_id AND n.attempt_no>s.attempt_no)
                AND NOT EXISTS (SELECT 1 FROM explanations y WHERE y.round_id=x.round_id AND y.rev>x.rev)
                ORDER BY x.rowid DESC""",
                (ctx.uid, class_id),
            )
            return {
                "questions": [followup.entry(q) for q in questions],
                "explanations": [followup.entry(x, statement=True) for x in statements],
            }

    @r.post(
        "/api/teacher/reply",
        response_model=followup.FollowupResult,
        summary="只回复任教班指定原稿的求助",
    )
    def reply(body: followup.Reply, access: Teacher):
        with access.transaction(write=True) as ctx:
            one(
                ctx.db,
                "SELECT 1" + ENTRIES + " WHERE " + CONDITION + " AND s.submission_id=?",
                (ctx.uid, body.submission_id),
            )
            if not body.text.strip():
                raise ValueError("empty")
            changed = ctx.db.execute(
                """UPDATE room_questions SET state='replied',reply=?,replied_at=?
                WHERE submission_id=? AND help_id=? AND state='open'""",
                (body.text.strip(), ctx.now, body.submission_id, body.help_id),
            )
            if changed.rowcount != 1:
                raise conflict()
            ctx.log("teacher.reply", body.submission_id)
            return {"state": "replied"}

    @r.post(
        "/api/teacher/review-explanation",
        response_model=followup.FollowupResult,
        summary="确认或撤销本人任教班的最新自述",
    )
    def review(body: followup.Review, access: Teacher):
        with access.transaction(write=True) as ctx:
            one(
                ctx.db,
                "SELECT 1" + ENTRIES + " WHERE " + CONDITION + " AND s.submission_id=?",
                (ctx.uid, body.submission_id),
            )
            state = "confirmed" if body.action == "confirm" else "revoked"
            changed = ctx.db.execute(
                """UPDATE explanations SET state=?,review_rev=review_rev+1
                WHERE explanation_id=? AND review_rev=? AND (state='confirmed')=?
                AND NOT EXISTS(SELECT 1 FROM explanations y WHERE y.round_id=explanations.round_id AND y.rev>explanations.rev)
                AND EXISTS(SELECT 1 FROM learning_rounds r JOIN submissions s ON s.submission_id=r.new_id
                    WHERE r.round_id=explanations.round_id AND s.submission_id=?
                    AND NOT EXISTS(SELECT 1 FROM submissions n WHERE n.owner=s.owner
                        AND n.item_id=s.item_id AND n.attempt_no>s.attempt_no))""",
                (
                    state,
                    body.explanation_id,
                    body.review_rev,
                    int(state == "revoked"),
                    body.submission_id,
                ),
            )
            if changed.rowcount != 1:
                raise conflict()
            ctx.db.execute(
                "INSERT INTO room_reviews VALUES(?,?,?,?)",
                (body.explanation_id, body.review_rev + 1, state, ctx.now),
            )
            ctx.log("teacher." + state, body.submission_id)
            return {"state": state}

    return r
