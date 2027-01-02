"""只通过当前会话查找提交。发给学生的响应不读取 private_evidence。"""

import json
from datetime import datetime
from sqlite3 import Row

from .catalog import DEFAULT, Exercise
from .errors import Fault, missing, stale_round
from .store import Work


def policy(work: Work, assignment_id: str) -> Row:
    row = work.db.execute(
        "SELECT * FROM policies WHERE assignment_id=? AND opens_at<=?", (assignment_id, work.now)
    ).fetchone()
    if not row or assignment_id not in work.library.assignments:
        raise missing()
    return row


def require_open(work: Work, rules: Row) -> None:
    if work.now >= rules["due_at"]:
        raise Fault(409, "CLOSED", "作业已截止，无法继续提交。")


def card(work: Work, rules: Row) -> dict:
    key = rules["assignment_id"]
    return {
        "assignment_id": key,
        "title": work.library.titles[key],
        "state": "open" if work.now < rules["due_at"] else "closed",
        "opens_at": rules["opens_at"],
        "due_at": rules["due_at"],
    }


def assignments(work: Work, course_id: str) -> dict:
    if course_id != "C1":
        raise missing()
    rows = work.db.execute(
        "SELECT * FROM policies WHERE opens_at<=? ORDER BY assignment_id", (work.now,)
    )
    return {
        "items": [card(work, r) for r in rows if r["assignment_id"] in work.library.titles],
        "next_cursor": None,
    }


def latest(work: Work, key: str) -> Row | None:
    return work.db.execute(
        """SELECT s.submission_id, s.status, s.attempt_no, r.round_id
           FROM submissions s LEFT JOIN learning_rounds r ON s.submission_id=r.new_id
           WHERE s.owner=? AND s.item_id=? ORDER BY s.attempt_no DESC LIMIT 1""",
        (work.owner, key),
    ).fetchone()


def current_round(work: Work, key: str) -> str | None:
    active = latest(work, key)
    return active["round_id"] if active else None


def schoolwork(work: Work, key: str, *, history: bool = False) -> tuple[Exercise, Row]:
    item = work.library.items.get(key)
    if not item:
        raise missing()
    rules = policy(work, work.library.assignment_of[key])
    if item.parent and not current_round(work, item.parent) and not (history and latest(work, key)):
        raise missing()
    return item, rules


def active_suite(work: Work, item: Exercise) -> str:
    return work.db.execute(
        "SELECT suite_id FROM suites WHERE item_id=?", (item.item_id,)
    ).fetchone()["suite_id"]


def used(work: Work, key: str) -> int:
    record = latest(work, key)
    return record["attempt_no"] if record else 0


def assignment(work: Work, assignment_id: str) -> dict:
    rules = policy(work, assignment_id)
    items = []
    keys = list(work.library.assignments[assignment_id])
    keys += [work.library.variants[k] for k in keys if current_round(work, k)]
    for key in keys:
        item = work.library.items[key]
        items.append(
            {
                "item_id": key,
                "code": item.code,
                "title": item.title,
                "kind": "variant" if item.parent else "original",
                "parent_item_id": item.parent,
                "statement": item.statement,
                "input_rule": item.input_rule,
                "starter_code": item.starter,
                "suite_id": active_suite(work, item),
                "policy_rev": rules["rev"],
                "remaining_attempts": max(0, rules["max_attempts"] - used(work, key)),
                "hint_limit": 3 if work.classroom and not item.parent else 0,
                "ask_enabled": work.classroom and not item.parent,
                "public_cases": [
                    {
                        "case_id": f"P{i:02d}",
                        "input": list(values),
                        "expected": item.reference(values),
                    }
                    for i, values in enumerate(item.public, start=1)
                ],
            }
        )
    return {
        **card(work, rules),
        "course_id": work.library.scopes.get(assignment_id, ("C1", "", ""))[0],
        "max_attempts": rules["max_attempts"],
        "policy_rev": rules["rev"],
        "note": "本次练习只支持题目指定的六行模板。",
        "items": items,
    }


