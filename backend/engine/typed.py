# 赛前来源：EduGrade 8.2 的 openwork/typed.py。改动范围见 PROVENANCE.md。
"""Closed, bounded value format. No eval, pickles or user-provided comparator code."""

import json
import math


def box(x):
    if type(x) is tuple:
        return {"$tuple": [box(i) for i in x]}
    if type(x) is list:
        return [box(i) for i in x]
    if type(x) is dict:
        if any(type(k) is not str or k.startswith("$") for k in x):
            return {"$map": [[box(k), box(v)] for k, v in x.items()]}
        return {k: box(v) for k, v in x.items()}
    if x is None or type(x) in (int, float, bool, str):
        return x
    raise ValueError("无法无损转换该字面量")


def unbox(x):
    if type(x) is list:
        return [unbox(v) for v in x]
    if type(x) is dict:
        if set(x) == {"$tuple"}:
            if type(x["$tuple"]) is not list:
                raise ValueError("元组标签不合法")
            return tuple(unbox(v) for v in x["$tuple"])
        if set(x) == {"$map"}:
            pairs = x["$map"]
            if type(pairs) is not list or any(type(p) is not list or len(p) != 2 for p in pairs):
                raise ValueError("映射标签不合法")
            try:
                out = {unbox(k): unbox(v) for k, v in pairs}
            except TypeError as e:
                raise ValueError("映射键不可哈希") from e
            if len(out) != len(pairs):
                raise ValueError("重复映射键")
            return out
        if any(k.startswith("$") for k in x):
            raise ValueError("特殊字典键需使用 $map")
        return {k: unbox(v) for k, v in x.items()}
    return x


def admissible(x, depth=0):
    if depth > 10:
        return False
    if type(x) is int:
        return abs(x) <= 10**15
    if type(x) is float:
        return math.isfinite(x) and abs(x) <= 10**15
    if type(x) is str:
        return len(x) <= 16000
    if type(x) in (list, tuple):
        return len(x) <= 1024 and all(admissible(t, depth + 1) for t in x)
    if type(x) is dict:
        return len(x) <= 1024 and all(admissible(t, depth + 1) for p in x.items() for t in p)
    return x is None or type(x) is bool


def bounded(x):
    try:
        return (
            admissible(unbox(x))
            and len(json.dumps(x, ensure_ascii=False, allow_nan=False)) <= 32000
        )
    except (TypeError, ValueError, RecursionError):
        return False


def equal(x, y, mode="exact"):
    if type(x) in (int, float) and type(y) in (int, float):
        if mode == "round2":
            return round(x, 2) == round(y, 2)
        if mode == "float01":
            return isinstance(x, float) and abs(x - y) < 0.01
        return x == y
    if type(x) is not type(y):
        return False
    if type(x) is str and mode == "lower":
        return x.lower() == y.lower()
    if type(x) in (list, tuple):
        return len(x) == len(y) and all(equal(a, b, mode) for a, b in zip(x, y, strict=False))
    if type(x) is dict:
        return x.keys() == y.keys() and all(equal(x[k], y[k], mode) for k in x)
    return x == y


def accept(answer, test, mode):
    actual = unbox(answer)
    return any(equal(actual, unbox(val), mode) for val in test.get("accepted", [test["expected"]]))
