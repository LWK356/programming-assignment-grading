"""Run the reviewed v1 simulator or its checker without copying the package into Git."""
import argparse
import hashlib
from io import BytesIO
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

DIGEST = "3053b5edf0b9ba36fb427cd753b40d09fd98e1420ea9b8e830aa5796358a82ed"

parser = argparse.ArgumentParser()
parser.add_argument("archive", type=Path, help="接口包.zip")
parser.add_argument("--check", action="store_true")
parser.add_argument("--port", type=int, default=6006)
args = parser.parse_args()
blob = args.archive.read_bytes()
if hashlib.sha256(blob).hexdigest() != DIGEST:
    raise SystemExit("接口包版本变化，请重新核对模拟服务和检查脚本。")

script = "check_api.py" if args.check else "mock_server.py"
with TemporaryDirectory(prefix="edugrade-v1-") as temp, ZipFile(BytesIO(blob)) as archive:
    folder = Path(temp)
    for item in archive.infolist():
        name = item.filename
        if not item.flag_bits & 0x800:
            name = name.encode("cp437").decode("gbk")
        if name == "接口包/" + script:
            dest = folder / script
        elif name.startswith("接口包/样例/") and name.endswith(".json"):
            dest = folder / "样例" / Path(name).name
        else:
            continue
        dest.parent.mkdir(exist_ok=True)
        dest.write_bytes(archive.read(item))
    flags = (["--base", f"http://127.0.0.1:{args.port}"] if args.check
             else ["--port", str(args.port)])
    try:
        sys.argv = [str(folder / script), *flags]
        runpy.run_path(sys.argv[0], run_name="__main__")
    except KeyboardInterrupt:
        pass
