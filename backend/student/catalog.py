"""赛前示例题库。历史版本只追加，已使用的套题不能原地改写。"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Exercise:
    item_id: str
    code: str
    title: str
    statement: str
    function: str
    argument: str
    variable: str
    condition: str
    low: int
    high: int
    public: tuple[tuple[int, ...], ...]
    hidden: tuple[tuple[int, ...], ...]
    parent: str | None = None

    @property
    def starter(self) -> str:
        return (
            f"def {self.function}({self.argument}):\n"
            "    n = 0\n"
            f"    for {self.variable} in {self.argument}:\n"
            f"        if {self.variable} {self.condition}:\n"
            "            n += 1\n"
            "    return n"
        )

    @property
    def input_rule(self) -> str:
        return (
            f"输入 {self.low} 到 {self.high} 之间的整数列表，允许空列表。"
            "自定义试跑最多 100 个整数。"
        )

    def reference(self, values: list[int] | tuple[int, ...]) -> int:
        match self.code:
            case "Q01":
                return sum(x >= 60 for x in values)
            case "Q02":
                return sum(x for x in values if x > 0)
            case "Q03":
                return sum(x % 2 == 0 for x in values)
            case "V01":
                return sum(x >= 99 for x in values)
            case "V02":
                return sum(x for x in values if x < 0)
            case "V03":
                return sum(x % 3 == 0 for x in values)
            case _:
                raise RuntimeError("没有该题的参考规则")

    def cases(self, suite: str) -> tuple[tuple[int, ...], ...]:
        if suite == "T1":
            return self.public + self.hidden
        if self.code == "Q01" and suite == "T2":
            return self.public + self.hidden + ((100,),)
        raise RuntimeError("未知的测试版本")


# 沿用 Q01 联调稿 A3 / I1。附加练习另列，避免改变首次读题内容。
TITLES = {"A3": "Python 练习 · 条件与循环", "A4": "Python 练习 · 累加与取模"}
ASSIGNMENTS = {"A3": ("I1",), "A4": ("I2", "I3")}
ITEMS = {
    item.item_id: item
    for item in (
        Exercise(
            "I1",
            "Q01",
            "统计及格人数",
            "统计列表中成绩不低于 60 分的人数。",
            "count_pass",
            "scores",
            "s",
            "> 60",
            0,
            100,
            ((70, 80), (59, 60, 85), ()),
            ((56,), (60, 60)),
        ),
        Exercise(
            "I2",
            "Q02",
            "累加正数",
            "计算列表中所有正数的总和，忽略零和负数。",
            "sum_pos",
            "nums",
            "x",
            "> 0",
            -1000000,
            1000000,
            ((1, 2), (-2, 4, 6), ()),
            ((-5, 0), (3, 0, 3)),
        ),
        Exercise(
            "I3",
            "Q03",
            "统计偶数",
            "统计列表中可以被 2 整除的整数个数。",
            "count_even",
            "nums",
            "x",
            "% 2 != 0",
            -1000000,
            1000000,
            ((1, 2), (2, 4, 5), ()),
            ((0,), (7,)),
        ),
        Exercise(
            "V1",
            "V01",
            "统计免邮订单",
            "订单金额满 99 元免邮。统计可免邮的订单数。",
            "count_free",
            "orders",
            "x",
            "> 99",
            0,
            1000000,
            ((120,), (98, 99, 105), ()),
            ((0, 88), (99, 99)),
            "I1",
        ),
        Exercise(
            "V2",
            "V02",
            "累加负数",
            "求所有负数的总和。",
            "sum_neg",
            "nums",
            "x",
            "< 0",
            -1000000,
            1000000,
            ((-1,), (-4, 6, -2), ()),
            ((2,), (-5, -8)),
            "I2",
        ),
        Exercise(
            "V3",
            "V03",
            "统计 3 的倍数",
            "统计列表中可以被 3 整除的整数个数。",
            "count_three",
            "nums",
            "x",
            "% 3 != 0",
            -1000000,
            1000000,
            ((3,), (2, 3, 6), ()),
            ((0,), (4, 7)),
            "I3",
        ),
    )
}
VARIANTS = {item.parent: item.item_id for item in ITEMS.values() if item.parent}
ASSIGNMENT_OF = {
    key: assignment
    for assignment, members in ASSIGNMENTS.items()
    for member in members
    for key in (member, VARIANTS[member])
}


@dataclass(frozen=True)
class Library:
    """一次请求能用的作业与题目。旧练习使用默认题库，账号模式按名册构建。"""

    items: dict[str, Exercise]
    assignments: dict[str, tuple[str, ...]]
    titles: dict[str, str]
    variants: dict[str, str]
    assignment_of: dict[str, str]
    # 班级布置编号 -> (课程编号、展示名、匿名批改编号)
    scopes: dict[str, tuple[str, str, str]]


DEFAULT = Library(ITEMS, ASSIGNMENTS, TITLES, VARIANTS, ASSIGNMENT_OF, {})
