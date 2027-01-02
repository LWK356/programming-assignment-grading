"""每个通过的原题版本单独开一轮。重新提交不会抹掉此前的尝试。"""

import json
from sqlite3 import Row

from .catalog import Exercise
from .challenges import Pair
from .errors import Fault, missing, stale_round
from .evaluator import parse
from .records import current_round, latest, policy, require_open, schoolwork
from .store import Work, encode, identifier


def start(work: Work, item: Exercise, submission_id: str, source: str) -> None:
    baseline = work.db.execute(
        """SELECT submission_id,source FROM submissions
           WHERE owner=? AND item_id=? AND status!='passed'
           ORDER BY attempt_no DESC LIMIT 1""",
        (work.owner, item.item_id),
    ).fetchone()
    old_id = baseline["submission_id"] if baseline else None
    old_code = baseline["source"] if baseline else item.starter
    pair = Pair(item, parse(item, old_code, historical=True), parse(item, source))
    challenge = pair.challenge(set())
    work.db.execute(
        """INSERT INTO learning_rounds(round_id,old_id,old_source,new_id,rev,challenge,created_at)
           VALUES(?,?,?,?,1,?,?)""",
        (identifier("R"), old_id, old_code, submission_id, encode(challenge), work.now),
    )


def find(work: Work, key: str) -> Row:
    row = work.db.execute(
        """SELECT r.*, s.item_id, s.source AS new_source, s.suite_id AS new_suite,
                  o.suite_id AS old_suite FROM learning_rounds r
           JOIN submissions s ON r.new_id=s.submission_id
           LEFT JOIN submissions o ON r.old_id=o.submission_id AND o.owner=s.owner
           WHERE r.round_id=? AND s.owner=?""",
        (key, work.owner),
    ).fetchone()
    if not row or row["item_id"] not in work.library.items:
        raise missing()
    return row


def editable(work: Work, key: str, rev: int) -> Row:
    row = find(work, key)
    _, rules = schoolwork(work, row["item_id"])
    require_open(work, rules)
    if rev != row["rev"] or current_round(work, row["item_id"]) != key:
        raise stale_round()
    return row


def attempts(work: Work, key: str) -> list[dict]:
    return [
        json.loads(row["record"])
        for row in work.db.execute(
            "SELECT record FROM attempts WHERE round_id=? ORDER BY seq", (key,)
        )
    ]


def explanations(work: Work, key: str) -> list[dict]:
    return [
        dict(row)
        for row in work.db.execute(
            """SELECT explanation_id,round_id,rev,text,state,review_rev
           FROM explanations WHERE round_id=? ORDER BY rev""",
            (key,),
        )
    ]


def view(work: Work, key: str) -> dict:
    row = find(work, key)
    item_id = row["item_id"]
    archived = current_round(work, item_id) != key
    records = attempts(work, key)
    texts = explanations(work, key)
    passed = {r["kind"] for r in records if r["verdict"] == "pass"}
    contradicted = any(r["verdict"] == "new_fails" for r in records)
    challenge = json.loads(row["challenge"])
    status = "attempted" if any(r["kind"] != "recall" for r in records) else "not_started"
    if contradicted:
        status = "unavailable"
    elif {"predict", "example"} <= passed:
        status = "passed"
    elif "predict" not in passed and challenge is None:
        status = "unavailable"
    # 变式成绩独立。先前通过的证据不会因再次尝试而被抹掉。
    variant = work.db.execute(
        """SELECT submission_id,status FROM submissions
           WHERE parent_round_id=? AND owner=? AND item_id=?
           ORDER BY (status='passed') DESC, attempt_no DESC LIMIT 1""",
        (key, work.owner, work.library.variants[item_id]),
    ).fetchone()
    variant_state = "not_started"
    if variant:
        variant_state = "passed" if variant["status"] == "passed" else "attempted"
    result = {
        "round_id": key,
        "rev": row["rev"],
        "archived": archived,
        "old_submission_id": row["old_id"],
        "new_submission_id": row["new_id"],
        "old_suite_id": row["old_suite"],
        "new_suite_id": row["new_suite"],
        "progress": {
            "item_id": item_id,
            "round_id": key,
            "submission_id": row["new_id"],
            "fix": "attempted" if contradicted else "passed",
            "predict_example": status,
            "variant": variant_state,
            "recalled": any(r["kind"] == "recall" for r in records),
            "explanation_state": texts[-1]["state"] if texts else "none",
        },
        "challenge": None if archived or contradicted else challenge,
        "attempts": records,
        "explanations": texts,
        "variant_item_id": work.library.variants[item_id],
        "variant_submission_id": variant["submission_id"] if variant else None,
    }
    if row["old_id"] is None:
        result["starter_rev"] = "starter-v1"
    return result


