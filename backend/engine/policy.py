# 赛前来源：EduGrade 8.2 的 openwork/checks.py、quality/observe.py。改动范围见 PROVENANCE.md。
"""子进程运行前的语法检查。仅供本机可信练习。"""

import ast
import builtins


def need(ok, message):
    if not ok:
        raise ValueError(message)


BLOCK = {
    "exec",
    "eval",
    "compile",
    "open",
    "help",
    "input",
    "globals",
    "locals",
    "vars",
    "dir",
    "exit",
    "quit",
    "breakpoint",
    "getattr",
    "setattr",
    "delattr",
    "memoryview",
}
METHODS = {
    "append",
    "clear",
    "copy",
    "count",
    "extend",
    "fromkeys",
    "index",
    "insert",
    "keys",
    "pop",
    "remove",
    "reverse",
    "sort",
    "nlargest",
    "add",
    "items",
    "get",
    "values",
    "update",
    "discard",
    "split",
    "lower",
    "upper",
    "join",
    "strip",
    "startswith",
    "endswith",
}


def reserved_name(key: str) -> bool:
    return key.startswith(("_eg_", "__")) or key in BLOCK


def validate(s, code):
    need(type(code) is str and 0 < len(code.strip()) <= 10000, "源码为空或超过 10000 字")
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError, RecursionError) as e:
        raise ValueError("语法异常，行 " + str(getattr(e, "lineno", "?"))) from e
    need(
        all(isinstance(x, ast.FunctionDef) for x in tree.body),
        "仅接受函数定义，不含导入、顶层调用或打印",
    )
    names = [x.name for x in tree.body]
    need(
        len(names) == len(set(names)) and s["function"] in names,
        "需要定义入口函数 " + s["function"],
    )
    parents = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    for n in ast.walk(tree):
        need(
            not isinstance(
                n,
                (
                    ast.Import,
                    ast.ImportFrom,
                    ast.ClassDef,
                    ast.AsyncFunctionDef,
                    ast.Global,
                    ast.Nonlocal,
                    ast.With,
                    ast.Try,
                    ast.TryStar,
                    ast.Lambda,
                    ast.Yield,
                    ast.YieldFrom,
                    ast.AsyncFor,
                ),
            ),
            "不支持 " + type(n).__name__,
        )
        if isinstance(n, (ast.FunctionDef, ast.Name, ast.arg)):
            key = (
                n.name
                if isinstance(n, ast.FunctionDef)
                else (n.arg if isinstance(n, ast.arg) else n.id)
            )
            need(
                not reserved_name(key),
                "保留或禁用的名称 " + key,
            )
        if isinstance(n, ast.FunctionDef):
            a = n.args
            need(
                not (
                    n.decorator_list
                    or n.name in vars(builtins)
                    or any(not isinstance(x, ast.Constant) for x in a.defaults)
                    or a.kw_defaults
                    or a.kwonlyargs
                    or a.vararg
                    or a.kwarg
                    or getattr(n, "type_params", [])
                ),
                "请移除装饰器、非常量默认值、可变参数和内置函数重名",
            )
        if isinstance(n, ast.Attribute):
            if n.attr == "format":
                need(id(n) in parents, "仅允许直接格式化调用")
                continue
            need(
                n.attr
                in METHODS
                | {
                    "isalpha",
                    "isdigit",
                    "isupper",
                    "islower",
                    "isspace",
                    "replace",
                    "find",
                    "capitalize",
                    "splitlines",
                },
                "不支持属性 " + n.attr,
            )
    fn = next(x for x in tree.body if x.name == s["function"])
    need(
        len(fn.args.args) + len(fn.args.posonlyargs) - len(fn.args.defaults) <= min(s["lengths"])
        and len(fn.args.args) + len(fn.args.posonlyargs) >= max(s["lengths"]),
        "参数个数不符合测试",
    )
    return tree, any(isinstance(x, ast.For) for x in ast.walk(fn))


class _FormatGuard(ast.NodeTransformer):
    def visit_Call(self, node):
        node = self.generic_visit(node)
        if isinstance(node.func, ast.Attribute) and node.func.attr == "format":
            node.args.insert(0, node.func.value)
            node.func = ast.Name(id="_eg_format", ctx=ast.Load())
        return node
