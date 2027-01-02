"""主服务只传 JSON，永远不导入或执行提交文件。"""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from .spec import need, output

WORKER = Path(__file__).with_name("worker.py").resolve()
# Windows 虚拟环境的启动器会再次创建进程。直接启用标准库解释器才能可靠地超时回收。
PYTHON = sys._base_executable if os.name == "nt" else sys.executable
BATCH_SIZE = 256
TIMEOUT = 7


def _batch(spec, code, inputs):
    job = {
        "code": code,
        "function": spec["function"],
        "lengths": spec["lengths"],
        "after": spec["watch_after"],
        "inputs": inputs,
    }
    payload = json.dumps(job, ensure_ascii=False, allow_nan=False).encode("utf-8")
    # 每批独立目录和环境，无密钥、无调用方 PATH，不通过命令行传源码。
    env = {k: v for k, v in os.environ.items() if k.upper() == "SYSTEMROOT"}
    with tempfile.TemporaryDirectory(prefix="edugrade-") as workdir:
        try:
            result = subprocess.run(
                [PYTHON, "-I", "-S", "-B", "-X", "utf8", str(WORKER)],
                input=payload,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=env,
                cwd=workdir,
                timeout=TIMEOUT,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("程序运行超时，转人工复核") from exc
    need(result.returncode == 0 and result.stdout, "执行进程未完成，可能超过资源预算")
    try:
        reply = json.loads(result.stdout)
    except (ValueError, RecursionError) as exc:
        raise ValueError("执行进程返回格式异常") from exc
    if "fatal" in reply:
        raise ValueError(reply["fatal"])
    need(len(reply["rows"]) == len(inputs), "部分测试未执行完成")
    return reply["loop"], reply["rows"]


def execute(spec, code, args, probe_ref=False):
    """保持原测顺序；单个学生执行失败交给 audit 标记 skip。"""
    loop, rows = False, []
    for offset in range(0, len(args), BATCH_SIZE):
        loop, batch = _batch(spec, code, args[offset : offset + BATCH_SIZE])
        for row in batch:
            value = row.get("value")
            if value is not None:
                need(output(value["answer"]) and output(value["after"]), "返回值超出支持范围")
            elif row.get("error") in {
                "TimeoutError",
                "MemoryError",
                "PermissionError",
                "OutputLimit",
                "RecursionError",
            } and not (probe_ref and row["error"] == "OutputLimit"):
                raise ValueError("超过执行预算或遇到不支持的操作")
            rows.append(row)
    return loop, rows
