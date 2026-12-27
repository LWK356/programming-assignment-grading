"""学生练习 API。浏览器只提供会话和本次操作的数据，不能指定提交人、用例、状态或分数。"""

from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import format_datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.security import APIKeyCookie

from . import learning, records, schemas, submissions
from .errors import Fault
from .evaluator import trial
from .store import Session, Store, login_required

PREFIX = "/api/v1"
COOKIE = "edu_session"
Cookie = Annotated[str | None, Depends(APIKeyCookie(name=COOKIE, auto_error=False))]
Key = Annotated[
    str, Header(alias="Idempotency-Key", min_length=8, max_length=100, pattern=r"^[!-~]+$")
]
Token = Annotated[str, Header(alias="X-CSRF-Token", min_length=1, max_length=256)]
ERRORS = {
    code: {"model": schemas.ErrorBody}
    for code in (400, 401, 403, 404, 409, 413, 422, 429, 500, 503)
}


def write_session(request: Request, cookie: Cookie, token: Token) -> Session:
    if any(len(request.headers.getlist(name)) > 1 for name in ("X-CSRF-Token", "Idempotency-Key")):
        raise Fault(400, "INVALID_REQUEST", "请勿重复发送校验头。")
    return Session(cookie or "", token)


Writer = Annotated[Session, Depends(write_session)]


def invalid(request: Request, exc: RequestValidationError):
    # 只回传受支持的字段名。Pydantic 默认错误还会回显原始输入。
    if request.url.path != PREFIX + "/practice/session" and not request.cookies.get(COOKIE):
        return login_required().response()
    errors = exc.errors()
    location = errors[0]["loc"]
    if "X-CSRF-Token" in location:
        return Fault(403, "CSRF_INVALID", "会话校验失败，请刷新后再操作。").response()
    if "input" in location:
        return Fault(
            422, "OUT_OF_DOMAIN", "请按本题范围提交整数列表，并检查列表长度。", "input"
        ).response()
    if "source" in location:
        return Fault(
            422, "UNSUPPORTED_SYNTAX", "请填写 1 到 3000 字的六行函数。", "source"
        ).response()
    names = {
        "Idempotency-Key",
        "cursor",
        "limit",
        "mode",
        "round_rev",
        "text",
        "expected_suite_id",
        "expected_policy_rev",
        "parent_round_id",
    }
    field = next((x for x in location if x in names), None)
    return Fault(422, "INVALID_REQUEST", "请求字段不符合约定，请检查后重试。", field).response()


