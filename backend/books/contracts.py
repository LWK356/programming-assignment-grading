"""Team83 教师成绩册的 HTTP 字段。沿用质检题包，明确区分写入、草稿和发布。"""

from typing import Annotated, Literal

from pydantic import Field, StrictBool, field_validator

from ..schemas import (
    Arguments,
    EvidenceReport,
    Hit,
    Metric,
    Record,
    ScanRequest,
    ScanResponse,
    Source,
    StudentId,
    Task,
)

BookId = Annotated[str, Field(min_length=1, max_length=80)]
Revision = Annotated[int, Field(gt=0)]
Score = Annotated[int | float, Field(ge=0, le=100, allow_inf_nan=False)]


class ListBooks(Record):
    # Team83 desk.js 在刷新列表时会附加当前作业和版本。列表本身不依赖它们。
    book: BookId | None = None
    rev: Revision | None = None


class Read(Record):
    book: BookId
    rev: Revision | None = None


class Write(Record):
    book: BookId
    rev: Revision


class Create(Record):
    course: str = Field(min_length=1, max_length=60)
    task: Task
    students: dict[StudentId, Source] = Field(min_length=1, max_length=200)


class Grade(Write):
    trusted: StrictBool = Field(description="教师确认来源可信、运行环境隔离，必须为 true")


class Scan(Write, ScanRequest):
    """复查现有作业。原题、原测和学生版本不可替换。"""


class Individual(Write):
    sid: StudentId


class Suggest(Individual):
    mode: Literal["rule", "model"]


class Review(Individual):
    score: Score
    comment: str = Field(max_length=1200)


class Save(Review):
    confirm: StrictBool = False

    @field_validator("confirm")
    @classmethod
    def draft_only(cls, v):
        if v:
            raise ValueError("保存草稿不能发布")
        return v


class Confirmation(Record):
    confirm: StrictBool = Field(description="教师明确确认才会执行，必须为 true")

    @field_validator("confirm")
    @classmethod
    def require_confirm(cls, v):
        if not v:
            raise ValueError("请先确认本次操作")
        return v


class Publish(Review, Confirmation):
    pass


class Release(Write, Confirmation):
    ids: list[StudentId] = Field(min_length=1, max_length=200)


class Withdraw(Individual, Confirmation):
    pass


class ReceiptRequest(Record):
    book: BookId
    key: str = Field(min_length=1, max_length=256)


class Receipt(Record):
    """单人成绩单只有这七个字段，永远不复用教师端 Book 的返回结构。"""

    student: str
    course: str
    title: str
    score: Score
    feedback: str
    at: str
    version: Revision


class Auto(Record):
    passed: int | None
    total: int
    score: Score | None
    note: str
    hits: list[Hit]


class Draft(Record):
    score: Score
    comment: str
    at: str


class Published(Draft):
    key: str
    version: Revision


class Event(Record):
    at: str
    kind: str
    who: str
    score: Score | None = None
    version: Revision | None = None


class ReviewConfig(Record):
    tools: list[str]
    probes: list[Arguments]
    exclude: list[Arguments]


class Created(Record):
    id: BookId


class Summary(Created):
    course: str
    title: str
    source: str
    n: int
    graded: int
    reviewed: int
    released: int
    flag: int | None


class Catalogue(Record):
    books: list[Summary]


class Practice(Record):
    item_id: str
    suite_id: str
    frozen: bool = False


class Book(Created):
    practice: Practice | None = None
    rev: Revision
    course: str
    task: Task
    students: dict[StudentId, Source]
    source: str
    created: str
    auto: dict[str, Auto]
    marks: dict[str, Draft]
    published: dict[str, Published]
    versions: dict[str, int] = Field(default_factory=dict)
    history: list[Event]
    report: EvidenceReport | None
    reviewConfig: ReviewConfig | None = None
    run: int


class Updated(Record):
    book: Book


class Scanned(Updated):
    report: ScanResponse


class Suggestion(Record):
    mode: Literal["rule", "model"]
    text: str
    model: str | None = None
    metric: Metric | None = None


class Export(Record):
    csv: str


class TeacherProvider(Record):
    name: str
    provider: Literal["cpu", "sglang", "cloud"]
    configured: bool
    ok: bool
    why: str
    attempts: int
    valid_responses: int
    request_limit: int | None


class Status(Record):
    model: TeacherProvider
