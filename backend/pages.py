"""可选的离线页面。仅开放构建出的网页和资源目录，源码、数据库、配置文件都不在站点内。"""

import re
from pathlib import Path

from fastapi import FastAPI
from starlette.responses import FileResponse, RedirectResponse
from starlette.staticfiles import StaticFiles

DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
PAGES = ("/student.html", "/teacher.html", "/index.html")


def campus_page(folder: Path | None) -> Path | None:
    """只接入校园版构建产物。指定目录或已有校园入口时，缺件要在启动前报错。"""
    page = (folder if folder is not None else DIST) / "campus.html"
    if folder is None and not page.exists():
        return None
    assets = page.parent / "assets"
    if not page.is_file() or not assets.is_dir() or page.is_symlink() or assets.is_symlink():
        raise ValueError("请提供同一次构建的 campus.html 与 assets/，或检查 --frontend-dist。")
    refs = re.findall(r"""(?:src|href)=["']/assets/([^"'?#]+)""", page.read_text(encoding="utf-8"))
    if not refs or any(
        not (assets / ref).resolve().is_relative_to(assets.resolve())
        or not (assets / ref).is_file()
        for ref in refs
    ):
        raise ValueError("campus.html 引用的前端资源不完整，请重新复制整个构建目录。")
    return page


def install_pages(app: FastAPI, folder: Path) -> None:
    if not (folder / "assets").is_dir():
        return

    def page(source: Path):
        def serve():
            return FileResponse(source, media_type="text/html")

        return serve

    for route in PAGES:
        file = folder / route[1:]
        if file.is_file():
            app.add_api_route(route, page(file), methods=["GET", "HEAD"], include_in_schema=False)
    if (folder / "student.html").is_file():

        @app.get("/", include_in_schema=False)
        @app.get("/student", include_in_schema=False)
        def start():
            return RedirectResponse("/student.html")

    app.mount("/assets", StaticFiles(directory=folder / "assets"), name="assets")
