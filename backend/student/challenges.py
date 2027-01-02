"""学习追问只用已保存的两版程序和题目规则计算，不依赖模型或隐藏用例结果。"""

from dataclasses import dataclass

from .catalog import Exercise
from .errors import Fault
from .evaluator import Template, check_input, observe, probe_values
from .store import identifier


@dataclass(frozen=True)
class Pair:
    item: Exercise
    before: Template
    after: Template

    def difference(self, values: list[int]) -> list[str]:
        """比较起始值和每个元素对累加器的贡献，避免前一步的差异传到所有位置。"""
        changed = ["n"] if self.before.initial != self.after.initial else []
        for index, x in enumerate(values):
            old = self.before.calculate([x]) - self.before.initial
            new = self.after.calculate([x]) - self.after.initial
            if old != new:
                changed.append(str(index))
        return changed

    def challenge(self, used: set[tuple[int, ...]]) -> dict | None:
        # 优先考察单个元素，再搭配其他元素构造新输入，不直接出原测试。
        values = probe_values(self.item, self.before)
        if self.item.code == "Q01":
            values = [60, 61, 59, *[x for x in values if x not in (60, 61, 59)]]
        excluded = set(self.item.public + self.item.hidden) | used
        for x in values:
            if self.before.calculate([x]) == self.item.reference([x]):
                continue
            for y in values:
                group = [y, x, values[(len(used) + 3) % len(values)]]
                if tuple(group) in excluded:
                    continue
                old = self.before.calculate(group)
                new = self.after.calculate(group)
                if old == new or new != self.item.reference(group):
                    continue
                return {
                    "challenge_id": identifier("C"),
                    "kind": "predict",
                    "input": group,
                    "options": sorted({old, new, 0, len(group), new + 1}),
                }
        return None

    def compare(self, values: list[int]) -> dict:
        check_input(self.item, values)
        return {
            "input": values,
            "observed": observe(self.item, self.after, values),
            "old_actual": self.before.calculate(values),
        }

    def example(self, values: list[int], prompts: list[list[int]]) -> dict:
        result = self.compare(values)
        # 这六道题的结果都与顺序无关。只对照公开样例和本轮系统给过的输入，
        # 不查询隐藏用例，也不把学生自己先前的举例算成系统提示。
        canonical = sorted(values)
        if any(sorted(sample) == canonical for sample in (*self.item.public, *prompts)):
            verdict = "copied"
        elif not result["observed"]["passed"]:
            verdict = "new_fails"
        elif result["old_actual"] == result["observed"]["expected"]:
            verdict = "same"
        else:
            verdict = "pass"
        return {**result, "verdict": verdict}

    def answer(self, request: dict, current: dict | None, used: set) -> tuple[dict, dict | None]:
        if not current or current["challenge_id"] != request["challenge_id"]:
            raise Fault(409, "CHALLENGE_USED", "这道追问已作答，请刷新查看最新进度。")
        kind = request["kind"]
        if kind != current["kind"] and kind != "peek":
            raise Fault(422, "INVALID_REQUEST", "请回答当前这一步追问。", "kind")
        values = current["input"]
        result = self.compare(values)
        if kind == "peek":
            result.update(verdict="viewed", positions=self.difference(values))
            return result, self.challenge(used)
        if kind == "predict":
            pick = request["pick"]
            if pick is not None and pick not in current["options"]:
                raise Fault(422, "INVALID_REQUEST", "请选择本题给出的选项。", "pick")
            result["answer"] = pick
            if pick == result["observed"]["actual"]:
                return {**result, "verdict": "pass"}, None
            result["verdict"] = "unsure" if pick is None else "wrong"
            return result, {
                "kind": "locate",
                "challenge_id": identifier("C"),
                "input": values,
                "options": [],
                "positions": ["n", *[str(i) for i in range(len(values))]],
            }
        selected = request["positions"]
        if len(set(selected)) != len(selected) or not set(selected) <= set(current["positions"]):
            raise Fault(422, "INVALID_REQUEST", "请检查所选位置。", "positions")
        result["positions"] = selected
        if set(selected) == set(self.difference(values)):
            return {**result, "verdict": "pass"}, self.challenge(used)
        return {**result, "verdict": "wrong"}, {**current, "challenge_id": identifier("C")}
