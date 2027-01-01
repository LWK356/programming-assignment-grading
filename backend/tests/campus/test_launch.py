"""新库、重启、普通账号与校园构建目录均在临时目录验证。"""

import secrets

import pytest
from backend import pages
from backend.campus import __main__ as launch
from backend.campus.app import create_app
from backend.campus.store import DEMO_FILE

from .conftest import Portal
from .test_flow import CHEN, WANG, open_book


def test_demo_cli_skips_prompt_and_never_prints_passwords(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(launch, "getpass", lambda _: pytest.fail("演示启动不应等待键盘输入"))
    monkeypatch.setattr(launch.uvicorn.Server, "run", lambda self, sockets: None)
    launch.main(["--demo", "--data-dir", str(tmp_path), "--no-browser", "--port", "0"])
    console = capsys.readouterr().out
    assert DEMO_FILE in console and "http://127.0.0.1:" in console
    for line in (tmp_path / "demo" / DEMO_FILE).read_text(encoding="utf-8").splitlines():
        assert line.split("\t")[1] not in console


def test_demo_login_isolated_and_repeatable(tmp_path, open_client):
    normal_pw = secrets.token_urlsafe(18)
    create_app(tmp_path, initial_password=normal_pw)
    normal = tmp_path / "campus.sqlite3"
    before = normal.read_bytes()
    demo = create_app(tmp_path, demo_logins=True)
    file = tmp_path / "demo" / DEMO_FILE
    initial = file.read_text(encoding="utf-8")
    accounts = dict(line.split("\t") for line in initial.splitlines())
    assert len(set(accounts.values())) == len(accounts) == 6
    with open_client(demo) as client:
        portal = Portal(client)
        portal.login("admin01", accounts["admin01"])
        assert len(portal.get("admin/users")["items"]) == 6
        portal.login(WANG, accounts[WANG])
        sub = portal.put(portal.item())
        new = secrets.token_urlsafe(18)
        portal.post("auth/change-password", {"old_password": accounts[WANG], "new_password": new})
        for url in ("/demo-accounts.txt", "/demo/campus.sqlite3", "/ui/" + DEMO_FILE):
            assert client.get(url).status_code == 404

    with open_client(create_app(tmp_path, demo_logins=True)) as client:
        portal = Portal(client)
        portal.login(WANG, accounts[WANG], 401)
        portal.login(WANG, new)
        assert portal.get("v1/submissions/" + sub["submission_id"])["source"] == sub["source"]
        portal.login(CHEN, accounts[CHEN])
        assert len(open_book(portal)["reviews"]) == 1
    assert file.read_text(encoding="utf-8") == initial
    assert normal.read_bytes() == before
    with open_client(create_app(tmp_path)) as client:
        Portal(client).login("admin01", normal_pw)
        Portal(client).login(CHEN, accounts[CHEN], 401)


def test_demo_never_replaces_existing_credentials(tmp_path):
    path = tmp_path / "demo" / DEMO_FILE
    path.parent.mkdir()
    path.write_text("preserve", encoding="utf-8")
    with pytest.raises(ValueError, match="拒绝覆盖"):
        create_app(tmp_path, demo_logins=True)
    assert path.read_text(encoding="utf-8") == "preserve"


def test_campus_dist_or_builtin(tmp_path, monkeypatch, open_client):
    folder = tmp_path / "dist"
    monkeypatch.setattr(pages, "DIST", folder)
    with open_client(create_app(tmp_path, initial_password=secrets.token_urlsafe(18))) as client:
        assert "/ui/campus.js" in client.get("/").text
        assert client.get("/campus.html").content == client.get("/").content

    with pytest.raises(ValueError, match="campus.html"):
        create_app(tmp_path, frontend_dist=folder)
    assets = folder / "assets"
    assets.mkdir(parents=True)
    html = '<script type="module" src="/assets/campus-a.js"></script>'
    (folder / "campus.html").write_text(html, encoding="utf-8")
    (folder / "teacher.html").write_text("legacy", encoding="utf-8")
    with pytest.raises(ValueError, match="资源不完整"):
        create_app(tmp_path)
    (assets / "campus-a.js").write_text("export {}", encoding="utf-8")
    with pytest.raises(ValueError, match="data-dir"):
        create_app(assets / "private", demo_logins=True)
    assert not (assets / "private").exists()
    with open_client(create_app(tmp_path)) as client:
        assert client.get("/").text == client.get("/campus.html").text == html
        assert client.get("/assets/campus-a.js").text == "export {}"
        assert client.get("/teacher.html").status_code == 404
        assert client.get("/api/auth/me").status_code == 401
        assert client.get("/healthz").json()["ok"]
