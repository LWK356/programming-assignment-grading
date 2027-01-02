"""双击体验入口。只在本次服务已经监听时打开网页，绝不接管已有端口。"""

import errno
import socket
import time
import webbrowser

import uvicorn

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
