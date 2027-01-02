"""无需前端或模型的真实 HTTP 演练。只提交仓库内的合成题，结束后关闭临时服务。"""

import socket
import threading
import time
from contextlib import contextmanager

import uvicorn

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
