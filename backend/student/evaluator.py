"""只提取六行模板中的数字、变量和操作符。任何原始代码都不会交给解释器执行。"""

import keyword
import operator
import re
from dataclasses import dataclass

from ..engine.policy import reserved_name
from .catalog import Exercise
from .errors import Fault

COMPARISONS = {
    ">": operator.gt,
    ">=": operator.ge,
    "<": operator.lt,
    "<=": operator.le,
    "==": operator.eq,
    "!=": operator.ne,
}
NAME = r"([a-zA-Z_][a-zA-Z0-9_]*)"
NUMBER = r"(-?[0-9]+)"
INIT = re.compile(rf"    {NAME} *= *{NUMBER}")
LOOP = re.compile(rf"    for +{NAME} +in +{NAME} *:")
CONDITION = re.compile(rf"        if +{NAME} *(?:% *([0-9]+) *)?(>=|<=|>|<|==|!=) *{NUMBER} *:")
UPDATE = re.compile(rf"            {NAME} *(\+=|-=) *(-?[0-9]+|[a-zA-Z_][a-zA-Z0-9_]*)")


@dataclass(frozen=True)
class Template:
    initial: int
    modulo: int | None
    op: str
    threshold: int
    sign: int
    step: int | None

    def accepts(self, value: int) -> bool:
        operand = value % self.modulo if self.modulo else value
        return COMPARISONS[self.op](operand, self.threshold)

    def calculate(self, values: tuple[int, ...] | list[int]) -> int:
        count = self.initial
        for x in values:
            if self.accepts(x):
                count += self.sign * (x if self.step is None else self.step)
        return count


def syntax(message: str) -> Fault:
    return Fault(422, "UNSUPPORTED_SYNTAX", message, "source")


def integer(token: str) -> int:
    digits = token.removeprefix("-")
    if len(digits) > 7 or (len(digits) > 1 and digits.startswith("0")) or int(digits) > 1000000:
        raise syntax("请使用绝对值不超过 1000000 且没有多余前导零的整数。")
    return int(token)


def parse(item: Exercise, source: str, *, historical: bool = False) -> Template:
    if len(source) > 3000 or "\x00" in source:
        raise syntax("请使用不超过 3000 字的六行模板。")
    lines = []
    indents: set[str] = set()
    for line in source.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        raw = line.partition("#")[0].rstrip(" \t")
        if raw:
            indents.update(raw[: len(raw) - len(raw.lstrip(" \t"))])
        code = raw.replace("\t", "    ")
        if code:
            lines.append(code)
    # 历史记录按提交时的模板解释。新原稿避免编辑器与教师复验的缩进宽度不同。
    if not historical and len(indents) > 1:
        raise syntax("请统一使用每层四个空格或一个 Tab 缩进，不要混用。")
    signature = f"{item.function}({item.argument})"
    header = rf"def +{item.function} *\( *{item.argument} *\) *:"
    if not lines or not re.fullmatch(header, lines[0]):
        raise syntax(f"请保留函数签名 def {signature}:")
    if len(lines) == 5 and not lines[-1].strip().startswith("return"):
        raise syntax("请检查六行模板的最后一行，缺少返回语句。")
    if len(lines) != 6:
        raise syntax("仅支持题目给出的六行函数模板，可以另加注释和空行。")
    init = INIT.fullmatch(lines[1])
    loop = LOOP.fullmatch(lines[2])
    condition = CONDITION.fullmatch(lines[3])
    update = UPDATE.fullmatch(lines[4])
    if not init:
        raise syntax("初始化语句需缩进 4 个空格，并给累加器赋一个整数。")
    if not loop or loop[2] != item.argument:
        raise syntax(f"循环语句需缩进 4 个空格，并遍历 {item.argument}。")
    total, variable = init[1], loop[1]
    if not historical and any(reserved_name(x) for x in (total, variable)):
        raise syntax("变量名与教师复验的保留名冲突，请改用 n、count 等普通变量名。")
    if len({total, variable, item.argument}) != 3 or any(
        keyword.iskeyword(x) or x == "__debug__" for x in (total, variable)
    ):
        raise syntax("请使用不同的合法变量名。")
    if not condition or condition[1] != variable:
        raise syntax(f"条件语句需缩进 8 个空格，支持比较 {variable} 或其取模结果与整数。")
    if not update or update[1] != total:
        raise syntax(f"累加语句需缩进 12 个空格，对 {total} 使用 += 或 -=。")
    if update[3] != variable and not re.fullmatch(NUMBER, update[3]):
        raise syntax(f"只支持加减一个整数或循环变量 {variable}。")
    if not re.fullmatch(rf"    return +{total}", lines[-1]):
        raise syntax(f"最后一行需缩进 4 个空格，返回 {total}。")
    modulo = integer(condition[2]) if condition[2] else None
    if modulo == 0:
        raise syntax("取模的除数不能为零。")
    return Template(
        integer(init[2]),
        modulo,
        condition[3],
        integer(condition[4]),
        1 if update[2] == "+=" else -1,
        None if update[3] == variable else integer(update[3]),
    )


def check_input(item: Exercise, values: list[int]) -> None:
    if len(values) > 100 or any(
        type(x) is not int or not item.low <= x <= item.high for x in values
    ):
        raise Fault(
            422,
            "OUT_OF_DOMAIN",
            f"请输入 {item.low} 到 {item.high} 之间的整数。",
            "input",
        )


def observe(item: Exercise, program: Template, values: list[int] | tuple[int, ...]) -> dict:
    actual = program.calculate(values)
    expected = item.reference(values)
    return {
        "input": list(values),
        "expected": expected,
        "actual": actual,
        "passed": actual == expected,
    }


def trial(item: Exercise, source: str, custom: list[int] | None) -> dict:
    if custom is not None:
        check_input(item, custom)
    program = parse(item, source)
    cases = item.public if custom is None else [custom]
    return {
        "mode": "public" if custom is None else "custom",
        "counted": False,
        "results": [observe(item, program, values) for values in cases],
    }


def probe_values(item: Exercise, program: Template) -> list[int]:
    # Q01 的输入域恰好可穷举。大输入域做有限补测，不宣称数学证明。
    if item.code == "Q01":
        return list(range(101))
    points = {item.low, item.high, 99, program.threshold, program.modulo or 0}
    candidates = set(range(-12, 13))
    for point in points:
        candidates.update(range(point - 3, point + 4))
    return sorted(x for x in candidates if item.low <= x <= item.high)


def grade(
    item: Exercise, suite: str, source: str, *, historical: bool = False
) -> tuple[dict, dict]:
    """第一份数据给学生，第二份只进本机数据库，便于复核。"""
    program = parse(item, source, historical=historical)
    rows = [observe(item, program, values) for values in item.cases(suite)]
    passed = sum(row["passed"] for row in rows)
    total = len(rows)
    status, probe = "needs_fix", "not_run"
    conflict = None
    if passed == total:
        for x in probe_values(item, program):
            row = observe(item, program, [x])
            if not row["passed"]:
                conflict = row
                break
        status, probe = ("review_required", "conflict") if conflict else ("passed", "clear")
    public = {
        "passed_count": passed,
        "total_count": total,
        # 对非负分数作四舍五入，不使用 Python 的银行家舍入。
        "provisional_score": (200 * passed + total) // (2 * total),
        "status": status,
        "probe_status": probe,
        "public_results": [
            {"case_id": f"P{i:02d}", **row}
            for i, row in enumerate(rows[: len(item.public)], start=1)
        ],
    }
    evidence = {"engine": "six-lines-v1", "cases": rows, "conflict": conflict}
    return public, evidence
