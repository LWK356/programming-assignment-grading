"""可选的离线页面。仅开放构建出的网页和资源目录，源码、数据库、配置文件都不在站点内。"""

from pathlib import Path

from fastapi import FastAPI
from starlette.responses import FileResponse, RedirectResponse
from starlette.staticfiles import StaticFiles

DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"
PAGES = ("/student.html", "/teacher.html", "/index.html")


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
