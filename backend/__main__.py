"""默认进入校内统一登录版。旧版独立练习必须显式指定 teacher。"""

import argparse
import getpass
import logging
import re
import sys
import warnings
from pathlib import Path

import uvicorn

from .app import create_app
from .cloud import CloudModel
from .model import LocalModel
from .pages import DIST


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="EduGrade 本机教师复查和学生练习")
    parser.add_argument("--port", type=int, default=6006, help="业务服务端口，默认 6006")
    parser.add_argument("--data-dir", type=Path, help="成绩册目录，默认 backend/private")
    parser.add_argument(
        "--provider", choices=["cpu", "sglang", "cloud"], help="默认 CPU，--model 可启用本机 SGLang"
    )
    parser.add_argument("--limit", type=int, default=20, help="每次启动的云端请求次数上限")
    parser.add_argument(
        "--format", choices=["json", "prompt"], default="json", help="云端 JSON 格式"
    )
    parser.add_argument("--model", default="", help="本机 SGLang 模型别名，留空时只使用 CPU 规则")
    parser.add_argument("--timeout", type=int, default=120, help="模型请求超时秒数")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--model-port", type=int, default=30000, help="SGLang 本机端口")
    group.add_argument("--model-url", help="兼容 v8.2 的本机 /v1/chat/completions 地址")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("业务端口需为 1 到 65535")
    if args.provider in ("cpu", "cloud") and (
        args.model or args.model_url or args.model_port != 30000
    ):
        parser.error("请勿混用 CPU 或云端模式与本机模型参数")
    if args.limit < 1 or not 1 <= args.timeout <= 300:
        parser.error("次数上限需为正整数，超时为 1 至 300 秒")
    if args.provider == "sglang" and not args.model:
        args.model = "edugrade-base"
    if args.provider == "cloud":
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                secret = getpass.getpass(
                    "仅开发联调，调用可能计费。输入 SiliconFlow 密钥（隐藏）: "
                ).strip()
            return (
                args.port,
                CloudModel(secret, args.limit, args.timeout, args.format),
                args.data_dir,
            )
        except (EOFError, getpass.GetPassWarning, ValueError):
            parser.error("云端密钥无效或无法隐藏输入，未启用模型")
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
    return args.port, model, args.data_dir


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    mode = args[0].lower() if args else ""
    if mode != "teacher":
        from .campus.__main__ import main as campus_main

        return campus_main(args[1:] if mode == "campus" else args)
    port, model, data_dir = parse_args(args[1:])
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    logging.getLogger("edugrade").info("127.0.0.1:%d mode=%s", port, model.provider)
    if (DIST / "student.html").is_file():
        logging.getLogger("edugrade").info("Student: http://127.0.0.1:%d/student.html", port)
    uvicorn.run(
        create_app(model, data_dir=data_dir),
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
