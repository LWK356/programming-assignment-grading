"""EduGrade 统一入口，支持 Windows 便携包、Linux 源码、本机模型和显式启用的硅基流动。"""

import argparse
import logging
import os
import socket
import tempfile
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import uvicorn

from ..model import LocalModel, ModelError
from ..pages import campus_page
from ..siliconflow import SiliconFlow, probe, read_key
from ..student.launch import HOST, open_when_ready, reserve
from .app import STATIC, create_app
from .demo import check, seed

HOME = Path(__file__).resolve().parents[2]


@contextmanager
def exclusive(root):
    root.mkdir(parents=True, exist_ok=True)
    with (root / "session.lock").open("a+b") as handle:
        handle.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit(
                "演示库正在使用。请先在原启动窗口按 Ctrl+C 关闭服务，再尝试启动。"
            ) from None
        yield


def prepare(root, reset):
    db = root / "campus.sqlite3"
    marker = root / "edugrade-demo-v1"
    if db.exists() and not marker.is_file():
        raise SystemExit("此目录中有非演示数据库，未修改。请使用空的 --data-dir。")
    if db.exists() and not reset:
        return
    if reset and db.exists():
        print("即将备份本次演示数据，重新生成初始课堂。")
        if input("输入 RESET 后回车确认，其他输入取消 > ").strip() != "RESET":
            raise SystemExit("已取消，当前数据保持原样。")
    print("正在创建虚构课堂，检查学生提交、成绩草稿和发布状态，首次启动请稍候…", flush=True)
    with tempfile.TemporaryDirectory(dir=root, prefix="staging-") as temp:
        seed(Path(temp))
        if db.exists():
            import sqlite3
            from contextlib import closing

            backup = root / "backups" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            backup.mkdir(parents=True)
            with (
                closing(sqlite3.connect(db)) as old,
                closing(sqlite3.connect(backup / db.name)) as bak,
            ):
                old.backup(bak)
            print("已备份到", backup)
        if any((root / (db.name + suffix)).exists() for suffix in ("-wal", "-journal", "-shm")):
            raise SystemExit("检测到活动中的数据库文件，请先正常关闭旧服务。未替换原库。")
        marker.write_text("EduGrade local demo v1", encoding="ascii")
        os.replace(Path(temp) / db.name, db)


def main(argv=None):
    parser = argparse.ArgumentParser(description="EduGrade 本地评委演示版")
    parser.add_argument("--port", type=int, default=6010)
    parser.add_argument("--data-dir", type=Path, default=HOME / "data")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument(
        "--frontend-dist", type=Path, help="改用另一份含 campus.html 和 assets 的前端构建目录"
    )
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--model", default="", help="本机 SGLang 模型服务别名")
    source.add_argument(
        "--cloud", action="store_true", help="启用硅基流动 Qwen3-8B，密钥在终端输入"
    )
    source.add_argument(
        "--lab-cloud", action="store_true", help="仅用合成数据进行三项联调，共至多 5 次"
    )
    source.add_argument("--probe-cloud", action="store_true", help="单次真实云端试题，需显式确认")
    parser.add_argument(
        "--cloud-limit", type=int, default=20, help="本次启动最多发起的云端生成请求"
    )
    parser.add_argument("--model-port", type=int, default=30000)
    parser.add_argument("--timeout", type=int, default=120)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--reset", action="store_true", help="确认后备份再重建演示数据")
    group.add_argument("--check", action="store_true", help="在临时库运行自检")
    args = parser.parse_args(argv)
    if (args.cloud or args.probe_cloud or args.lab_cloud) and (args.check or args.reset):
        parser.error("请将云端联调与本地自检或复位分开运行。")
    if not 0 <= args.port <= 65535 or (args.model and args.port == args.model_port):
        parser.error("请使用有效的业务端口，模型端口不能与业务端口相同。")
    if not (STATIC / "index.html").is_file() or not list((STATIC / "ui").glob("*.js")):
        parser.error("缺少构建文件。请将压缩包完整解压后再运行。")
    try:
        # 在创建课堂和询问密钥之前检查，缺件时不留下半成品。
        page = campus_page(args.frontend_dist)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if page and args.data_dir.resolve().is_relative_to((page.parent / "assets").resolve()):
        parser.error("请将 --data-dir 设在公开的前端资源目录之外。")
    logging.basicConfig(level=logging.WARNING)
    print("EduGrade   /   统一登录     学生 · 教师 · 管理员", flush=True)
    if args.check:
        print("仅在临时数据库运行检查，不连接模型。", flush=True)
        with tempfile.TemporaryDirectory() as temp:
            check(Path(temp))
        return
    try:
        if args.cloud or args.probe_cloud or args.lab_cloud:
            print("硅基流动 · Qwen/Qwen3-8B · 仅供虚构题联调，真实调用可能计费。")
            model = SiliconFlow(
                read_key(),
                args.timeout,
                min(args.cloud_limit, 5) if args.lab_cloud else args.cloud_limit,
            )
            if args.lab_cloud:
                from ..cloud_lab import run_lab

                run_lab(model, HOME)
                return
            if args.probe_cloud:
                probe(model)
                return
        else:
            model = LocalModel(args.model, args.model_port, args.timeout)
    except ModelError as exc:
        raise SystemExit("未通过。" + str(exc)) from None
    except (EOFError, KeyboardInterrupt):
        raise SystemExit("已取消。") from None
    except ValueError as exc:
        parser.error(str(exc))
    with exclusive(args.data_dir):
        prepare(args.data_dir, args.reset)
        app = create_app(args.data_dir, frontend_dist=args.frontend_dist, model=model)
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
            print(
                "模型",
                f"硅基流动 · {model.name}（未验证）· 应用上限 {model.request_limit} 次"
                if args.cloud
                else f"SGLang · {args.model}（待验证）"
                if args.model
                else "未启用，使用本机规则与手动复验",
            )
            print("数据目录", args.data_dir.resolve())
            if page:
                print("网页来自", page.parent.resolve())
            print("请保持窗口打开。停止服务按 Ctrl+C。只使用虚构资料和已核对的练习代码。")
            print("统一登录", url, flush=True)
            if not args.no_browser:
                threading.Thread(target=open_when_ready, args=(server, url), daemon=True).start()
            server.run(sockets=[sock])


if __name__ == "__main__":
    main()
