"""手动执行的本机模型联验。普通启动、自检和测试均不从这里连接实际模型。"""

import argparse
import http.client
import json
import time
from pathlib import Path

from .codec import decode
from .selfcheck import read


def check(port: int) -> dict:
    # 只向本机已启动的业务服务发送合成题，绝不自行配置外部推理地址。
    record = {"source": "local-http", "real_weights_verified": False, "steps": [], "ok": False}

    def request(path, body=None):
        timeout = {
            "/api/tasks": 8,
            "/api/new/plan": 310,
            "/api/new/scan": 90,
            "/api/new/repair": 1000,
        }
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout[path])
        method = "GET" if body is None else "POST"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        start = time.monotonic()
        try:
            conn.request(method, path, data, {"Content-Type": "application/json"})
            response = conn.getresponse()
            record["steps"].append(
                {
                    "path": path,
                    "http": response.status,
                    "ms": round((time.monotonic() - start) * 1000),
                }
            )
            if response.status != 200:
                raise ValueError("请求失败")
            return decode(response.read(1_000_000))
        finally:
            conn.close()

    phase = "模型状态"
    try:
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
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, RecursionError):
        record["stop"] = phase + "未完成。请检查端口、接口和对应服务的脱敏日志"
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=6006, help="本机 FastAPI 端口，默认 6006")
    parser.add_argument("--save", type=Path, help="可选，保存到一个新 JSON 文件")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("请指定有效的业务服务端口")
    if args.save and args.save.exists():
        parser.error("记录文件已经存在，请换一个新文件名")
    print("合成题联验。在线时会请求模型。结果只证明接口和复验行为，真实权重仍需现场核对。")
    record = check(args.port)
    raw = json.dumps(record, ensure_ascii=False, indent=2)
    print(raw)
    if args.save:
        args.save.parent.mkdir(parents=True, exist_ok=True)
        with args.save.open("x", encoding="utf-8") as out:
            out.write(raw + "\n")
    return 0 if record["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