def publication_time(value: str) -> str:
    # 教师台沿用本机墙钟时间。学生协议使用带时区、可被不同浏览器解析的 ISO 日期。
    return datetime.fromisoformat(value).astimezone().isoformat(timespec="seconds")


def decisions(work: Work, key: str) -> list[dict]:
    if work.classroom:
        # 不按时间字符串猜顺序。多次提交各自独立，当前成绩取仍有发布的最高次序。
        visible = work.db.execute(
            """SELECT decision_id,submission_id,suite_id,'publish' action,final_score,
                      comment,NULL line,created_at,version FROM room_visible
               WHERE owner=? AND item_id=? ORDER BY attempt_no DESC""",
            (work.owner, key),
        )
        return [dict(row, created_at=publication_time(row["created_at"])) for row in visible]
    # 写入顺序决定最近一次发布。其后退回不会静默撤销已发布成绩。
    rows = work.db.execute(
        """SELECT d.decision_id,d.submission_id,s.suite_id,d.action,d.final_score,
                  d.comment,d.line,d.created_at FROM decisions d JOIN submissions s
                  ON d.submission_id=s.submission_id
           WHERE s.owner=? AND s.item_id=? ORDER BY d.rowid DESC""",
        (work.owner, key),
    )
    return [dict(row) for row in rows]


def published(actions: list[dict]) -> dict | None:
    fields = ("decision_id", "submission_id", "suite_id", "final_score", "created_at")
    for action in actions:
        if action["action"] == "publish":
            return {name: action[name] for name in fields}
    return None


def page(work: Work, key: str, cursor: str | None, limit: int) -> dict:
    schoolwork(work, key, history=True)
    before = 2147483648
    if cursor is not None:
        at = work.db.execute(
            "SELECT attempt_no FROM submissions WHERE submission_id=? AND owner=? AND item_id=?",
            (cursor, work.owner, key),
        ).fetchone()
        if not at:
            raise Fault(422, "INVALID_CURSOR", "请从第一页重新查看历史。", "cursor")
        before = at["attempt_no"]
    rows = work.db.execute(
        """SELECT summary FROM submissions WHERE owner=? AND item_id=? AND attempt_no<?
           ORDER BY attempt_no DESC LIMIT ?""",
        (work.owner, key, before, limit + 1),
    ).fetchall()
    items = [json.loads(row["summary"]) for row in rows[:limit]]
    actions = decisions(work, key)
    return {
        "items": items,
        "next_cursor": items[-1]["submission_id"] if len(rows) > limit else None,
        "effective_grade": published(actions),
        "latest_action": actions[0]["action"] if actions else None,
    }


def detail(work: Work, submission_id: str) -> dict:
    row = work.db.execute(
        """SELECT s.item_id,s.source,s.summary,s.public_results,
                  COALESCE(r.round_id,s.parent_round_id) AS round_id
           FROM submissions s LEFT JOIN learning_rounds r ON s.submission_id=r.new_id
           WHERE s.owner=? AND s.submission_id=?""",
        (work.owner, submission_id),
    ).fetchone()
    if not row or (work.library is not DEFAULT and row["item_id"] not in work.library.items):
        raise missing()
    actions = decisions(work, row["item_id"])
    result = {
        **json.loads(row["summary"]),
        "source": row["source"],
        "public_results": json.loads(row["public_results"]),
        "decisions": [a for a in actions if a["submission_id"] == submission_id],
        "effective_grade": published(actions),
    }
    if work.classroom:
        entry = work.db.execute(
            "SELECT sid FROM room_entries WHERE submission_id=?", (submission_id,)
        ).fetchone()
        if entry:
            result["review_code"] = entry["sid"]
    if row["round_id"]:
        result["round_id"] = row["round_id"]
    return result


def check_parent(work: Work, item: Exercise, payload: dict) -> None:
    if item.parent:
        parent = current_round(work, item.parent)
        if not parent or payload.get("parent_round_id") != parent:
            raise stale_round()
    elif "parent_round_id" in payload:
        raise Fault(422, "INVALID_REQUEST", "原题不用填写学习轮次。", "parent_round_id")
