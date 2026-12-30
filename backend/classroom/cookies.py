"""同一浏览器可先后访问多个临时课堂。不同端口仍会共享 Cookie。"""

import secrets
from collections.abc import Mapping


def cookie_name(
    cookies: Mapping[str, str], base: str, scope: str, issuing: str | None = None
) -> str:
    """沿用首个课堂的名称。别的课堂使用自己库内的后缀，不覆盖已有凭证。"""
    alternate = f"{base}_{scope}"
    if scope and alternate in cookies:
        return alternate
    current = cookies.get(base)
    if (
        scope
        and current
        and issuing is not None
        and not secrets.compare_digest(current.encode(), issuing.encode())
    ):
        return alternate
    return base
