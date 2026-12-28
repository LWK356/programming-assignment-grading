"""只公开打包页面和资源，开发者无需先执行 npm build 也能运行整套后端测试。"""

import socket
from types import SimpleNamespace

from backend.app import create_app
from backend.student import launch


def test_optional_pages_and_allowed_files_only(tmp_path, open_client):
    site = tmp_path / "dist"
    assets = site / "assets"
    assets.mkdir(parents=True)
    (assets / "test.js").write_text("/* local */", encoding="utf8")
    for name in ("student", "teacher", "index"):
        (site / f"{name}.html").write_text(f"<h1>{name}</h1>", encoding="utf8")
    (site / "private.sqlite3").write_bytes(b"private")
    db = tmp_path / "test.sqlite3"
    with open_client(create_app(student_db=db, pages=site)) as c:
        assert (
            c.get("/").headers["location"]
            == c.get("/student").headers["location"]
            == "/student.html"
        )
        for name in ("student", "teacher", "index"):
            page = c.get(f"/{name}.html")
            assert page.status_code == 200 and f"<h1>{name}</h1>" == page.text
            csp = page.headers["content-security-policy"]
            assert "script-src 'self'" in csp and "frame-ancestors 'none'" in csp
        assert c.get("/assets/test.js").status_code == 200
        assert c.get("/student.html", headers={"Origin": "https://host.invalid"}).status_code == 403
        for path in (
            "/private.sqlite3",
            "/backend/app.py",
            "/.env",
            "/src/student/main.tsx",
            "/assets/%2e%2e%2fprivate.sqlite3",
            "/backend/local/student.sqlite3",
        ):
            assert c.get(path).status_code == 404
        assert "script-src" not in c.get("/api/tasks").headers["content-security-policy"]
        assert not db.exists()
    with open_client(create_app(student_db=db, pages=None)) as c:
        assert c.get("/student.html").status_code == 404
        assert c.get("/api/tasks").status_code == 200


def test_launcher_does_not_take_over_an_existing_port(monkeypatch):
    with socket.socket() as original, socket.socket() as extra:
        first = launch.reserve(original, 0)
        original.listen()
        other = launch.reserve(extra, first)
        assert first != other
        assert extra.getsockname()[0] == original.getsockname()[0] == "127.0.0.1"
        with socket.create_connection(("127.0.0.1", first), timeout=2):
            conn, _ = original.accept()
            conn.close()
    opened = []
    monkeypatch.setattr(
        launch.webbrowser, "open", lambda url, new: opened.append((url, new)) or True
    )
    target = f"http://127.0.0.1:{other}/student.html"
    launch.open_when_ready(SimpleNamespace(started=True, should_exit=False), target)
    launch.open_when_ready(SimpleNamespace(started=False, should_exit=True), target)
    assert opened == [(target, 2)]
