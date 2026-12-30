"""本机单进程、每个操作一条短连接。写事务把次数、提交、学习轮次和回执放在一起。"""

import hashlib
import json
import os
import secrets
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock

from .catalog import ASSIGNMENTS, DEFAULT, ITEMS, Library
from .errors import Fault

ZONE = timezone(timedelta(hours=8))
DB = Path(__file__).resolve().parents[1] / "local" / "student.sqlite3"
SCHEMA = Path(__file__).with_name("schema.sql")
SESSION_SECONDS = 30 * 24 * 3600


def now_local() -> datetime:
    return datetime.now(ZONE)


def identifier(prefix: str) -> str:
    return prefix + secrets.token_hex(12)


def encode(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def csrf(cookie: str) -> str:
    return digest("edugrade/student/v1/" + cookie)


def login_required() -> Fault:
    return Fault(401, "UNAUTHENTICATED", "登录已过期，请重新登录。")


@dataclass(frozen=True)
class Session:
    cookie: str = ""
    csrf_token: str = ""


@dataclass(frozen=True)
class Work:
    db: sqlite3.Connection
    owner: str
    now: str
    classroom: bool = False
    library: Library = DEFAULT

    def once(self, key: str, action: str, fields: dict, operation: Callable[[], dict]) -> dict:
        """同一次按钮动作即使网络断开也只写一次。先查回执再看时限或版本。"""
        fingerprint = digest(encode([action, fields]))
        saved = self.db.execute(
            "SELECT fingerprint, response FROM receipts WHERE owner=? AND action_key=?",
            (self.owner, key),
        ).fetchone()
        if saved:
            if saved["fingerprint"] != fingerprint:
                raise Fault(409, "IDEMPOTENCY_CONFLICT", "同一请求编号不能用于不同的操作。")
            return json.loads(saved["response"])
        response = operation()
        self.db.execute(
            "INSERT INTO receipts(owner,action_key,fingerprint,response,created_at) VALUES(?,?,?,?,?)",
            (self.owner, key, fingerprint, encode(response), self.now),
        )
        return response


class Store:
    def __init__(
        self,
        path: Path | None = None,
        clock: Callable[[], datetime] = now_local,
        *,
        classroom: bool = False,
    ):
        self.path = Path(path or os.environ.get("EDUGRADE_STUDENT_DB") or DB)
        self.clock = clock
        self.classroom = classroom
        self.cookie_name = "edu_room_session" if classroom else "edu_session"
        self.room_scope = ""
        self.ready = False
        self._lock = Lock()

    def _initialize(self) -> None:
        with self._lock:
            if self.ready and self.path.is_file():
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
                db.executescript(SCHEMA.read_text(encoding="utf-8"))
                start = self.clock().astimezone(ZONE).replace(microsecond=0)
                due = (start + timedelta(days=30)).replace(hour=22, minute=0, second=0)
                db.executemany(
                    "INSERT OR IGNORE INTO policies VALUES(?,?,?,10,1)",
                    [(a, start.isoformat(), due.isoformat()) for a in ASSIGNMENTS],
                )
                db.executemany(
                    "INSERT OR IGNORE INTO suites VALUES(?,'T1')", [(key,) for key in ITEMS]
                )
            self.ready = True

    @contextmanager
    def connection(self, *, write: bool = False) -> Iterator[tuple[sqlite3.Connection, str]]:
        try:
            self._initialize()
            with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys=ON")
                # 先拿到写锁再读取剩余次数及当前时间，避免两次并发都以为还有名额。
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db, self.clock().astimezone(ZONE).isoformat(timespec="seconds")
        except (sqlite3.OperationalError, OSError) as exc:
            raise Fault(503, "UNAVAILABLE", "服务暂时不可用，请稍后重试。") from exc

    def _profile(self, db: sqlite3.Connection, cookie: str, now: str) -> dict | None:
        if not cookie or len(cookie) > 128:
            return None
        row = db.execute(
            "SELECT owner,expires_at FROM students WHERE cookie_hash=? AND expires_at>?",
            (digest(cookie), now),
        ).fetchone()
        if row:
            return {
                "user_id": row["owner"],
                "classroom": self.classroom,
                "display_name": "练习同学",
                "roles": ["student"],
                "csrf_token": csrf(cookie),
                "expires_at": row["expires_at"],
            }
        return None

    def practice(self, cookie: str) -> tuple[str, dict]:
        """仅供本机虚构身份体验。不能选人、改角色或借此访问他人数据。"""
        with self.connection(write=True) as (db, now):
            profile = self._profile(db, cookie, now)
            if not profile:
                cookie = secrets.token_urlsafe(32)
                expires = datetime.fromisoformat(now) + timedelta(seconds=SESSION_SECONDS)
                db.execute(
                    "INSERT INTO students VALUES(?,?,?)",
                    (identifier("U"), digest(cookie), expires.isoformat()),
                )
                profile = self._profile(db, cookie, now)
                assert profile
            return cookie, profile

    def profile(self, session: Session) -> dict:
        with self.connection() as (db, now):
            profile = self._profile(db, session.cookie, now)
            if not profile:
                raise login_required()
            return profile

    @contextmanager
    def use(
        self, session: Session, *, write: bool = False, check_csrf: bool = False
    ) -> Iterator[Work]:
        with self.connection(write=write) as (db, now):
            profile = self._profile(db, session.cookie, now)
            if not profile:
                raise login_required()
            if (write or check_csrf) and not secrets.compare_digest(
                session.csrf_token.encode(), profile["csrf_token"].encode()
            ):
                raise Fault(403, "CSRF_INVALID", "会话校验失败，请刷新后再操作。")
            yield Work(db, profile["user_id"], now, self.classroom)
