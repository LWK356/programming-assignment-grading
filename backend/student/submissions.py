"""提交的写入边界。除精确的同键重试外，每次确认都重新校验版本、时间和剩余次数。"""

from ..classroom.delivery import deliver
from . import learning, records
from .errors import Fault
from .evaluator import grade
from .store import Work, encode, identifier


def submit(work: Work, key: str, body: dict) -> dict:
    item, rules = records.schoolwork(work, key)
    records.require_open(work, rules)
    records.check_parent(work, item, body)
    suite = records.active_suite(work, item)
    if body["expected_suite_id"] != suite:
        raise Fault(
            409, "SUITE_CHANGED", "测试已更新，请刷新题目并确认后再提交。", "expected_suite_id"
        )
    if body["expected_policy_rev"] != rules["rev"]:
        raise Fault(
            409, "POLICY_CHANGED", "作业规则已更新，请刷新后再次确认。", "expected_policy_rev"
        )
    number = records.used(work, key) + 1
    if number > rules["max_attempts"]:
        raise Fault(409, "ATTEMPTS_EXHAUSTED", "本题提交次数已用完。")
    assessment, evidence = grade(item, suite, body["source"])
    public_results = assessment.pop("public_results")
    submission_id = identifier("S")
    summary = {
        "submission_id": submission_id,
        "item_id": key,
        "suite_id": suite,
        "attempt_no": number,
        "submitted_at": work.now,
        **assessment,
    }
    parent = body.get("parent_round_id")
    work.db.execute(
        """INSERT INTO submissions(
           submission_id,owner,item_id,attempt_no,suite_id,policy_rev,submitted_at,
           source,status,summary,public_results,private_evidence,parent_round_id)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            submission_id,
            work.owner,
            key,
            number,
            suite,
            rules["rev"],
            work.now,
            body["source"],
            assessment["status"],
            encode(summary),
            encode(public_results),
            encode(evidence),
            parent,
        ),
    )
    if item.parent:
        work.db.execute("UPDATE learning_rounds SET rev=rev+1 WHERE round_id=?", (parent,))
    elif summary["status"] == "passed":
        learning.start(work, item, submission_id, body["source"])
    if work.classroom and not item.parent:
        deliver(work, item, summary, public_results, body["source"])
    return records.detail(work, submission_id)
