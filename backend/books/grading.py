"""评分、复核与成绩快照。根据 Team83 的 gradebook.py 迁移，所有更改先落在单次请求的副本。"""

import csv
import io
import json
import secrets

from ..classroom.assessment import verify_scores
from ..engine.spec import need, prepare
from .store import encode, now


def event(book, kind, who, **data):
    book["history"].append(dict(at=now(), kind=kind, who=who, **data))
    book["history"] = book["history"][-600:]


def _auto(book, rows, *, reviewing=False):
    total = len(book["task"]["tests"])
    out = {}
    for row in rows:
        done = row["status"] != "skip"
        previous = book["auto"].get(row["id"], {})
        if reviewing and not done and previous.get("score") is not None:
            # 复核阶段未能跑完补测，不抹去同一份原稿在原测中已经得到的分数。
            out[row["id"]] = {**previous, "note": row["note"]}
            continue
        passed = total - row["old"] if done else None
        out[row["id"]] = {
            "passed": passed,
            "total": total,
            "score": round(100 * passed / total, 2) if done else None,
            "note": row.get("note", ""),
            "hits": [h for h in row["hits"] if h["source"] == "原测"][:4],
        }
    book["auto"] = out
    book["run"] += 1


def grade(review, book, trusted):
    need(trusted is True, "请确认代码来源可信且处于隔离练习环境")
    if book.get("practice"):
        verify_scores(book)
        # 清除报告时仍保留名单边界，兼容冻结字段出现之前的质检报告。
        if book["report"] is not None:
            book["practice"]["frozen"] = True
        book["run"] += 1
        count = len(book["students"])
    else:
        rows = review.grade(book["task"], book["students"])
        _auto(book, rows)
        count = len(rows)
    book["report"] = None
    book.pop("reviewConfig", None)
    event(book, "按原测评分", f"{count} 份")


def scan(review, book, batch, store):
    before, after = prepare(book["task"]), prepare(batch["task"])
    for field in ("title", "function", "prompt", "rubric", "tests", "reference", "compare"):
        # Python 里 False == 0。按规范化 JSON 比较，保护原测的布尔值与数值语义。
        need(
            json.dumps(before[field], sort_keys=True) == json.dumps(after[field], sort_keys=True),
            "题面或原测已变化，请另存为新作业",
        )
    need(book["students"] == batch["students"], "提交列表发生变化，请另存为新作业")
    with review.staged_scan(batch) as report:
        if book.get("practice"):
            # 质检使用公开样例与自选补测，不能覆盖原始试算分和补测标记。
            book["practice"]["frozen"] = True
            book["run"] += 1
        else:
            _auto(book, report["rows"], reviewing=True)
        book["report"] = {k: v for k, v in report.items() if k != "token"}
        book["reviewConfig"] = {k: batch.get(k, []) for k in ("tools", "probes", "exclude")}
        for field in ("domain", "confirmed", "reserve"):
            book["task"][field] = after[field]
        event(book, "质检重扫", f"{report['counts']['flag']} 份新增复核")
        return {"book": store.commit(book), "report": report}


def save(book, sid, score, comment):
    value = round(score, 2)
    book["marks"][sid] = {"score": value, "comment": comment.strip(), "at": now()}
    event(book, "保存批改", sid, score=value)


def publish(book, ids):
    recipients = list(dict.fromkeys(ids))
    need(
        recipients and all(s in book["students"] and s in book["marks"] for s in recipients),
        "请先保存范围内每位学生的批改，再发布",
    )
    need(all(book["marks"][s]["comment"].strip() for s in recipients), "请填写评语后发布")
    versions = book.setdefault("versions", {})
    for sid in recipients:
        draft = book["marks"][sid]
        old = book["published"].get(sid, {})
        version = 1 + max(versions.get(sid, 0), old.get("version", 0))
        versions[sid] = version
        book["published"][sid] = {
            "score": draft["score"],
            "comment": draft["comment"],
            "at": now(),
            "key": secrets.token_urlsafe(20),
            "version": version,
        }
        event(book, "发布", sid, score=draft["score"], version=version)


def withdraw(book, sid):
    item = book["published"].pop(sid, None)
    need(item is not None, "当前没有可以撤回的成绩")
    versions = book.setdefault("versions", {})
    versions[sid] = max(versions.get(sid, 0), item["version"])
    event(book, "撤回", sid, version=item["version"])


def receipt(book, key):
    for sid, record in book["published"].items():
        if key.isascii() and secrets.compare_digest(key, record["key"]):
            return {
                "student": sid,
                "course": book["course"],
                "title": book["task"]["title"],
                "score": record["score"],
                "feedback": record["comment"],
                "at": record["at"],
                "version": record["version"],
            }
    raise ValueError("该成绩尚未发布、已更新或已撤回")


def csv_text(book, *, include_attempts=False):
    def cell(value):
        if isinstance(value, str) and value.lstrip("\ufeff \t\n\r\v\f").lstrip().startswith(
            ("=", "+", "-", "@")
        ):
            return "'" + value
        return value

    file = io.StringIO(newline="")
    writer = csv.writer(file)
    writer.writerow(
        [
            "匿名编号",
            "原测初分",
            "本稿草稿分" if include_attempts else "当前教师分",
            "评语草稿",
            "本稿已发布分" if include_attempts else "已发布分",
            "本稿已发布评语" if include_attempts else "已发布评语",
            "发布时间",
            "本稿发布版次" if include_attempts else "版次",
        ]
        + (["提交稿次", "当前生效稿次", "当前生效成绩"] if include_attempts else [])
    )
    for sid in book["students"]:
        a = book["auto"].get(sid, {})
        m = book["marks"].get(sid, {})
        p = book["published"].get(sid, {})
        extra = []
        if include_attempts:
            review = book["reviews"][sid]
            grade = review.current_grade
            extra = [
                review.attempt_no,
                grade.attempt_no if grade else None,
                grade.score if grade else None,
            ]
        writer.writerow(
            map(
                cell,
                [
                    sid,
                    a.get("score"),
                    m.get("score"),
                    m.get("comment"),
                    p.get("score"),
                    p.get("comment"),
                    p.get("at"),
                    p.get("version"),
                ]
                + extra,
            )
        )
    return file.getvalue()


def local_feedback(task, auto, hits):
    if not hits:
        return (
            f"本次原测通过 {auto['passed']}/{auto['total']}。请再设计一个边界输入，"
            "说明这个输入的预期输出，以及程序为什么会得到这个结果。"
        )
    h = hits[0]
    if h["args"] is None:
        return f"请核对题目指定的实现方式。要求为{h['want']}，检查结果为{h['got']}。请解释你的实现思路。"
    call = task["function"] + "(" + ", ".join(encode(x) for x in h["args"]) + ")"
    if len(call) + len(h["want"]) + len(h["got"]) > 950:
        return "请根据这次检查的差异，构造一个较短的例子。写下预期结果和实际结果，再定位第一次出现差异的步骤。"
    return (
        f"请手动追踪 {call}。检查要求为 {h['want']}，实际为 {h['got']}。"
        "请说明产生差异的步骤，再用相邻输入验证。"
    )
