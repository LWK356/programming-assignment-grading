# 赛前来源：EduGrade 8.2 的 openwork/checks.py。改动范围见 PROVENANCE.md。
"""给已知输出找证据。没有标准答案的输入只记录分歧。"""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from .execution import execute
from .spec import dump, need, propose
from .typed import accept


def cases(s, probes, *, originals_only=False):
    # 全班初评只跑原测，复用下面的参考解冲突和正逆序稳定性检查。
    visible, hidden = ([], []) if originals_only else propose(s, probes)
    fixed = [
        dict(z, source=t)
        for k, t in [("tests", "原测"), ("confirmed", "教师补测"), ("reserve", "留出")]
        if not originals_only or k == "tests"
        for z in s[k]
    ]
    checks = [{"args": x, "source": "补测"} for x in visible]
    reserve = [{"args": x, "source": "留出"} for x in hidden]
    ref = s["reference"]
    if ref:
        seq = fixed + checks + reserve
        args = [z["args"] for z in seq]
        result = execute(s, ref, args, True)[1]
        again = execute(s, ref, args[::-1], True)[1][::-1]
        dropped = 0
        for i, (z, v, w) in enumerate(zip(seq, result, again, strict=False)):
            if "value" not in v or "value" not in w or dump(v) != dump(w):
                need(i >= len(fixed), "参考函数原测报错或不稳定，第 " + str(i + 1) + " 项")
                dropped += 1
                continue
            val = v["value"]
            ans = val["answer"]
            if i < len(fixed):
                need(
                    accept(ans, z, s["compare"])
                    and ("after" not in z or dump(z["after"]) == dump(val["after"])),
                    "参考解与教师预期冲突，已停止。请核对第 " + str(i + 1) + " 条用例",
                )
            else:
                z["expected"] = ans
                if s["after"]:
                    z["after"] = val["after"]
        checks = [z for z in checks if "expected" in z]
        reserve = [z for z in reserve if "expected" in z]
        s["dropped"] = dropped
    return [z for z in fixed if z["source"] != "留出"] + checks, [
        z for z in fixed if z["source"] == "留出"
    ] + reserve


def assess(s, code, tools, seq):
    loop, raw = execute(s, code, [z["args"] for z in seq])
    hits = {}
    unknown = []
    old = 0
    failures = 0
    if "loop" in tools and not loop:
        hits["loop"] = {
            "tool": "loop",
            "source": "静态结构",
            "args": None,
            "want": "入口函数中有显式 for",
            "got": "未找到 for 语句",
        }
        failures += 1
    for z, r in zip(seq, raw, strict=False):
        v = r.get("value")
        answer = dump(v["answer"]) if v else "异常 " + r["error"]
        if "expected" in z:
            bad = not v or not accept(v["answer"], z, s["compare"])
            state = "after" in z and bool(v) and dump(z["after"]) != dump(v["after"])
            if bad or state:
                old += int(z["source"] == "原测")
                failures += 1
                kind = "output" if bad else "state"
                if len([h for h in hits.values() if h["tool"] == kind]) < 4:
                    key = (kind, dump(z["args"]))
                    hits[key] = {
                        "tool": kind,
                        "source": z["source"],
                        "args": z["args"],
                        "want": dump(z["expected"] if bad else z["after"]),
                        "got": answer if bad else dump(v["after"]),
                    }
        else:
            unknown.append(answer)
        if not v:
            continue
        for k, bad, actual, required in (
            ("fresh", not v["fresh"], "返回了输入本身或非列表", "返回独立列表"),
            ("unchanged", v["changed"], "调用前后参数不同", "调用前后保持一致"),
            ("sort", v["sorted"], "运行时检测到内置排序", "不得使用内置排序"),
            ("boolean", type(v["answer"]) is not bool, "未返回 bool", "返回 bool"),
        ):
            if k in tools and bad:
                failures += 1
                hits.setdefault(
                    k,
                    {
                        "tool": k,
                        "source": z["source"],
                        "args": z["args"],
                        "want": required,
                        "got": actual,
                    },
                )
    return {"old": old, "hits": list(hits.values()), "failures": failures}, unknown


def replay(s, code, hits):
    witnesses = [h for h in hits if h["args"] is not None]
    if not witnesses:
        return hits
    _, vs = execute(s, code, [h["args"] for h in reversed(witnesses)])
    for h, r in zip(witnesses, reversed(vs), strict=False):
        v = r.get("value")
        if h["tool"] in ("output", "state"):
            val = (
                dump(v["answer" if h["tool"] == "output" else "after"])
                if v
                else "异常 " + r["error"]
            )
            ok = val == h["got"]
        else:
            ok = (
                bool(v)
                and {
                    "fresh": not v["fresh"],
                    "unchanged": v["changed"],
                    "sort": v["sorted"],
                    "boolean": type(v["answer"]) is not bool,
                }[h["tool"]]
            )
        need(ok, "证据在独立复跑时不一致，转人工")
    return hits


def audit(s, students, tools, seq):
    def work(pair):
        name, code = pair
        try:
            result, unknown = assess(s, code, tools, seq)
            replay(s, code, result["hits"])
            return dict(
                id=name,
                **result,
                status="old" if result["old"] else ("flag" if result["hits"] else "clear"),
            ), unknown
        except (ValueError, RecursionError, TypeError, OverflowError) as e:
            return {"id": name, "status": "skip", "note": str(e)[:160], "hits": []}, []

    with ThreadPoolExecutor(max_workers=4) as pool:
        items = list(pool.map(work, students.items()))
    rows = [r for r, _ in items]
    questions = []
    eligible = [u for r, u in items if r["status"] in ("flag", "clear")]
    if eligible and not s["reference"]:
        # Only compare original-pass submissions. Disagreement is a question, never a verdict.
        groups = set()
        for z, answers in zip(
            [z for z in seq if "expected" not in z], zip(*eligible, strict=False), strict=False
        ):
            counts = Counter(answers)
            if len(counts) < 2:
                continue
            labels = {}
            signature = tuple(labels.setdefault(value, len(labels)) for value in answers)
            if signature in groups:
                continue
            groups.add(signature)
            questions.append(
                {
                    "args": z["args"],
                    "distribution": counts.most_common(8),
                    "split": len(eligible) - max(counts.values()),
                }
            )
        questions.sort(key=lambda q: (-q["split"], len(dump(q["args"]))))
    return {
        "rows": rows,
        "questions": questions[:3],
        "disagreements": len(questions),
        "counts": {
            k: sum(r["status"] == k for r in rows) for k in ("old", "flag", "clear", "skip")
        },
    }
