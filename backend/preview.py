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


def classroom_desk(text: str) -> str:
    """只兼容已知 Team83 旧预览，保留用户磁盘原件。空公开证据不能推断全过。"""
    # 整组标记必须各自只出现一次。已修订、压缩或不同版本的前端不做部分替换。
    fixes = (
        (
            "const status=id=>",
            """const originalFailed=id=>auto(id)?.score!=null&&auto(id).passed<auto(id).total;
function matchesFilter(id){
 if(!filter)return true;
 if(filter==="todo")return !mark(id);
 if(filter==="pub")return !!pub(id);
 if(filter==="old")return originalFailed(id);
 if(filter==="skip")return row(id)?.status==="skip"||(auto(id)&&auto(id).score==null);
 return row(id)?.status===filter
}
const status=id=>""",
        ),
        ("!auto(id)?'未评分':(states", "!auto(id)?'未评分':originalFailed(id)?'原测失败':(states"),
        (
            '&&(!filter||(filter==="todo"?!mark(i):filter==="pub"?pub(i):row(i)?.status===filter))',
            "&&matchesFilter(i)",
        ),
        (" if(a.note)return", " if(a.note&&a.score==null)return"),
        (
            " const hits=r?.hits||a.hits;",
            """ const message=a.note?'<div class="proof">待复核 · '+E(a.note)+'</div>':'';
 const hits=r?.hits?.length?r.hits:a.hits;
 const fallback=r?.status==="skip"?"复核未完成，请人工核阅。":
  originalFailed(id)?"原测未全部通过。当前没有可展示的失败样例，请结合试算结果人工复核。":
  r?"本次可见检查未见差异。":"原测全部通过，建议继续检查边界输入。";""",
        ),
        (
            """+(cards||`<div class="tip">${r?'本次检查未见差异。':'原测全部通过，建议继续检查边界输入。'}</div>`)""",
            """+message+(cards||(!message?`<div class="${originalFailed(id)||r?.status==="skip"?"proof":"tip"}">${E(fallback)}</div>`:''))""",
        ),
        (
            "badge('尚未运行补测','dim')",
            "badge(book.practice?'尚未进行教师质检':'尚未运行补测','dim')",
        ),
    )
    if not all(text.count(before) == 1 for before, _ in fixes):
        return text
    for before, after in fixes:
        text = text.replace(before, after, 1)
    return text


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
        if classroom and filename == "desk.js":
            text = classroom_desk(text)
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
