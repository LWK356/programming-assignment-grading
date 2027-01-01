"""双击包与源代码共用本地入口。首次设置主管密码，只监听回环地址。"""

import argparse
import logging
import socket
import threading
from getpass import getpass
from pathlib import Path

import uvicorn

from ..books.store import DEFAULT_DATA
from ..model import LocalModel
from ..student.errors import Fault
from ..student.launch import HOST, open_when_ready, reserve
from .app import create_app
from .store import DEMO_FILE, campus_dir


def main(argv=None):
    parser = argparse.ArgumentParser(description="EduGrade · 校内账号联调（本机虚构数据）")
    parser.add_argument("--port", type=int, default=6010)
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA / "campus")
    parser.add_argument(
        "--demo", action="store_true", help="用独立的 demo/ 子目录，首次自动初始化虚构师生"
    )
    parser.add_argument("--frontend-dist", type=Path, help="指定含 campus.html 的前端构建目录")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--model", default="", help="本机 SGLang 模型别名。留空只用规则")
    parser.add_argument("--model-port", type=int, default=30000, help="只连接本机回环地址")
    parser.add_argument("--timeout", type=int, default=120, help="单次推理超时秒数")
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("请提供 0 到 65535 内的端口。")
    try:
        model = LocalModel(args.model, args.model_port, args.timeout)
    except ValueError as exc:
        parser.error(str(exc))
    logging.basicConfig(level=logging.WARNING)
    directory = campus_dir(args.data_dir, args.demo)
    database = directory / "campus.sqlite3"
    first = not database.exists() or database.stat().st_size == 0
    print("EduGrade  ·  统一登录与教务管理     本机联调  /  虚构账号")
    print("主管账号 admin01     数据目录", directory.resolve())
    print("教师质检", f"本机 SGLang · {model.name}（待验证）" if model.name else "本机规则")
    if first and not args.demo:
        print("第一次启动，请为 admin01 自行设置演示密码。不要使用真实密码。输入时屏幕不显示字符。")
        while True:
            secret = getpass("新密码（10 到 128 个字符） > ")
            if not 10 <= len(secret) <= 128 or secret.strip().casefold() in {"", "admin01"}:
                print("密码长度不合适，请重新输入。")
            elif secret != getpass("请再输一次 > "):
                print("两次输入不同，请重新设置。")
            else:
                break
    else:
        secret = None
    try:
        app = create_app(
            args.data_dir,
            initial_password=secret,
            demo_logins=args.demo,
            frontend_dist=args.frontend_dist,
            model=model,
        )
    except (Fault, ValueError, OSError) as exc:
        parser.error(str(exc))
    del secret
    with socket.socket() as sock:
        port = reserve(sock, args.port)
        url = f"http://{HOST}:{port}/"
        config = uvicorn.Config(
            app,
            host=HOST,
            port=port,
            access_log=False,
            proxy_headers=False,
            server_header=False,
            ws="none",
            log_level="warning",
        )
        server = uvicorn.Server(config)
        print("校园页面", "React" if app.state.campus_page else "内置联调页")
        if args.demo:
            print("独立演示库 · 各账号初始口令仅在首次创建时写入", directory.resolve() / DEMO_FILE)
        elif first:
            print("首次使用先在用户列表为演示师生分别设置密码。")
        print("浏览器打开", url, flush=True)
        print("关闭服务按 Ctrl+C。", flush=True)
        if not args.no_browser:
            threading.Thread(target=open_when_ready, args=(server, url), daemon=True).start()
        server.run(sockets=[sock])


if __name__ == "__main__":
    main()
