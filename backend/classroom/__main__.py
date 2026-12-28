"""联调课堂单进程入口。在专用数据库中联通教师台和学生练习，默认不连接任何模型。"""

import argparse
import logging
import socket
import threading
from pathlib import Path

import uvicorn

from ..app import create_app
from ..pages import DIST
from ..preview import UI
from ..student.launch import HOST, open_when_ready, reserve
from .access import Classroom


def main(argv=None):
    parser = argparse.ArgumentParser(description="EduGrade 师生联调 · 本机 CPU 练习")
    parser.add_argument("--port", type=int, default=6006, help="首选端口，0 表示自动选择")
    parser.add_argument("--data-dir", type=Path, help="课堂数据目录，默认 backend/private")
    parser.add_argument("--no-browser", action="store_true", help="只启动服务，不打开浏览器")
    args = parser.parse_args(argv)
    if not 0 <= args.port <= 65535:
        parser.error("端口需为 0 到 65535")
    logging.basicConfig(level=logging.WARNING)
    with socket.socket() as sock:
        port = reserve(sock, args.port)
        classroom = Classroom()
        app = create_app(classroom=classroom, data_dir=args.data_dir)
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host=HOST,
                port=port,
                access_log=False,
                proxy_headers=False,
                server_header=False,
                ws="none",
                log_level="warning",
            )
        )
        student = f"http://{HOST}:{port}/student.html"
        print(f"学生练习    {student}")
        print(f"教师工作台  http://localhost:{port}/teacher")
        print(f"教师口令    {classroom.code}", flush=True)
        print("本机教学演示，口令仅本次启动有效。请勿分享启动窗口。按 Ctrl+C 退出。", flush=True)
        if not (UI / "desk.html").is_file():
            print("未放入 Team83 教师页面，教师接口仍可用。详见 backend/README.md。", flush=True)
        if not (DIST / "student.html").is_file():
            print("缺少学生页构建文件，学生接口仍可用。可直接使用完整离线包。", flush=True)
        elif not args.no_browser:
            threading.Thread(target=open_when_ready, args=(server, student), daemon=True).start()
        server.run(sockets=[sock])


if __name__ == "__main__":
    main()
