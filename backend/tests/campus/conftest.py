import secrets
from contextlib import ExitStack
from datetime import datetime
from uuid import uuid4

import httpx
import pytest
from backend.campus.app import create_app
from backend.selfcheck import temporary_server
from backend.student.store import ZONE


class Portal:
    def __init__(self, client):
        self.http = client
        self.me = None

    def call(self, method, path, body=None, expected=200, **kwargs):
        resp = self.http.request(method, "/api/" + path, json=body, **kwargs)
        assert resp.status_code == expected, (
            method,
            path,
            resp.status_code,
            resp.json().get("message"),
        )
        assert resp.headers["cache-control"] == "no-store"
        obj = resp.json()
        if expected >= 400:
            assert set(obj) <= {"code", "message", "field", "request_id", "retryable"}
            assert obj["request_id"] == resp.headers["X-Request-ID"]
        return obj

    def get(self, path, expected=200, **kwargs):
        return self.call("GET", path, None, expected, **kwargs)

    def post(self, path, body=None, expected=200, **kwargs):
        return self.call("POST", path, body or {}, expected, **kwargs)

    def patch(self, path, body, expected=200):
        return self.call("PATCH", path, body, expected)

    def login(self, account, password, expected=200):
        data = self.post("auth/login", {"account": account, "password": password}, expected)
        if expected == 200:
            self.me = data
            self.http.headers["X-CSRF-Token"] = data["csrf_token"]
        return self

    def item(self, kid="K1", idx=0):
        cards = self.get("v1/courses/C1/assignments?class_id=" + kid)["items"]
        return self.get("v1/assignments/" + cards[0]["assignment_id"])["items"][idx]

    def put(self, item, source=None, expected=201, key=None, **args):
        return self.post(
            "v1/items/" + item["item_id"] + "/submissions",
            {
                "source": source or item["starter_code"],
                "expected_policy_rev": item["policy_rev"],
                "expected_suite_id": item["suite_id"],
                **args,
            },
            expected,
            headers={"Idempotency-Key": key or uuid4().hex},
        )


class School:
    def __init__(self, root, stack, *, model=None):
        self.now = datetime(2026, 12, 30, 11, 0, tzinfo=ZONE)
        self.password = secrets.token_urlsafe(18)
        self.stack = stack
        self.root = root
        self.app = create_app(
            root, initial_password=self.password, clock=lambda: self.now, model=model
        )
        port = stack.enter_context(temporary_server(self.app))
        self.base = f"http://127.0.0.1:{port}"
        self.admin = self.new().login("admin01", self.password)
        self.users = {p["account"]: p for p in self.admin.get("admin/users")["items"]}
        self.credentials = {}

    def new(self):
        return Portal(
            self.stack.enter_context(httpx.Client(base_url=self.base, trust_env=False, timeout=20))
        )

    def user(self, account):
        if account not in self.credentials:
            p = self.users[account]
            password = secrets.token_urlsafe(18)
            self.users[account] = self.admin.post(
                "admin/users/" + p["user_id"] + "/reset-password",
                {"rev": p["rev"], "new_password": password},
            )
            self.credentials[account] = password
        return self.new().login(account, self.credentials[account])

    def members(self, kid="K1"):
        return self.admin.get("admin/classes/" + kid + "/members")["items"]

    def mid(self, account, kid="K1"):
        return next(x["membership_id"] for x in self.members(kid) if x["account"] == account)


@pytest.fixture
def school(tmp_path):
    with ExitStack() as stack:
        yield School(tmp_path, stack)