def router(store: Store) -> APIRouter:
    routes = APIRouter(prefix=PREFIX, tags=["学生练习"], responses=ERRORS)

    @routes.post(
        "/practice/session", response_model=schemas.Profile, summary="创建或恢复本机练习身份"
    )
    def practice(_body: schemas.Empty, request: Request, response: Response):
        cookie, profile = store.practice(request.cookies.get(COOKIE, ""))
        expires = datetime.fromisoformat(profile["expires_at"])
        response.set_cookie(
            COOKIE,
            cookie,
            httponly=True,
            samesite="strict",
            path=PREFIX,
            expires=format_datetime(expires.astimezone(UTC), usegmt=True),
        )
        return profile

    @routes.get("/me", response_model=schemas.Profile, summary="读取当前练习身份")
    def me(cookie: Cookie):
        return store.profile(Session(cookie or ""))

    @routes.get("/courses", response_model=schemas.Courses, summary="04 我的课程")
    def courses(cookie: Cookie):
        store.profile(Session(cookie or ""))
        return {
            "items": [
                {
                    "course_id": "C1",
                    "title": "Python 程序设计",
                    "class_label": "本机练习班",
                    "role": "student",
                }
            ],
            "next_cursor": None,
        }

    @routes.get(
        "/courses/{course_id}/assignments",
        response_model=schemas.Assignments,
        summary="05 课程作业",
    )
    def course_assignments(course_id: schemas.Identifier, cookie: Cookie):
        with store.use(Session(cookie or "")) as work:
            return records.assignments(work, course_id)

    @routes.get(
        "/assignments/{assignment_id}", response_model=schemas.Assignment, summary="06 打开作业"
    )
    def assignment(assignment_id: schemas.Identifier, cookie: Cookie):
        with store.use(Session(cookie or "")) as work:
            return records.assignment(work, assignment_id)

    @routes.post("/items/{item_id}/runs", response_model=schemas.TrialResult, summary="07 试跑草稿")
    def run(item_id: schemas.Identifier, body: schemas.RunRequest, session: Writer):
        with store.use(session, check_csrf=True) as work:
            item, _ = records.schoolwork(work, item_id)
            return trial(item, body.source, body.input if body.mode == "custom" else None)

    def mutate(
        session: Session,
        key: str,
        kind: str,
        target: str,
        body: schemas.Strict,
        action: Callable,
        output: type[schemas.Strict],
    ) -> dict:
        fields = body.model_dump(exclude_unset=True)
        with store.use(session, write=True) as work:

            def apply() -> dict:
                # 响应也校验过再提交事务，避免落下一条前端无法识别的记录。
                result = action(work, target, fields)
                return output.model_validate(result).model_dump(exclude_unset=True)

            return work.once(key, f"{kind}/{target}", fields, apply)

    @routes.post(
        "/items/{item_id}/submissions",
        status_code=201,
        response_model=schemas.StudentSubmission,
        response_model_exclude_unset=True,
        summary="08 正式提交一次",
    )
    def submit(item_id: schemas.Identifier, body: schemas.Submit, session: Writer, key: Key):
        return mutate(
            session, key, "submit", item_id, body, submissions.submit, schemas.StudentSubmission
        )

    @routes.get(
        "/items/{item_id}/submissions", response_model=schemas.SubmissionPage, summary="09 本人历史"
    )
    def history(
        item_id: schemas.Identifier,
        cookie: Cookie,
        cursor: schemas.Identifier | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ):
        with store.use(Session(cookie or "")) as work:
            return records.page(work, item_id, cursor, limit)

    @routes.get(
        "/submissions/{submission_id}",
        response_model=schemas.StudentSubmission,
        response_model_exclude_unset=True,
        summary="10 回看指定版本",
    )
    def detail(submission_id: schemas.Identifier, cookie: Cookie):
        with store.use(Session(cookie or "")) as work:
            return records.detail(work, submission_id)

    @routes.get(
        "/assignments/{assignment_id}/progress",
        response_model=schemas.Progress,
        summary="24 学习进度",
    )
    def progress(assignment_id: schemas.Identifier, cookie: Cookie):
        with store.use(Session(cookie or "")) as work:
            return learning.progress(work, assignment_id)

    @routes.get(
        "/learning-rounds/{round_id}",
        response_model=schemas.Learning,
        response_model_exclude_unset=True,
        summary="25 本人学习轮次",
    )
    def read_round(round_id: schemas.Identifier, cookie: Cookie):
        with store.use(Session(cookie or "")) as work:
            return learning.view(work, round_id)

    @routes.post(
        "/learning-rounds/{round_id}/attempts",
        status_code=201,
        response_model=schemas.AttemptReceipt,
        response_model_exclude_unset=True,
        summary="26 预测、定位、自造反例或回看",
    )
    def attempt(round_id: schemas.Identifier, body: schemas.Attempt, session: Writer, key: Key):
        return mutate(
            session, key, "attempt", round_id, body, learning.attempt, schemas.AttemptReceipt
        )

    @routes.post(
        "/learning-rounds/{round_id}/explanations",
        status_code=201,
        response_model=schemas.Explanation,
        summary="27 追加修改原因，独立待教师确认",
    )
    def explain(
        round_id: schemas.Identifier, body: schemas.ExplainRequest, session: Writer, key: Key
    ):
        return mutate(
            session, key, "explain", round_id, body, learning.explain, schemas.Explanation
        )

    return routes
