"""规范化公开证据，保留提交时的原始试算分。"""

from ..engine.spec import need
from ..student.catalog import ITEMS
from ..student.evaluator import grade


def assessment(result: dict, public: list[dict]) -> dict:
    return {
        "score": result["provisional_score"],
        "passed": result["passed_count"],
        "total": result["total_count"],
        "note": "测试集满分，额外补测发现差异，原分保留。"
        if result["status"] == "review_required"
        else "",
        "hits": [
            {
                "tool": "output",
                "source": "原测",
                "args": [row["input"]],
                "want": str(row["expected"]),
                "got": str(row["actual"]),
            }
            for row in public
            if not row["passed"]
        ],
    }


def verify_scores(book: dict, *, exercise_key: str | None = None) -> None:
    """联调练习重评也只解析六行，不能拿三组公开样例覆盖当时的五组试算分。"""
    practice = book["practice"]
    item = ITEMS[exercise_key or practice["item_id"]]
    for sid, source in book["students"].items():
        result, _ = grade(item, practice["suite_id"], source, historical=True)
        need(
            assessment(result, result["public_results"]) == book["auto"].get(sid),
            "重评与原试算记录不同，请核对版本，未覆盖历史分数",
        )
