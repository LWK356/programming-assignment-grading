"""双击体验入口。只在本次服务已经监听时打开网页，绝不接管已有端口。"""

import errno
import logging
import socket
import threading
import time
import webbrowser

import uvicorn

from ..app import create_app
from ..pages import DIST

HOST = "127.0.0.1"


def reserve(sock: socket.socket, preferred: int = 6006) -> int:
    try:
        sock.bind((HOST, preferred))
    except OSError as exc:
        if exc.errno not in (errno.EADDRINUSE, errno.EACCES):
            raise
        # 端口被占用时让系统分配空闲端口。原服务无须关闭。
        sock.bind((HOST, 0))
    return sock.getsockname()[1]


def open_when_ready(server: uvicorn.Server, url: str) -> None:
    for _ in range(100):
        if server.started and not server.should_exit:
            try:
                if webbrowser.open(url, new=2):
                    return
            except (OSError, webbrowser.Error):
                break
            break
        if server.should_exit:
            return
        time.sleep(0.1)
    print(f"请在浏览器打开 {url}", flush=True)


def main() -> None:
    if not (DIST / "student.html").is_file() or not (DIST / "assets").is_dir():
        raise SystemExit("缺少学生页。请在 frontend 目录运行 npm.cmd run build，或使用完整离线包。")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    with socket.socket() as sock:
        port = reserve(sock)
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(),
                host=HOST,
                port=port,
                access_log=False,
                proxy_headers=False,
                server_header=False,
                ws="none",
            )
        )
        url = f"http://{HOST}:{port}/student.html"
        print(f"学生练习    {url}\n教师工作台  http://{HOST}:{port}/teacher.html", flush=True)
        print("保持此窗口打开，结束时按 Ctrl+C。", flush=True)
        threading.Thread(target=open_when_ready, args=(server, url), daemon=True).start()
        server.run(sockets=[sock])


if __name__ == "__main__":
    main()
