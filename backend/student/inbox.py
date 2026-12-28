"""只读本人可见的发布版本。已读标志按版本记录，教师重新发布会重新变成未读。"""

from .errors import missing
from .records import publication_time
from .store import Work


def inbox(work: Work) -> dict:
    if not work.classroom:
        return {"enabled": False, "items": [], "unread": 0}
    rows = work.db.execute(
        """SELECT v.decision_id, v.course_id, v.assignment_id, v.item_id, v.submission_id,
                  v.suite_id, v.attempt_no, v.sid review_code, v.version, v.created_at,
                  v.final_score, v.comment, rd.read_at
           FROM room_visible v LEFT JOIN room_reads rd
             ON rd.owner=v.owner AND rd.decision_id=v.decision_id
           WHERE v.owner=? ORDER BY v.created_at DESC, v.attempt_no DESC, v.item_id""",
        (work.owner,),
    ).fetchall()
    latest = {}
    for r in rows:
        latest[r["item_id"]] = max(latest.get(r["item_id"], 0), r["attempt_no"])
    items = []
    for r in rows:
        item = dict(r, created_at=publication_time(r["created_at"]))
        item["read"] = item.pop("read_at") is not None
        item["effective"] = r["attempt_no"] == latest[r["item_id"]]
        items.append(item)
    answers = work.db.execute(
        """SELECT a.decision_id, a.course_id, a.assignment_id, a.item_id, a.submission_id,
                  a.suite_id,a.attempt_no,a.sid review_code,a.question,a.comment,a.created_at,rd.read_at
           FROM room_answers a LEFT JOIN room_reads rd
             ON rd.owner=a.owner AND rd.decision_id=a.decision_id
           WHERE a.owner=?""",
        (work.owner,),
    )
    for row in answers:
        reply = dict(row)
        reply["read"] = reply.pop("read_at") is not None
        items.append(reply)
    items.sort(key=lambda item: item["created_at"], reverse=True)
    return {"enabled": True, "items": items, "unread": sum(not item["read"] for item in items)}


def mark_read(work: Work, decision_id: str) -> dict:
    if (
        not work.classroom
        or not work.db.execute(
            """SELECT 1 FROM room_visible WHERE owner=? AND decision_id=?
           UNION ALL SELECT 1 FROM room_answers WHERE owner=? AND decision_id=?""",
            (work.owner, decision_id, work.owner, decision_id),
        ).fetchone()
    ):
        raise missing()
    work.db.execute(
        "INSERT OR IGNORE INTO room_reads VALUES(?,?,?)", (work.owner, decision_id, work.now)
    )
    return {"decision_id": decision_id, "read": True}
