"""可选挂载队长交付的教师演示页面。只服务八个固定资源和三个合成题，不开放本机目录。"""

from pathlib import Path

from fastapi import FastAPI, HTTPException
from starlette.responses import RedirectResponse, Response

from .books.store import ROOT, sample

UI = ROOT / "local" / "teacher"
PAGES = {"/teacher": "desk.html", "/teacher/new": "new.html", "/result": "result.html"}
PAGES.update(
    {"/teacher/" + p: p for p in ("desk.css", "new.css", "desk.js", "new.js", "result.js")}
)
TYPES = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}


def placeholders(model):
    label = {"cpu": "未接模型", "sglang": "本机 SGLang", "cloud": "云端 Qwen3-8B"}[model.kind]
    limit = f"模型最多 3 轮，每轮 {model.width} 个候选。" if model.name else "仅支持教师手动试改。"
    note = {
        "cpu": "仅本机规则和手动试改，未启用模型。",
        "sglang": "仅使用本机 SGLang，模型输出由教师核对。",
        "cloud": "会向硅基流动发送题面、部分原测，试改还将发送所选代码和可见证据。可能计费，仅限允许外发的脱敏材料。",
    }[model.kind]
    return {
        "__LABEL__": label,
        "__LIMIT__": limit,
        "__NOTICE__": note,
        "__TAG__": label + " · 教师联调",
        "__CLOUD__": "true" if model.kind == "cloud" else "false",
        "__OFF__": "" if model.name else "disabled",
    }


def mount_preview(app: FastAPI, model, folder: Path, *, classroom: bool = False):
    """未配套页面时，保持纯 API 部署，React 可以继续使用原同源代理。"""
    if not folder.is_dir():
        return

    def resource(filename):
        path = folder / filename
        if not path.is_file() or path.is_symlink() or path.resolve().parent != folder.resolve():
            raise RuntimeError("教师演示页面不完整，请核对本机目录")
        text = path.read_text("utf-8")
        if classroom and filename == "desk.html":
            # 仅为配套 Team83 本机预览加入口，不改团队原页面文件。
            text = text.replace(
                '<div class="end">',
                '<div class="end"><a href="/teacher/follow-up" target="_blank" rel="noopener">学生求助与自述</a>',
                1,
            )
        for source, value in placeholders(model).items():
            text = text.replace(source, value)

        def serve():
            return Response(text, media_type=TYPES[path.suffix])

        return serve

    @app.get("/", include_in_schema=False)
    def home():
        return RedirectResponse("/teacher")

    for path, filename in PAGES.items():
        app.add_api_route(path, resource(filename), methods=["GET"], include_in_schema=False)

    @app.get("/teacher/samples/{key}.json", include_in_schema=False)
    def example(key: str):
        if key not in ("demo", "pairs", "peak"):
            raise HTTPException(404)
        return sample(key)