def progress(work: Work, assignment_id: str) -> dict:
    policy(work, assignment_id)
    states = []
    for item_id in work.library.assignments[assignment_id]:
        record = latest(work, item_id)
        if record and record["round_id"]:
            states.append(view(work, record["round_id"])["progress"])
        else:
            states.append(
                {
                    "item_id": item_id,
                    "round_id": None,
                    "submission_id": record["submission_id"] if record else None,
                    "fix": "attempted" if record else "not_started",
                    "predict_example": "not_started",
                    "variant": "not_started",
                    "recalled": False,
                    "explanation_state": "none",
                }
            )
    return {"items": states, "next_cursor": None}


def attempt(work: Work, key: str, body: dict) -> dict:
    row = editable(work, key, body["round_rev"])
    item = work.library.items[row["item_id"]]
    records = attempts(work, key)
    if len(records) >= 200:
        raise Fault(409, "ATTEMPTS_EXHAUSTED", "本轮已记录 200 次作答，请联系老师。")
    if any(r["verdict"] == "new_fails" for r in records):
        raise Fault(409, "ROUND_STALE", "自造例子发现新版仍有问题，请先订正原题。")
    pair = Pair(
        item,
        parse(item, row["old_source"], historical=True),
        parse(item, row["new_source"], historical=True),
    )
    challenge = json.loads(row["challenge"])
    following = challenge
    kind = body["kind"]
    if kind == "example":
        if not any(r["kind"] == "predict" and r["verdict"] == "pass" for r in records):
            raise Fault(409, "PREDICTION_REQUIRED", "请先完成一次正确的预测。")
        prompts = [r["input"] for r in records if r["kind"] in ("predict", "locate", "peek")]
        result = pair.example(body["input"], prompts)
    elif kind == "recall":
        if body["source_round_id"] != key:
            raise Fault(422, "INVALID_REQUEST", "只能回看这一轮自己的解释。", "source_round_id")
        texts = explanations(work, key)
        if not texts:
            raise Fault(409, "NO_EXPLANATION", "本轮还没有写下解释。")
        result = {"verdict": "viewed", "recalled_text": texts[-1]["text"]}
    else:
        seen = {tuple(r["input"]) for r in records if "input" in r}
        if challenge:
            seen.add(tuple(challenge["input"]))
        result, following = pair.answer(body, challenge, seen)

    seq = len(records) + 1
    record = {"attempt_id": identifier("A"), "kind": kind, "seq": seq, **result}
    work.db.execute(
        "INSERT INTO attempts VALUES(?,?,?,?,?,?)",
        (record["attempt_id"], key, seq, encode(record), encode(challenge), work.now),
    )
    work.db.execute(
        "UPDATE learning_rounds SET rev=rev+1, challenge=? WHERE round_id=?",
        (encode(following), key),
    )
    updated = view(work, key)
    return {
        "attempt": record,
        "round_rev": updated["rev"],
        "progress": updated["progress"],
        "next_challenge": updated["challenge"],
    }


def explain(work: Work, key: str, body: dict) -> dict:
    editable(work, key, body["round_rev"])
    text = body["text"].strip()
    if not text:
        raise Fault(422, "INVALID_REQUEST", "请用自己的话写下修改原因。", "text")
    rev = len(explanations(work, key)) + 1
    if rev > 500:
        raise Fault(409, "ATTEMPTS_EXHAUSTED", "本轮自述修订次数已达到上限。")
    work.db.execute(
        """INSERT INTO explanations(explanation_id,round_id,rev,text,created_at)
           VALUES(?,?,?,?,?)""",
        (identifier("E"), key, rev, text, work.now),
    )
    work.db.execute("UPDATE learning_rounds SET rev=rev+1 WHERE round_id=?", (key,))
    return explanations(work, key)[-1]
