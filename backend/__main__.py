"""在仓库根目录运行 python -m backend。仅供本机教师复查和学生练习。"""

import argparse
import logging
import re

import uvicorn

from .app import create_app
from .model import LocalModel
from .pages import DIST


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="EduGrade 本机教师复查和学生练习")
    parser.add_argument("--port", type=int, default=6006, help="业务服务端口，默认 6006")
    parser.add_argument("--model", default="", help="本机 SGLang 模型别名，留空时只使用 CPU 规则")
    parser.add_argument("--timeout", type=int, default=120, help="模型请求超时秒数")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--model-port", type=int, default=30000, help="SGLang 本机端口")
    group.add_argument("--model-url", help="兼容 v8.2 的本机 /v1/chat/completions 地址")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("业务端口需为 1 到 65535")
    if args.model_url is not None:
        match = re.fullmatch(
            r"http://(?:127\.0\.0\.1|localhost):([0-9]{1,5})/v1/chat/completions", args.model_url
        )
        if not match:
            parser.error("只接受本机 http://127.0.0.1:端口/v1/chat/completions 地址")
        args.model_port = int(match[1])
    if args.model and args.port == args.model_port:
        parser.error("SGLang 和业务服务要使用不同端口")
    try:
        model = LocalModel(args.model, args.model_port, args.timeout)
    except ValueError as exc:
        parser.error(str(exc))
    return args.port, model


def main():
    port, model = parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    logging.getLogger("edugrade").info(
        "127.0.0.1:%d mode=%s", port, "local-model-enabled" if model.name else "cpu-only"
    )
    if (DIST / "student.html").is_file():
        logging.getLogger("edugrade").info("Student: http://127.0.0.1:%d/student.html", port)
    uvicorn.run(
        create_app(model),
        host="127.0.0.1",
        port=port,
        workers=1,
        access_log=False,
        proxy_headers=False,
        server_header=False,
        ws="none",
    )


if __name__ == "__main__":
    main()
