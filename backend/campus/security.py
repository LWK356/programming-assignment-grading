"""同站账号凭证。本地演示使用短期服务端会话；凭据不进入业务响应和审计。"""

import hashlib
import secrets
import threading
from collections import defaultdict, deque
from time import monotonic

from ..student.errors import Fault
from ..student.store import csrf, digest, login_required
from .directory import active, forbidden, person

_HASH_LIMIT = threading.Semaphore(2)


def derive(password, salt):
    with _HASH_LIMIT:
        return hashlib.scrypt(
            password.encode(),
            salt=bytes.fromhex(salt),
            n=2**15,
            r=8,
            p=3,
            maxmem=64 * 1024**2,
            dklen=32,
        ).hex()


def password_hash(password, account):
    if (
        not 10 <= len(password) <= 128
        or password.strip().casefold() == account.casefold()
        or not password.strip()
    ):
        raise Fault(422, "PASSWORD_INVALID", "请设置 10 至 128 个字符且不同于账号的密码。")
    salt = secrets.token_hex(16)
    return "scrypt1$" + salt + "$" + derive(password, salt)


def verify(password, stored):
    _, salt, value = (stored or ("scrypt1$" + "0" * 32 + "$" + "0" * 64)).split("$")
    return secrets.compare_digest(value, derive(password, salt)) and bool(stored)


def current(db, token, now, role=None):
    if not token or not token.isascii() or len(token) > 128:
        raise login_required()
    sess = db.execute(
        "SELECT user_id,expires_at FROM sessions WHERE digest=? AND expires_at>?",
        (digest(token), now),
    ).fetchone()
    if not sess:
        raise login_required()
    row = person(db, sess["user_id"])
    if not active(row):
        raise login_required()
    if role and row["role"] != role:
        raise forbidden()
    return row, sess["expires_at"]


def check_token(cookie, token):
    if not token or not secrets.compare_digest(csrf(cookie).encode(), token.encode()):
        raise Fault(403, "CSRF_INVALID", "页面身份已变化，请重新进入。")


class Attempts:
    """仅本机单进程。按账号与站点总量限制短时间登录请求，不永久锁定人员。"""

    def __init__(self):
        self.lock = threading.Lock()
        self.attempts = defaultdict(deque)

    def check(self, account):
        with self.lock:
            now = monotonic()
            for key in list(self.attempts):
                queue = self.attempts[key]
                while queue and queue[0] < now - 60:
                    queue.popleft()
                if not queue:
                    del self.attempts[key]
            if len(self.attempts["*"]) >= 80 or len(self.attempts[account.casefold()]) >= 10:
                raise Fault(429, "TOO_MANY_REQUESTS", "登录操作频繁，请稍后再试。")
            self.attempts["*"].append(now)
            self.attempts[account.casefold()].append(now)
