"""账号模式的独立输入和公开响应。每个写入命令只接收允许改变的字段。"""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints, model_validator

from ..student.schemas import Identifier as Id

Role = Literal["student", "teacher", "admin"]
Account = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{3,32}$")]
Number = Annotated[str, StringConstraints(pattern=r"^[0-9]{5,32}$")]
Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=50, pattern=r"^[^\p{C}]+$"),
]
Info = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=60, pattern=r"^[^\p{C}]*$")
]
Revision = Annotated[int, Field(ge=1, le=2147483647)]
Password = Annotated[SecretStr, Field(min_length=10, max_length=128)]
Status = Literal["active", "disabled"]
Kind = Literal["student", "teacher"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Empty(Strict):
    pass


class OK(Strict):
    ok: bool = True


class Login(Strict):
    account: Account
    password: SecretStr = Field(min_length=1, max_length=128)


class ChangePassword(Strict):
    old_password: SecretStr = Field(min_length=1, max_length=128)
    new_password: Password


class Academics(Strict):
    department: Info = ""
    major: Info = ""
    grade: Info = ""
    administrative_class: Info = ""


class Profile(Academics):
    student_no: str
    enrollment_status: Literal["active", "transferred_out"]


class Identity(Strict):
    user_id: Id
    account: str
    display_name: str
    role: Role
    status: Status
    rev: Revision
    profile: Profile | None
    password_set: bool


class UserPage(Strict):
    items: list[Identity]
    total: int
    page: int
    page_size: int


class Course(Strict):
    course_id: Id
    course_code: str
    title: str


class Courses(Strict):
    items: list[Course]


class Group(Course):
    class_id: Id
    class_code: str
    label: str
    term: str
    status: Literal["active", "archived"]
    rev: Revision


class ClassInfo(Group):
    students: int
    teachers: int


class Groups(Strict):
    items: list[ClassInfo]


class Me(Identity):
    teaching_classes: list[Group]
    permissions: list[str]
    expires_at: str
    csrf_token: str


class UserCreate(Strict):
    account: Account
    display_name: Name
    role: Role
    profile: Academics | None = None
    initial_password: Password | None = None

    @model_validator(mode="after")
    def valid(self):
        if self.role == "student" and not self.account.isdigit():
            raise ValueError("需要数字学号")
        if self.role == "student" and len(self.account) < 5:
            raise ValueError("学号过短")
        if self.role != "student" and self.profile is not None:
            raise ValueError("非学生不能绑定学籍")
        return self


class Version(Strict):
    rev: Revision


class Rename(Version):
    display_name: Name


class ChangeStatus(Version):
    status: Status


class Reset(Version):
    new_password: Password


class RoleChange(Version):
    role: Role


class Import(Strict):
    items: list[UserCreate] = Field(min_length=1, max_length=100)


class Created(Strict):
    items: list[Identity]


class NewClass(Strict):
    course_id: Id
    term: Name
    class_code: Name
    label: Name


class EditClass(Version):
    label: Name | None = None
    status: Literal["active", "archived"] | None = None

    @model_validator(mode="after")
    def change(self):
        if not (self.label or self.status):
            raise ValueError("未修改班级")
        return self


class Membership(Strict):
    membership_id: Id
    class_id: Id
    user_id: Id
    display_name: str
    account: str
    kind: Kind
    started_at: str
    ended_at: str | None


class Members(Strict):
    items: list[Membership]
    conflicting_student_ids: list[Id] = Field(
        description="仅管理员可见，旧库中同课同期重复在读的学生，需逐一核对"
    )


class MemberAdd(Strict):
    user_id: Id
    kind: Kind


class Confirm(Strict):
    confirm: Literal[True]

    @model_validator(mode="before")
    @classmethod
    def explicit(cls, data):
        if isinstance(data, dict) and data.get("confirm") is not True:
            raise ValueError("请明确确认")
        return data


class Move(Confirm):
    membership_id: Id
    to_class_id: Id


class Moved(Strict):
    previous: Membership
    current: Membership


class Renumber(Version):
    new_account: Number


class StudentEdit(Version):
    profile: Academics


class Leave(Confirm, Version):
    reason: Literal["school_transfer"]


class Lookup(Confirm):
    user_id: Id
    reason: Literal["verified_request", "academic_review"]
    assignment_id: Id | None = None


class Published(Strict):
    course_id: Id
    class_id: Id
    class_label: str
    assignment_id: Id
    title: str
    item_id: Id
    code: str
    effective: Literal[True]
    score: int | float
    comment: str
    at: str


class Archive(Strict):
    items: list[Published]


class ModelStatus(Strict):
    mode: Literal["rules", "local", "cloud"]
    name: str
    configured: bool
    state: Literal["not_configured", "unverified", "available", "degraded"]
    fallback: Literal["rules"]


class ModelCall(Strict):
    number: int
    stage: Literal["plan", "repair", "suggest"]
    valid: bool
    ms: int | None
    prompt: int | None
    tokens: int | None
    notice: str


class Metrics(Strict):
    request_limit: int | None
    recent: list[ModelCall]
    attempts: int
    valid_responses: int
    window: Literal["process"]


class Event(Strict):
    event_id: Id
    actor_id: Id | None
    action: str
    target_id: str
    occurred_at: str
    outcome: Literal["ok", "denied"]
    reason_code: str | None


class Events(Strict):
    items: list[Event]
    total: int
    page: int
    page_size: int
