"""与 Q01 v0.1 06–10 一致的公开字段。额外字段一律拒绝，隐藏数据单独保存。"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")]
Revision = Annotated[int, Field(ge=1, le=2147483647)]
Source = Annotated[str, Field(min_length=1, max_length=3000)]
Value = Annotated[int, Field(ge=-1000000, le=1000000)]
Values = Annotated[list[Value], Field(max_length=100)]
Score = Annotated[int | float, Field(ge=0, le=100, allow_inf_nan=False)]
Action = Literal["publish", "return"]
State = Literal["not_started", "attempted", "passed", "unavailable", "disabled"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Empty(Strict):
    """本机体验时只接收空对象，不接收用户指定的 ID 或角色。"""


class ErrorBody(Strict):
    code: Identifier
    message: str
    request_id: Identifier
    retryable: bool
    field: str | None = None


class Profile(Strict):
    classroom: bool
    user_id: Identifier
    display_name: str
    roles: list[Literal["student"]]
    csrf_token: str
    expires_at: str


class Course(Strict):
    course_id: Identifier
    title: str
    class_label: str
    role: Literal["student"]


class Courses(Strict):
    items: list[Course]
    next_cursor: Identifier | None


class AssignmentCard(Strict):
    assignment_id: Identifier
    title: str
    state: Literal["open", "closed"]
    opens_at: str
    due_at: str


class Assignments(Strict):
    items: list[AssignmentCard]
    next_cursor: Identifier | None


class PublicCase(Strict):
    case_id: Identifier
    input: Values
    expected: int


class Item(Strict):
    item_id: Identifier
    code: Identifier
    title: str
    kind: Literal["original", "variant"]
    parent_item_id: Identifier | None
    statement: str
    input_rule: str
    starter_code: Source
    suite_id: Identifier
    policy_rev: Revision
    remaining_attempts: int
    hint_limit: int
    ask_enabled: bool
    public_cases: list[PublicCase]


class Assignment(AssignmentCard):
    course_id: Identifier
    max_attempts: Revision
    policy_rev: Revision
    note: str
    items: list[Item]


class PublicRun(Strict):
    mode: Literal["public"]
    source: Source


class CustomRun(Strict):
    mode: Literal["custom"]
    source: Source
    input: Values


RunRequest = Annotated[PublicRun | CustomRun, Field(discriminator="mode")]


class Observation(Strict):
    input: Values
    expected: int
    actual: int
    passed: bool


class TrialResult(Strict):
    mode: Literal["public", "custom"]
    results: list[Observation]
    counted: Literal[False]


class Submit(Strict):
    source: Source
    expected_suite_id: Identifier
    expected_policy_rev: Revision
    parent_round_id: Identifier | None = None


class PublicResult(Observation):
    case_id: Identifier


class Published(Strict):
    decision_id: Identifier
    submission_id: Identifier
    suite_id: Identifier
    final_score: Score
    created_at: str


class InboxItem(Published):
    course_id: Identifier
    assignment_id: Identifier
    item_id: Identifier
    attempt_no: Revision
    review_code: Identifier
    version: Revision
    comment: str
    read: bool
    effective: bool


class AnswerMessage(Strict):
    decision_id: Identifier
    submission_id: Identifier
    suite_id: Identifier
    course_id: Identifier
    assignment_id: Identifier
    item_id: Identifier
    attempt_no: Revision
    review_code: Identifier
    question: str
    comment: str
    created_at: str
    read: bool


class Inbox(Strict):
    enabled: bool
    items: list[InboxItem | AnswerMessage]
    unread: int


class Receipt(Strict):
    decision_id: Identifier
    read: Literal[True]


class PublicDecision(Strict):
    version: Revision | None = None
    decision_id: Identifier
    submission_id: Identifier
    suite_id: Identifier
    action: Action
    final_score: Score | None
    comment: str
    line: int | None = None
    created_at: str


class CodeSummary(Strict):
    submission_id: Identifier
    item_id: Identifier
    suite_id: Identifier
    submitted_at: str
    passed_count: int
    total_count: int
    provisional_score: Annotated[int, Field(ge=0, le=100)]
    status: Literal["passed", "needs_fix", "review_required"]
    probe_status: Literal["not_run", "conflict", "clear"]


class SubmissionSummary(CodeSummary):
    attempt_no: Revision


class StudentSubmission(SubmissionSummary):
    review_code: Identifier | None = None
    source: Source
    public_results: list[PublicResult]
    decisions: list[PublicDecision]
    effective_grade: Published | None
    round_id: Identifier | None = None


class SubmissionPage(Strict):
    items: list[SubmissionSummary]
    next_cursor: Identifier | None
    effective_grade: Published | None
    latest_action: Action | None


class ProgressState(Strict):
    item_id: Identifier
    round_id: Identifier | None
    submission_id: Identifier | None
    fix: State
    predict_example: State
    variant: State
    recalled: bool
    explanation_state: Literal["none", "pending", "confirmed", "revoked"]


class Progress(Strict):
    items: list[ProgressState]
    next_cursor: Identifier | None


class Challenge(Strict):
    challenge_id: Identifier
    kind: Literal["predict", "locate"]
    input: Values
    options: list[int]
    positions: list[str] = Field(default_factory=list)


class Answer(Strict):
    round_rev: Revision
    challenge_id: Identifier


class Prediction(Answer):
    kind: Literal["predict"]
    pick: Annotated[int, Field(ge=-101000000, le=101000000)] | None


class Locate(Answer):
    kind: Literal["locate"]
    positions: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=10)]], Field(min_length=1, max_length=20)
    ]


class Peek(Answer):
    kind: Literal["peek"]


class Example(Strict):
    kind: Literal["example"]
    round_rev: Revision
    input: Annotated[list[Value], Field(min_length=1, max_length=8)]


class Recall(Strict):
    kind: Literal["recall"]
    round_rev: Revision
    source_round_id: Identifier


Attempt = Annotated[Prediction | Locate | Peek | Example | Recall, Field(discriminator="kind")]


class AttemptRecord(Strict):
    attempt_id: Identifier
    kind: Literal["predict", "locate", "peek", "example", "recall"]
    seq: Revision
    verdict: Literal["pass", "wrong", "unsure", "copied", "new_fails", "same", "viewed"]
    input: Values | None = None
    answer: int | None = None
    observed: Observation | None = None
    old_actual: int | None = None
    positions: list[str] | None = None
    recalled_text: str | None = None


class AttemptReceipt(Strict):
    attempt: AttemptRecord
    round_rev: Revision
    progress: ProgressState
    next_challenge: Challenge | None


class ExplainRequest(Strict):
    round_rev: Revision
    text: Annotated[str, Field(min_length=1, max_length=120)]


class Explanation(Strict):
    explanation_id: Identifier
    round_id: Identifier
    rev: Revision
    text: str
    review_rev: int
    state: Literal["pending", "confirmed", "revoked"]


class Learning(Strict):
    round_id: Identifier
    rev: Revision
    archived: bool
    old_submission_id: Identifier | None
    new_submission_id: Identifier
    old_suite_id: Identifier | None
    new_suite_id: Identifier
    starter_rev: Identifier | None = None
    progress: ProgressState
    challenge: Challenge | None
    attempts: list[AttemptRecord]
    explanations: list[Explanation]
    variant_item_id: Identifier | None
    variant_submission_id: Identifier | None


class HintRequest(Strict):
    level: Annotated[int, Field(ge=1, le=3)]


class Hint(HintRequest):
    submission_id: Identifier
    text: str = Field(min_length=1, max_length=60)
    source: Literal["rules"]
    public_case_id: Identifier | None = None
    line: Revision | None = None


class QuestionRequest(Strict):
    text: str = Field(min_length=1, max_length=120)


class Question(QuestionRequest):
    help_id: Identifier
    submission_id: Identifier
    created_at: str
    state: Literal["open", "replied", "superseded"]
    reply: str | None = None
    replied_at: str | None = None


class Support(Strict):
    hints: list[Hint]
    requests: list[Question]
    current: bool
    open: bool
