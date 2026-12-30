"""只为当前原题的已提交代码提供分层提示。只读取公开结果，不使用隐藏用例或补测输入。"""

import json

from .errors import Fault, missing
from .evaluator import parse
from .records import latest, require_open, schoolwork
from .store import Work, encode, identifier

FIRST = {
    "Q01": "先圈出题目中的“不低于”。如果成绩正好在及格线上，你会怎么计数？",
    "Q02": "比较两个不同的正数。题目要累计的是元素的个数，还是它们的值？",
    "Q03": "分别写下一个奇数和一个偶数除以 2 的余数，哪一类应该计入结果？",
}


def lookup(work: Work, key: str, *, write=False):
    if not work.classroom:
        raise missing()
    row = work.db.execute(
        """SELECT s.item_id,s.source,s.public_results FROM submissions s
           JOIN room_entries e ON e.submission_id=s.submission_id
           WHERE s.submission_id=? AND owner=?""",
        (key, work.owner),
    ).fetchone()
    if not row:
        raise missing()
    _, rules = schoolwork(work, row["item_id"])
    current = latest(work, row["item_id"])["submission_id"] == key
    if write:
        require_open(work, rules)
        if not current:
            raise Fault(409, "SUBMISSION_STALE", "已有更新的提交，请为最新版申请帮助。")
    return row, current, work.now < rules["due_at"]


def view(work: Work, key: str) -> dict:
    _, current, opened = lookup(work, key)
    hints = work.db.execute(
        "SELECT hint FROM room_hints WHERE submission_id=? ORDER BY level", (key,)
    )
    questions = work.db.execute(
        """SELECT help_id,submission_id,text,created_at,state,reply,replied_at
           FROM room_questions WHERE submission_id=? ORDER BY rowid""",
        (key,),
    )
    return {
        "current": current,
        "open": opened,
        "hints": [json.loads(h[0]) for h in hints],
        "requests": [dict(q) for q in questions],
    }


def _line(source, index):
    normalized = source.replace("\r\n", "\n").replace("\r", "\n")
    numbers = [
        n for n, line in enumerate(normalized.split("\n"), 1) if line.partition("#")[0].strip()
    ]
    return numbers[index]


def _suggest(row, level: int, item):
    if level == 1:
        return {"text": FIRST[item.code]}
    cases = json.loads(row["public_results"])
    failed = next((r for r in cases if not r["passed"]), None)
    if not failed:
        return {
            "text": (
                "公开样例都通过了。再选一个只包含一个数的列表，先预测，再自定义运行。"
                if level == 2
                else "试试把同一个值放进列表两次。分别记录两轮循环的累加量，再核对题意。"
            )
        }
    case = {"public_case_id": failed["case_id"]}
    if level == 2:
        text = f"公开样例期望 {failed['expected']}，你的结果为 {failed['actual']}。请手算每一步，找出第一次差异。"
        return {**case, "text": text}
    source = row["source"]
    program = parse(item, source, historical=True)
    if program.initial:
        return {
            **case,
            "line": _line(source, 1),
            "text": "循环开始前的值是多少？如果输入为空列表，这个起点会怎样影响结果？",
        }
    for x in failed["input"]:
        if program.calculate([x]) != item.reference([x]):
            entered = program.accepts(x)
            # 若题意要求完全跳过这个数，先检查错误进入的条件。
            update = entered and item.reference([x]) != 0
            if update:
                question = "条件成立。检查这一轮实际加减了多少，和题意是否一致？"
            elif entered:
                question = "条件成立。按题意，这个数应该进入累加步骤吗？"
            else:
                question = "条件没有成立。按题意，这个数应不应该影响结果？"
            text = f"读到 {x} 时，{question}"
            return {**case, "line": _line(source, 4 if update else 3), "text": text}
    return {**case, "text": "把公开样例拆成单个元素，分别试跑，再检查合起来的结果。"}


def hint(work: Work, key: str, body: dict) -> dict:
    row, _, _ = lookup(work, key, write=True)
    saved = work.db.execute(
        "SELECT hint FROM room_hints WHERE submission_id=? ORDER BY level", (key,)
    ).fetchall()
    level = body["level"]
    if level <= len(saved):
        return json.loads(saved[level - 1][0])
    if level != len(saved) + 1:
        raise Fault(409, "HINT_LOCKED", "请先读完上一层提示。")
    result = {
        "submission_id": key,
        "level": level,
        "source": "rules",
        **_suggest(row, level, work.library.items[row["item_id"]]),
    }
    work.db.execute(
        "INSERT INTO room_hints VALUES(?,?,?,?)", (key, level, encode(result), work.now)
    )
    return result


def ask(work: Work, key: str, body: dict) -> dict:
    lookup(work, key, write=True)
    text = body["text"].strip()
    if not text:
        raise Fault(422, "INVALID_REQUEST", "请写下你卡住的地方。", "text")
    opened = work.db.execute(
        "SELECT 1 FROM room_questions WHERE submission_id=? AND state='open'", (key,)
    ).fetchone()
    if opened:
        raise Fault(409, "HELP_OPEN", "这次提交已有待回复的问题。")
    qid = identifier("H")
    work.db.execute(
        """INSERT INTO room_questions(help_id,submission_id,text,created_at,state)
           VALUES(?,?,?,?,'open')""",
        (qid, key, text, work.now),
    )
    return {
        "help_id": qid,
        "submission_id": key,
        "text": text,
        "state": "open",
        "created_at": work.now,
    }
