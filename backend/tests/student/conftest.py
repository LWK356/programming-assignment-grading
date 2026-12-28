"""在临时数据库和随机回环端口上验收学生页，绝不碰本机体验数据。"""

import sqlite3
from contextlib import closing, contextmanager
from uuid import uuid4

import httpx
import pytest
from backend.app import create_app
from backend.classroom.access import Classroom
from backend.student.catalog import ITEMS

API = "/api/v1"


class StudentClient:
    def __init__(self, client, path):
        self.http = client
        self.path = path
        self.profile = self.post("/practice/session", {}, expect=200)
        client.headers.update({"X-CSRF-Token": self.profile["csrf_token"]})

    @staticmethod
    def check(result, expect):
        assert result.status_code == expect, result.text[:180]
        assert result.headers["cache-control"] == "no-store"
        assert result.headers["x-request-id"]
        data = result.json()
        if expect >= 400:
            assert set(data) <= {"code", "message", "retryable", "request_id", "field"}
            assert data["request_id"] and data["message"]
            assert result.headers["x-request-id"] == data["request_id"]
            assert data["retryable"] is (expect in (429, 500, 503))
        return data

    def get(self, path, expect=200):
        return self.check(self.http.get(API + path), expect)

    def post(self, path, body, expect=201, key=None):
        headers = {"Idempotency-Key": key or uuid4().hex}
        return self.check(self.http.post(API + path, json=body, headers=headers), expect)

    def submit(self, source=None, item="I1", expect=201, key=None, **fields):
        return self.post(
            f"/items/{item}/submissions",
            {
                "source": ITEMS[item].starter if source is None else source,
                "expected_suite_id": "T1",
                "expected_policy_rev": 1,
                **fields,
            },
            expect,
            key,
        )

    @contextmanager
    def database(self):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            yield conn


@pytest.fixture
def app_db(tmp_path):
    return tmp_path / "test-student.sqlite3"


@pytest.fixture
def student(open_client, app_db):
    with open_client(create_app(student_db=app_db)) as client:
        yield StudentClient(client, app_db)


@pytest.fixture
def correct():
    return ITEMS["I1"].starter.replace("> 60", ">= 60")


@pytest.fixture
def room_clients(tmp_path, open_client):
    @contextmanager
    def start(*, token=None):
        room = Classroom()
        app = create_app(classroom=room, data_dir=tmp_path)
        with (
            open_client(app) as http,
            httpx.Client(base_url=http.base_url, timeout=30, trust_env=False) as other,
            httpx.Client(
                base_url=f"http://localhost:{http.base_url.port}", timeout=30, trust_env=False
            ) as teacher,
        ):
            if token:
                http.cookies.set("edu_room_session", token)
            assert teacher.post("/api/teacher/login", json={"code": room.code}).status_code == 200
            yield (
                StudentClient(http, app.state.student.path),
                StudentClient(other, app.state.student.path),
                teacher,
            )

    return start
