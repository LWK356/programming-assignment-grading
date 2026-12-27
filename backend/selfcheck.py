"""无需前端或模型的真实 HTTP 演练。只提交仓库内的合成题，结束后关闭临时服务。"""

import argparse
import http.client
import json
import socket
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import uvicorn

from .app import create_app
from .books.check import check_book

EXAMPLES = Path(__file__).with_name("examples")
HOST = "127.0.0.1"


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


@contextmanager
def temporary_server(app):
    """让系统分配空闲端口。不会连接或停止用户原本运行的 6006 服务。"""
    with socket.socket() as sock:
        sock.bind((HOST, 0))
        port = sock.getsockname()[1]
        config = uvicorn.Config(
            app,
            host=HOST,
            port=port,
            access_log=False,
            log_config=None,
            ws="none",
            proxy_headers=False,
            timeout_graceful_shutdown=5,
        )
        server = uvicorn.Server(config)
        worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                require(worker.is_alive() and time.monotonic() < deadline, "临时服务未能启动")
                time.sleep(0.02)
            yield port
        finally:
            server.should_exit = True
            worker.join(timeout=10)
            require(not worker.is_alive(), "临时服务未能正常退出")


def read(name):
    return json.loads((EXAMPLES / (name + ".json")).read_text(encoding="utf-8"))


def save(folder, name, data):
    if folder is not None:
        with (folder / (name + ".json")).open("x", encoding="utf-8") as output:
            json.dump(data, output, indent=2, ensure_ascii=False)
            output.write("\n")


def exercise(port, folder=None):
    log = []

    def request(label, path, body=None, status=200, why=None):
        start = time.monotonic()
        conn = http.client.HTTPConnection(HOST, port, timeout=60)
        try:
            headers = {"Content-Type": "application/json"}
            payload = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
            conn.request("GET" if body is None else "POST", path, payload, headers)
            response = conn.getresponse()
            data = json.loads(response.read())
        finally:
            conn.close()
        require(response.status == status, f"{label} HTTP {response.status}，预期 {status}")
        if why is not None:
            require(data == {"error": why}, f"{label} 错误原因不符合约定")
        log.append(
            {"step": label, "status": status, "ms": round((time.monotonic() - start) * 1000)}
        )
        return data

    health = request("本机 CPU", "/api/tasks")
    require(health["model"]["ok"] is False, "默认不应连接模型")
    plan = request("规划", "/api/new/plan", read("plan-cpu"))
    require(plan["mode"] == "cpu" and set(plan["selected"]) == {"boolean"}, "计划与约定不同")
    print("通过  CPU 规划建议核对布尔返回值，未启用模型")
    batch = read("scan-first")
    excluded = read("scan-exclude-0")
    seen, snapshots = set(), []
    for label, body, flags in (
        ("01-first", batch, ["S02", "S03", "S04"]),
        ("02-excluded", excluded, ["S02"]),
        ("03-restored", batch, ["S02", "S03", "S04"]),
        ("04-excluded-again", excluded, ["S02"]),
    ):
        report = request(label, "/api/new/scan", body)
        token = report.pop("token")
        require(token and token not in seen, "重扫应生成新报告")
        seen.add(token)
        counts = report["counts"]
        require(
            counts == {"flag": len(flags), "old": 1, "skip": 1, "clear": 4 - len(flags)},
            "分类计数异常",
        )
        rows = {r["id"]: r for r in report["rows"]}
        require([i for i, r in rows.items() if r["status"] == "flag"] == flags, "待复核编号异常")
        require(rows["S02"]["hits"][0]["args"] == [14], "未发现第 14 天边界")
        require(
            report["total"] == 24 - len(body["exclude"]) and report["holdout"] == 8, "用例数量异常"
        )
        save(folder, label, report)
        snapshots.append(report)
        print(
            f"通过  {label}  待复核 {len(flags)}  {', '.join(flags)}  可见 {report['total']}  留出 8"
        )
    require(snapshots[0] == snapshots[2] and snapshots[1] == snapshots[3], "恢复或重复搁置不一致")
    fix = {"token": token, "id": "S02", "mode": "manual"}
    for label, code, ok in (
        ("正确手改", batch["task"]["reference"], True),
        ("错误手改", batch["students"]["S02"], False),
    ):
        result = request(label, "/api/new/repair", {**fix, "code": code})
        require(result["ok"] is ok and bool(result.get("diff")) == ok, label + "异常")
        require(ok or not {"code", "reason", "diff"} & result.keys(), "失败时不应透露修订内容")
        print(f"通过  {label}  ok={str(ok).lower()}  {result['message']}")
    request(
        "未确认", "/api/new/scan", read("scan-unconfirmed"), 400, "请确认可信来源、工具和输入域"
    )
    request("搁置原测", "/api/new/scan", read("scan-invalid-exclude"), 400, "只能搁置本轮自动补测")
    request(
        "报告无效",
        "/api/new/repair",
        {**fix, "token": "expired", "code": "pass"},
        400,
        "报告已过期，请重新复查",
    )
    request("没有旧课堂写分路由", "/api/decision", {}, 404, "没有这个地址")
    save(folder, "requests", log)
    print(f"通过  {len(log)} 次真实 HTTP 请求，含预期的 400 和 404。已排除令牌和源码。")
    return log


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--save", type=Path, help="可选。创建全新的文件夹，写入四份脱敏样例和请求摘要"
    )
    args = parser.parse_args()
    if args.save:
        args.save.mkdir(parents=True, exist_ok=False)
    with tempfile.TemporaryDirectory(prefix="edugrade-check-") as folder:
        directory = Path(folder)
        with temporary_server(create_app(data_dir=directory)) as port:
            exercise(port, args.save)
            check_book(port)
        restarted = create_app(data_dir=directory)
        saved = restarted.state.books.get("demo")
        require(
            not saved["published"] and saved["marks"]["S02"]["score"] == 97, "重启后批改记录不一致"
        )
        print("通过  重启后可读回 SQLite 草稿和撤回状态。自检用临时数据库随后清理。")


if __name__ == "__main__":
    main()
