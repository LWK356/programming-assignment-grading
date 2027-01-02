# 赛前来源：EduGrade 8.2 的 openwork/explore.py。改动范围见 PROVENANCE.md。
"""Conservative, data-driven relationships and structural mutations. Never reads submissions."""

import itertools
import random
import re

from .typed import box, unbox


def relations(text, examples):
    flat = " ".join(text.lower().split())
    cols = list(zip(*examples, strict=False))
    rel = []

    def add(kind, *ix):
        rel.append([kind, *ix])

    ints = [j for j, c in enumerate(cols) if all(type(v) is int for v in c)]
    seq = [j for j, c in enumerate(cols) if all(type(v) in (tuple, list) for v in c)]
    if len(ints) > 1 and re.search("sorted|ascending|non.decreasing|<=|≤|升序|递增|不大于", flat):
        for i, j in zip(ints, ints[1:], strict=False):
            if all(a <= b for a, b in zip(cols[i], cols[j], strict=False)):
                add("le", i, j)
    for i in seq:
        col = cols[i]
        # 样例全非空只是一条线索。题面明确允许空输入时，不能将它排除。
        empty_allowed = re.search(
            r"空(?:列表|数组|序列|串|输入|集合|元组)|empty (?:array|input|list|sequence|tuple)",
            flat,
        )
        if not empty_allowed and all(len(v) > 0 for v in col):
            add("nonempty", i)
        if all(len(v) % 2 == 1 for v in col) and re.search(r"\bodd\b|奇数", flat):
            add("odd", i)
        if re.search("no duplicates|without duplicates|不重复|没有重复", flat) and all(
            len({repr(z) for z in v}) == len(v) for v in col
        ):
            add("unique", i)
        for j in seq:
            if (
                j > i
                and re.search("same length|equal length|等长|长度相同", flat)
                and all(len(x) == len(y) for x, y in zip(col, cols[j], strict=False))
            ):
                add("length", i, j)
        for j in ints:
            if re.search("index|indices|下标|索引", flat) and all(
                0 <= x < len(v) for v, x in zip(col, cols[j], strict=False)
            ):
                add("index", i, j)
        for j, c in enumerate(cols):
            if (
                i != j
                and len(col) >= 3
                and all(type(x) is str and x in v for v, x in zip(col, c, strict=False))
            ):
                add("member", i, j)
    return rel


def obey(args, rules):
    for op, i, *rest in rules:
        v = args[i]
        w = args[rest[0]] if rest else None
        if op == "le" and v > w:
            return False
        if op == "nonempty" and not v:
            return False
        if op == "odd" and len(v) % 2 != 1:
            return False
        if op == "unique" and len({repr(x) for x in v}) < len(v):
            return False
        if op == "length" and len(v) != len(w):
            return False
        if op == "index" and not 0 <= w < len(v):
            return False
        if op == "member" and w not in v:
            return False
    return True


def mutations(x):
    if type(x) in (tuple, list):
        if x:
            yield x[::-1]
            yield x[:1]
            yield x[-1:]
            yield x[1:]
            yield x[:-1]
            yield x[:1] * 2
            yield x + x[:1]
            yield x[-1:] + x[:-1]
            if len(x) > 1:
                yield x[:2] + x[1:2]
            for i, v in enumerate(x[:3]):
                if type(v) is list:
                    for alt in mutations(v):
                        if alt:
                            yield type(x)([*x[:i], alt, *x[i + 1 :]])
                if type(v) in (float, int):
                    for a in (x[0], x[-1]):
                        yield type(x)([*x[:i], a, *x[i + 1 :]])
    elif type(x) is dict:
        for k in list(x)[:6]:
            yield {k: x[k]}
            yield {n: v for n, v in x.items() if n != k}
    elif type(x) is int:
        for v in (x - 1, x + 1, 1, 0):
            yield v
    elif type(x) is str and x:
        yield x[::-1]
        yield x[:1]
        yield x + x[:1]


def neighbours(s):
    demos = [unbox(t["args"]) for t in s["tests"]]
    rnd = random.Random(317)
    cols = list(zip(*demos, strict=False))
    for xs in demos[:32]:
        for i, x in enumerate(xs):
            variants = itertools.chain(
                itertools.islice(mutations(x), 24), [d[i] for d in demos[:10] if len(d) > i]
            )
            for y in variants:
                if type(x) is not type(y):
                    continue
                z = xs.copy()
                z[i] = y
                for op, k, *js in s["relations"]:
                    if op == "length" and i in (k, *js):
                        other = js[0] if i == k else k
                        if len(z[other]) >= len(y):
                            z[other] = z[other][: len(y)]
                    if op == "member" and i == k and y:
                        z[js[0]] = y[-1]
                yield box(z)
            if type(x) is dict:
                for j, w in enumerate(xs):
                    if j != i and type(w) is dict:
                        yield box(xs[:i] + [w.copy()] + xs[i + 1 :])
    for _ in range(280):
        a = list(rnd.choice(demos))
        for i, x in enumerate(a):
            if type(x) in (list, tuple) and x and len(x) <= 100:
                pool = [
                    item
                    for row in demos[:20]
                    if len(row) > i and type(row[i]) is type(x)
                    for item in row[i]
                ]
                if pool:
                    a[i] = type(x)(rnd.choices(pool, k=len(x)))
            elif i < len(cols):
                a[i] = rnd.choice(cols[i])
        yield box(a)
