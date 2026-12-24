# 赛前来源：EduGrade 8.2 的 openwork/spec.py、quality/model.py。改动范围见 PROVENANCE.md。
"""No task ids. JSON examples are data only. Teachers confirm a bounded exploration domain."""

import json
import keyword
import random
import re

from .explore import neighbours, obey, relations
from .typed import bounded, equal, unbox

TOOLS = {
    "output": "输出与参考值对照",
    "fresh": "返回新列表",
    "unchanged": "输入保持不变",
    "sort": "禁用内置排序",
    "loop": "显式 for 循环",
    "boolean": "布尔返回值",
}


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def dump(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"), allow_nan=False, sort_keys=True)


def output(x):
    return bounded(x)


def form(v):
    return type(unbox(v)).__name__


def kind(x):
    if type(x) is int:
        return "int"
    if type(x) is str:
        return "str"
    if type(x) is list and all(type(v) is int for v in x):
        return "int[]"
    return "sample"


def infer(column):
    column = list(column)
    t = kind(column[0])
    if any(kind(x) != t for x in column):
        t = "sample"
    if t == "sample":
        return {"type": "sample", "forms": sorted({form(x) for x in column})}
    d = {"type": t}
    if t != "int":
        d.update(minLen=0, maxLen=max(8, *map(len, column)))
    if t == "str":
        d["alphabet"] = "".join(sorted(set("".join(column)))) or "ab"
    else:
        vals = column if t == "int" else [v for x in column for v in x]
        d.update(min=min([0] + vals), max=max([5] + vals))
    return d


def validate_domain(dom, n):
    need(type(dom) is list and len(dom) == n, "输入域长度应等于位置参数个数")
    for _j, d in enumerate(dom):
        need(
            isinstance(d, dict) and d.get("type") in ("int", "int[]", "str", "sample"),
            "参数类型应为 int、int[]、str 或 sample",
        )
        allowed = {"type"}
        t = d["type"]
        if t == "sample":
            need(
                set(d) == {"type", "forms"}
                and type(d["forms"]) is list
                and d["forms"]
                and all(
                    isinstance(x, str)
                    and x in {"tuple", "float", "str", "list", "dict", "NoneType", "int", "bool"}
                    for x in d["forms"]
                ),
                "sample 需要声明可接受的类型",
            )
            continue
        if t != "int":
            allowed.update(("minLen", "maxLen"))
            need(
                all(type(d.get(k)) is int for k in ("minLen", "maxLen"))
                and 0 <= d["minLen"] <= d["maxLen"] <= 1024,
                "长度需满足 0 ≤ minLen ≤ maxLen ≤ 1024",
            )
        if t == "str":
            allowed.add("alphabet")
            if "choices" in d:
                allowed.add("choices")
                need(
                    type(d["choices"]) is list
                    and d["choices"]
                    and all(type(y) is str for y in d["choices"]),
                    "可选值必须是字符串数组",
                )
            need(
                type(d.get("alphabet")) is str and 1 <= len(d["alphabet"]) <= 512,
                "alphabet 需提供非空的可选字符集合",
            )
        else:
            allowed.update(("min", "max"))
            need(
                all(type(d.get(k)) is int for k in ("min", "max"))
                and -(10**12) <= d["min"] <= d["max"] <= 10**12,
                "整数范围需在 ±10^12 以内",
            )
        if t == "int[]":
            allowed.update(("sorted", "unique"))
            for key in ("sorted", "unique"):
                need(type(d.get(key, False)) is bool, "sorted / unique 应为布尔值")
            if d.get("unique"):
                need(d["minLen"] <= d["max"] - d["min"] + 1, "最短长度超过不重复整数的数量")
        if t == "int" and "le_len" in d:
            allowed.add("le_len")
            k = d["le_len"]
            need(
                type(k) is int
                and 0 <= k < n
                and isinstance(dom[k], dict)
                and dom[k].get("type") in ("str", "int[]"),
                "le_len 请填字符串或列表参数下标，从 0 开始",
            )
        need(set(d) <= allowed, "输入域存在不支持的约束")
    return dom


def valid(dom, args):
    if type(args) is not list or len(args) != len(dom):
        return False
    for d, x in zip(dom, args, strict=False):
        t = d["type"]
        if t == "sample":
            if not bounded(x) or form(x) not in d["forms"]:
                return False
            continue
        try:
            if kind(x) != t:
                return False
        except ValueError:
            return False
        if t != "int" and not d["minLen"] <= len(x) <= d["maxLen"]:
            return False
        if t == "str":
            if "choices" in d and x not in d["choices"]:
                return False
            if not set(x) <= set(d["alphabet"]):
                return False
        elif t == "int[]":
            if d.get("sorted") and x != sorted(x):
                return False
            if d.get("unique") and len(x) != len(set(x)):
                return False
            if any(not d["min"] <= v <= d["max"] for v in x):
                return False
        elif not d["min"] <= x <= d["max"]:
            return False
    return all(
        "le_len" not in d or (d["le_len"] < len(args) and x <= len(args[d["le_len"]]))
        for d, x in zip(dom, args, strict=False)
    )


def prepare(b):
    need(type(b) is dict, "请提供作业 JSON 对象")
    title = b.get("title", "自定义题")
    desc = b.get("prompt")
    rubric = b.get("rubric", "")
    name = b.get("function")
    need(
        isinstance(name, str)
        and name.isidentifier()
        and not keyword.iskeyword(name)
        and not name.startswith("_")
        and len(name) <= 60,
        "请填合法的 Python 函数名，不含括号且不以下划线开头",
    )
    need(
        all(type(s) is str for s in (title, desc, rubric))
        and desc.strip()
        and len(title) <= 100
        and len(desc) + len(rubric) <= 3800,
        "请填写题面。题面与评分要求合计不超过 3800 字",
    )
    seen = {}
    mode = b.get("compare", "exact")
    need(mode in ("exact", "lower", "round2", "float01"), "不支持的判定方式")
    for k in ("tests", "confirmed", "reserve"):
        seq = b.get(k, [])
        need(
            type(seq) is list and (1 if k == "tests" else 0) <= len(seq) <= 2000,
            "原始用例至少 1 条，每组最多 2000 条",
        )
        for z in seq:
            need(
                type(z) is dict
                and {"args", "expected"} <= set(z) <= {"args", "expected", "after", "accepted"}
                and type(z["args"]) is list
                and 1 <= len(z["args"]) <= 8
                and bounded(z["args"])
                and output(z["expected"]),
                "用例格式需为 args 位置参数数组、expected 标准输出，且在安全大小范围内",
            )
            if "after" in z:
                need(bounded(z["after"]), "调用后状态格式异常")
            if "accepted" in z:
                need(
                    type(z["accepted"]) is list
                    and z["accepted"]
                    and bounded(z["accepted"])
                    and any(equal(unbox(z["expected"]), unbox(val)) for val in z["accepted"]),
                    "多解用例需包含预期答案",
                )
            sig = dump(z["args"])
            need(
                sig not in seen or (k == "tests" and seen[sig] == (k, dump(z))),
                "重复输入或相同输入存在冲突",
            )
            seen[sig] = (k, dump(z))
    tests = b["tests"]
    lengths = sorted({len(z["args"]) for z in tests})
    n = max(lengths)
    dom = b.get("domain")
    if dom is None:
        dom = [infer([z["args"][i] for z in tests if len(z["args"]) > i]) for i in range(n)]
        text = (desc + " " + rubric).lower()
        for i, d in enumerate(dom):
            # Sparse optional string columns are treated as observed categories, never random substrings.
            if i >= min(lengths) and d["type"] == "str":
                d["choices"] = sorted({z["args"][i] for z in tests if len(z["args"]) > i})
            if d["type"] == "int":
                vals = [z["args"][i] for z in tests if len(z["args"]) > i]
                if min(vals) > 0 and re.search(r"positive integer|all positive|正整数", text):
                    d["min"] = 1
                    if (
                        len(set(vals)) >= 3
                        and max(vals) - min(vals) + 1 == len(set(vals))
                        and d["max"] < 1000
                    ):
                        d["max"] += 1
                if min(vals) > 100 and max(vals) - min(vals) < min(vals):
                    d["min"] = min(vals)
    validate_domain(dom, n)
    rules = relations(desc + " " + rubric, [unbox(z["args"]) for z in tests])
    for k in ("tests", "confirmed", "reserve"):
        for i, z in enumerate(b.get(k, [])):
            ar = z["args"]
            need(
                len(ar) in lengths and valid(dom[: len(ar)], ar),
                f"{k} 第 {i + 1} 条不符合输入域，请调整参数范围或用例",
            )
    after = any("after" in z for z in tests)
    need(not after or all("after" in z for z in tests), "需为每条原测提供调用后状态")
    all_examples = [*tests, *b.get("confirmed", []), *b.get("reserve", [])]
    ref = b.get("reference") or ""
    need(type(ref) is str and len(ref) <= 10000, "参考函数需为纯 Python 源码")
    return {
        "title": title,
        "function": name,
        "prompt": desc,
        "rubric": rubric,
        "tests": tests,
        "confirmed": b.get("confirmed", []),
        "reserve": b.get("reserve", []),
        "domain": dom,
        "reference": ref.strip(),
        "lengths": lengths,
        "relations": rules,
        "compare": mode,
        "after": after,
        "watch_after": any("after" in z for z in all_examples),
        "multiple": any(len(t.get("accepted", [])) > 1 for t in all_examples),
    }


def compatible(s, args):
    if not (
        type(args) is list
        and len(args) in s["lengths"]
        and bounded(args)
        and valid(s["domain"][: len(args)], args)
    ):
        return False
    try:
        return obey(unbox(args), s["relations"])
    except (IndexError, TypeError):
        # sample 允许多种形状。形状变化时不能继续套用针对列表或数值推断的关系。
        return False


def allowed(s):
    keys = ["output", "sort", "loop", "boolean", "fresh", "unchanged"]
    if not any(d["type"] == "int[]" for d in s["domain"]):
        keys.remove("unchanged")
    if not all(type(z["expected"]) is list for z in s["tests"]):
        keys.remove("fresh")
    if not all(type(z["expected"]) is bool for z in s["tests"]):
        keys.remove("boolean")
    return {k: TOOLS[k] for k in keys}


def edges(d):
    lo, hi = d["min"], d["max"]
    return list(
        dict.fromkeys(
            x for x in (lo, hi, 0, 1, -1, lo + 1, hi - 1, (lo + hi) // 2) if lo <= x <= hi
        )
    )


def draw(r, d):
    if d["type"] == "int":
        return r.choice(edges(d)) if r.random() < 0.62 else r.randint(d["min"], d["max"])
    n = r.choice([d["minLen"], d["maxLen"], r.randint(d["minLen"], d["maxLen"])])
    if d["type"] == "str":
        return "".join(r.choices(d["alphabet"], k=n))
    if d.get("unique"):
        vals = range(d["min"], d["max"] + 1)
        v = r.sample(vals, min(len(vals), n))
    else:
        v = [draw(r, {"type": "int", "min": d["min"], "max": d["max"]}) for _ in range(n)]
    return sorted(v) if d.get("sorted") else v


def basic(s, probes):
    """Build a disjoint deterministic holdout BEFORE considering model probes."""
    dom = s["domain"]
    seen = {dump(z["args"]) for k in ("tests", "confirmed", "reserve") for z in s[k]}
    r = random.Random(9031)
    pool = {}
    for _ in range(320):
        x = [draw(r, d) for d in dom]
        if valid(dom, x) and dump(x) not in seen:
            pool[dump(x)] = x
    full = list(pool)
    r.shuffle(full)
    hidden = [pool[k] for k in full[: min(32, len(full) // 4)]] if s["reference"] else []
    seen.update(map(dump, hidden))
    picks = []

    def add(x):
        if valid(dom, x) and dump(x) not in seen and len(picks) < 96:
            picks.append(x)
            seen.add(dump(x))

    need(type(probes) is list and len(probes) <= 8, "额外探针最多 8 条")
    for x in probes:
        add(x)
    for test in s["tests"][:8]:
        args = test["args"]
        for j, (d, v) in enumerate(zip(dom, args, strict=False)):

            def put(y, args=args, j=j):
                add(args[:j] + [y] + args[j + 1 :])

            if d["type"] == "int":
                for x in [v - 1, v + 1] + edges(d):
                    put(x)
            else:
                for x in (v[:0], v[:1], v[-1:], v[::-1], v + v[:1], v[:1] * 2):
                    put(x)
                if type(v) is list:
                    for x in list(dict.fromkeys([w for w in args if type(w) is int] + edges(d))):
                        for y in (
                            [x],
                            [x, x],
                            [x - 1, x, x + 1],
                            [x, x - 1, x],
                            v + [x],
                        ):
                            put(y)
                elif v:
                    for x in d["alphabet"][:4]:
                        put(x)
                        put(x + x)
                        put(v + x)
    for k in full:
        add(pool[k])
    return sorted(picks, key=lambda x: (len(dump(x)), dump(x))), hidden


def propose(s, probes):
    if s["multiple"]:
        return [], []
    simple = len(s["lengths"]) == 1 and all(d["type"] != "sample" for d in s["domain"])
    visible, hold = basic(s, probes) if simple else ([], [])
    seen = {dump(z["args"]) for k in ("tests", "confirmed", "reserve") for z in s[k]}

    def take(seq, n):
        out = []
        for x in seq:
            if compatible(s, x) and dump(x) not in seen:
                seen.add(dump(x))
                out.append(x)
                if len(out) == n:
                    break
        return out

    hidden = take(hold, 32)
    bank = []
    if not simple or len(hidden) < 32 or s["relations"]:
        pool = {}
        for x in neighbours(s):
            if compatible(s, x) and dump(x) not in seen:
                pool[dump(x)] = x
            if len(pool) > 420:
                break
        bank = list(pool.values())
        random.Random(725).shuffle(bank)
        if s["reference"] and len(hidden) < 32 and len(bank) >= 4:
            hidden += take(bank, min(32 - len(hidden), len(bank) // 4))
    picks = take(list(probes) + visible + bank, 96)
    return sorted(picks, key=lambda x: (len(dump(x)), dump(x))), hidden
