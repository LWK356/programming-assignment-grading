"""手动执行的本机模型联验。普通启动、自检和测试均不从这里连接实际模型。"""

import argparse
import getpass
import json
import time
import warnings
from pathlib import Path

import httpx

from .codec import decode
from .selfcheck import read


def check(port: int, *, teacher=None, password=None) -> dict:
    # 仅使用本机端口。凭据只交给校园登录接口，报告不保存会话或请求体。
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False) as client:
        return _exercise(client, teacher, password)


def _exercise(client, teacher, password):
    record = {"source": "local-http", "real_weights_verified": False, "steps": [], "ok": False}

    def request(path, body=None):
        timeout = {
            "/api/new/plan": 310,
            "/api/new/scan": 90,
            "/api/new/repair": 1000,
        }.get(path, 8)
        start = time.monotonic()
        method = "GET" if body is None else "POST"
        response = client.request(method, path, json=body, timeout=timeout)
        record["steps"].append(
            {
                "path": path,
                "http": response.status_code,
                "ms": round((time.monotonic() - start) * 1000),
            }
        )
        response.raise_for_status()
        return decode(response.content)

    phase = "模型状态"
    try:
        if teacher is not None:
            phase = "校园教师登录"
            if request("/healthz")["app"] != "EduGrade-Campus":
                record["stop"] = "请指定校园版端口，未发送登录信息"
                return record
            user = request("/api/auth/login", {"account": teacher, "password": password})
            client.headers["X-CSRF-Token"] = user["csrf_token"]
            if user["role"] != "teacher":
                record["stop"] = "请使用教师账号联验"
                return record
            phase = "模型状态"
        status = request("/api/tasks")["model"]
        if status["ok"] is not True:
            record["stop"] = "模型未启用或启动时指定的别名未就绪"
            return record
        phase = "模型规划"
        plan = request("/api/new/plan", {**read("plan-cpu"), "mode": "model"})
        if plan["mode"] != "model" or not isinstance(plan["metric"], dict):
            raise ValueError("未获得模型规划")
        record["plan"] = {
            "tools": sorted(plan["selected"]),
            "probes": len(plan["probes"]),
            "manual": len(plan["manual"]),
            "usage": {k: plan["metric"].get(k) for k in ("ms", "prompt", "tokens", "cached")},
        }
        phase = "复查"
        # 先按团队已经核对过的固定测试条件复查。模型无权启用自己的工具或执行输入。
        scan = request("/api/new/scan", read("scan-exclude-0"))
        if [row["id"] for row in scan["rows"] if row["status"] == "flag"] != ["S02"]:
            raise ValueError("未复现约定的扫描")
        record["holdout"] = scan["holdout"]
        phase = "模型试改"
        result = request("/api/new/repair", {"id": "S02", "mode": "model", "token": scan["token"]})
        record["rounds"] = [{k: t[k] for k in ("turn", "n", "valid")} for t in result["trace"]]
        record["ok"] = (
            result["ok"] is True and bool(result.get("code")) and bool(result.get("diff"))
        )
        if not record["ok"]:
            record["stop"] = "本次候选未通过。请在页面查看可见证据和结论"
    except (httpx.HTTPError, ValueError, KeyError, TypeError, RecursionError):
        if not teacher and record["steps"] and record["steps"][-1]["http"] == 401:
            record["stop"] = "校园版需要登录，请加 --teacher 教师账号"
        else:
            record["stop"] = phase + "未完成。请检查端口、接口和对应服务的脱敏日志"
    finally:
        if "X-CSRF-Token" in client.headers:
            try:
                request("/api/auth/logout", {})
            except (httpx.HTTPError, ValueError):
                record["ok"] = False
                record["stop"] = "未确认联验会话已退出，请检查校园服务"
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--teacher", help="校园版教师账号，密码通过终端隐藏输入")
    parser.add_argument("--port", type=int, help="校园版默认 6010，独立演练默认 6006")
    parser.add_argument("--save", type=Path, help="可选，保存到一个新 JSON 文件")
    args = parser.parse_args()
    if args.port is None:
        args.port = 6010 if args.teacher else 6006
    if not 1 <= args.port <= 65535:
        parser.error("请指定有效的业务服务端口")
    if args.save and args.save.exists():
        parser.error("记录文件已经存在，请换一个新文件名")
    print("合成题联验。在线时会请求模型。结果只证明接口和复验行为，真实权重仍需现场核对。")
    password = None
    if args.teacher:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                password = getpass.getpass("教师演示密码 > ")
        except (EOFError, getpass.GetPassWarning):
            parser.error("请在支持隐藏输入的终端运行校园联验")
    record = check(args.port, teacher=args.teacher, password=password)
    raw = json.dumps(record, ensure_ascii=False, indent=2)
    print(raw)
    if args.save:
        args.save.parent.mkdir(parents=True, exist_ok=True)
        with args.save.open("x", encoding="utf-8") as out:
            out.write(raw + "\n")
    return 0 if record["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
