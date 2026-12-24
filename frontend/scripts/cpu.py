"""Launch the reviewed 8.2 reference backend in a disposable local directory."""
import argparse
import hashlib
from io import BytesIO
import os
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

parser = argparse.ArgumentParser()
parser.add_argument("archive", type=Path, help="EduGrade.zip (v8.2)")
parser.add_argument("--isolated", action="store_true", help="使用独立测试端口 6016")
args = parser.parse_args()
blob = args.archive.read_bytes()
if hashlib.sha256(blob).hexdigest() != "2e7386b81b0a55ca6957d86e2165af3c3c726bb7baa86671bce540eb45faf2ce":
    raise SystemExit("参考包版本不同，请先复核启动方式和合成示例。")

os.environ["NO_PROXY"] = "127.0.0.1,localhost"
with TemporaryDirectory(prefix="edugrade-cpu-") as temp, ZipFile(BytesIO(blob)) as archive:
    root = Path(temp)
    for item in archive.infolist():
        name = item.filename
        if not item.flag_bits & 0x800:
            name = name.encode("cp437").decode("gbk")
        path = name.removeprefix("EduGrade/")
        if not (path in ("start.py", "data/prime.json") or
                (path.startswith("backend/") and path.endswith(".py"))):
            continue
        dest = (root / path).resolve()
        if not dest.is_relative_to(root.resolve()):
            raise SystemExit("无效路径")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(archive.read(item))
    sys.argv = [str(root / "start.py"), "--port", "6016" if args.isolated else "6006", "--model", "edugrade-base",
                "--model-url", "http://127.0.0.1:30000/v1/chat/completions",
                "--data-dir", str(root / "private")]
    runpy.run_path(sys.argv[0], run_name="__main__")
