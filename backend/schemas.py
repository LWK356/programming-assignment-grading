"""与《教师端优先》5.1～5.5 节对齐的 HTTP 字段。跨字段业务约束由 engine.spec 校验。"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, field_validator

Compare = Literal["exact", "lower", "round2", "float01"]
Arguments = list[JsonValue]
Mode = Literal["cpu", "model"]
Domain = list[dict[str, JsonValue]]
Relations = list[list[str | int]]
StudentId = Annotated[str, Field(min_length=1, max_length=100)]
Source = Annotated[str, Field(max_length=10_000)]


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Error(Record):
    error: str


class Example(Record):
    args: Arguments = Field(min_length=1, max_length=8, description="位置参数数组")
    expected: JsonValue = Field(description="教师提供的期望输出，可为 null")
    after: JsonValue = Field(default=None, description="可选，调用后第一个参数应有的值")
    accepted: list[JsonValue] = Field(
        default_factory=list, description="可选，包含预期值的多解集合"
    )


class Task(Record):
    function: str = Field(min_length=1, max_length=60)
    title: str = Field(default="自定义题", max_length=100)
    prompt: str = Field(min_length=1, max_length=3800)
    rubric: str = Field(default="", max_length=3800)
    tests: list[Example] = Field(min_length=1, max_length=2000, description="原始测试")
    confirmed: list[Example] = Field(default_factory=list, max_length=2000, description="教师补测")
    reserve: list[Example] = Field(default_factory=list, max_length=2000, description="独立留出")
    reference: Source = ""
    compare: Compare = "exact"
    domain: Domain | None = Field(default=None, description="有序参数范围，省略时按原测推断")


class PlanRequest(Record):
    task: Task
    mode: Mode = "cpu"


class ScanControls(Record):
    tools: list[str] = Field(description="必须包含 output，其他工具由教师确认")
    confirmed: Literal[True] = Field(description="教师确认可信来源、检查工具和输入域")
    probes: list[Arguments] = Field(default_factory=list, max_length=8)
    exclude: list[Arguments] = Field(
        default_factory=list, max_length=96, description="完整搁置集合"
    )

    @field_validator("confirmed", mode="before")
    @classmethod
    def actual_checkbox(cls, value):
        if value is not True:
            raise ValueError("必须由教师明确确认")
        return value


class ScanRequest(ScanControls):
    task: Task
    students: dict[StudentId, Source] = Field(min_length=1, max_length=200)


class RepairRequest(Record):
    token: str = Field(min_length=1, max_length=256)
    id: StudentId
    mode: Literal["manual", "model"]
    code: Source | None = Field(default=None, description="手动试改时必填完整函数")


class ModelStatus(Record):
    provider: Literal["cpu", "sglang", "cloud"]
    ok: bool
    name: str
    why: str


class TasksResponse(Record):
    protocol: Literal["review-v5"]
    model: ModelStatus
    tasks: list[dict[str, JsonValue]]
    precise: list[str]
    need_value: list[str]
    none: str


class Metric(Record):
    ms: int
    prompt: int | None
    tokens: int | None
    cached: int | None


class PlanResponse(Record):
    mode: Mode
    relations: Relations
    compare: Compare
    after: bool
    summary: str
    domain: Domain
    inferred: bool
    options: dict[str, str]
    selected: dict[str, str]
    manual: list[str]
    probes: list[Arguments]
    metric: Metric | None


class Hit(Record):
    tool: str
    source: Literal["原测", "教师补测", "补测", "静态结构"]
    args: Arguments | None
    want: str
    got: str


class Checked(Record):
    id: str
    status: Literal["clear", "flag", "old"]
    hits: list[Hit]
    old: int
    failures: int


class Skipped(Record):
    id: str
    status: Literal["skip"]
    hits: list[Hit]
    note: str


class Question(Record):
    args: Arguments
    # 运行时 Counter 返回元组，SQLite 中的 JSON 读回来是等价的二元素数组。
    distribution: list[Annotated[tuple[str, int], Field(strict=False)]]
    split: int


class Counts(Record):
    clear: int
    flag: int
    old: int
    skip: int


class EvidenceReport(Record):
    rows: list[Checked | Skipped]
    questions: list[Question]
    disagreements: int
    counts: Counts
    known: int
    total: int
    holdout: int
    reference: bool
    tools: dict[str, str]
    excluded: list[Arguments]
    dropped: int
    original: int
    extra: int
    relations: Relations
    compare: Compare
    multiple: bool


class ScanResponse(EvidenceReport):
    token: str = Field(description="只与这份报告配套。重新扫描后用新值")


class Round(Record):
    turn: int
    n: int
    valid: int
    issue: list[Hit] | str


class Verified(Record):
    ok: Literal[True]
    trace: list[Round]
    message: str
    code: str
    reason: str
    diff: str


class Rejected(Record):
    ok: Literal[False]
    trace: list[Round]
    message: str
