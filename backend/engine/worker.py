"""v8.2 练习执行器的独立子进程。只在本机受控环境处理已确认来源的练习。

不得将此文件当作生产沙箱。主服务调用 execution.execute，禁止直接调用本模块。
"""

import __future__

import ast
import builtins
import json
import string
import sys
from pathlib import Path

if __name__ != "__main__":
    raise ImportError("worker 只能作为独立程序启动")

# -I 隔离了项目路径；仅在受信任的源目录查找内部工具，不使用上传路径。
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.engine.limits import apply_limits  # noqa: E402
from backend.engine.policy import _FormatGuard, validate  # noqa: E402
from backend.engine.typed import bounded, box, unbox  # noqa: E402


def audit(event, args):
    if event.startswith(("open", "socket.", "os.", "subprocess.", "ctypes.", "shutil.")):
        raise PermissionError("练习代码不允许访问系统资源")


def safe_format(template, *args, **kwargs):
    if type(template) is not str:
        raise PermissionError
    for _, field, spec, conv in string.Formatter().parse(template):
        if spec or conv or (field and not field.isidentifier() and not field.isdecimal()):
            raise PermissionError
    return template.format(*args, **kwargs)


# 保留常用基础类型与函数，不把宿主命名空间放进学生函数。
ALLOWED = """abs all any ascii bin bool bytes bytearray chr complex dict divmod enumerate filter
float format frozenset hash hex int isinstance issubclass iter len list map max min next oct ord
pow range repr reversed round set slice sorted str sum tuple type zip
Exception AssertionError ValueError TypeError KeyError IndexError ZeroDivisionError RuntimeError"""


def run_case(fn, args, watch):
    args = unbox(args)
    before = repr(args)
    used_sort = False

    def trace(frame, event, func):
        nonlocal used_sort
        if event != "c_call" or frame.f_code.co_filename != "<submission>":
            return
        if func is sorted or (
            getattr(func, "__name__", "") == "sort"
            and isinstance(getattr(func, "__self__", None), list)
        ):
            used_sort = True

    try:
        sys.setprofile(trace)
        try:
            answer = fn(*args)
        finally:
            sys.setprofile(None)
    except BaseException as exc:
        return {"error": type(exc).__name__}
    try:
        encoded = box(answer)
        after = box(args[0]) if watch else None
        if not bounded(encoded) or not bounded(after):
            return {"error": "OutputLimit"}
        return {
            "value": {
                "answer": encoded,
                "after": after,
                "fresh": type(answer) is list and all(answer is not x for x in args),
                "changed": repr(args) != before,
                "sorted": used_sort,
            }
        }
    except (ValueError, OverflowError, TypeError, RecursionError):
        return {"error": "OutputLimit"}


def execute_job(job):
    tree, loop = validate(job, job["code"])
    tree = ast.fix_missing_locations(_FormatGuard().visit(tree))
    # 延迟类型注解求值，避免函数定义阶段执行学生表达式。
    program = compile(
        tree, "<submission>", "exec", flags=__future__.annotations.compiler_flag, dont_inherit=True
    )
    safe = {name: getattr(builtins, name) for name in ALLOWED.split()}
    safe["print"] = lambda *args, **kwargs: None
    scope = {"__builtins__": safe, "_eg_format": safe_format}
    sys.addaudithook(audit)
    exec(program, scope)
    rows, size = [], 0
    for args in job["inputs"]:
        row = run_case(scope[job["function"]], args, job["after"])
        size += len(json.dumps(row, ensure_ascii=False, allow_nan=False).encode("utf-8"))
        if size > 4_000_000:
            return {"fatal": "单批输出超过限制"}
        rows.append(row)
    return {"loop": loop, "rows": rows}


def main():
    apply_limits()
    job = json.load(sys.stdin)
    try:
        result = execute_job(job)
        raw = json.dumps(result, ensure_ascii=False, allow_nan=False).encode("utf-8")
    except ValueError as exc:
        raw = json.dumps({"fatal": str(exc)[:160]}).encode()
    except BaseException:
        raw = json.dumps({"fatal": "语法或执行环境不支持此函数"}).encode()
    sys.stdout.buffer.write(raw)


main()
