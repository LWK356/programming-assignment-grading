"""教师主动确认后使用的硅基流动适配器。只连指定的 HTTPS 主机，不记录密钥和原始消息。"""

import getpass
import http.client
import os
import ssl
import sys
import time
import warnings
from dataclasses import dataclass, field

from . import reply
from .codec import decode
from .engine.spec import dump
from .model import MAX_RESPONSE, ModelError, _ms, _tokens

HOST = "api.siliconflow.cn"
PATH = "/v1/chat/completions"
MODEL = "Qwen/Qwen3-8B"


def read_key():
    key = os.environ.pop("SILICONFLOW_API_KEY", "").strip()
    if not key:
        if not sys.stdin.isatty():
            raise ValueError("请在本机终端运行，密钥仅允许隐藏输入。")
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            try:
                key = getpass.getpass("粘贴硅基流动 API Key（不显示字符），按回车 > ").strip()
            except (EOFError, getpass.GetPassWarning):
                raise ValueError("终端不支持隐藏输入，请在本机命令提示符中运行。") from None
    return key


def check_key(key):
    if (
        not 8 <= len(key) <= 1024
        or not key.isascii()
        or any(not 33 <= ord(c) <= 126 or c in "\"'<>" for c in key)
    ):
        raise ValueError("请只粘贴密钥本身，不要附加 Bearer、引号、空格或网址。")


def http_error(status):
    hints = {
        400: "核对模型 ID、参数和输入长度。",
        401: "密钥未通过认证，请核对是否过期或粘贴错误。",
        402: "核对账户余额和可用额度。",
        403: "请在平台核对账户权限、可用额度和模型访问条件。",
        404: "核对模型是否仍可用及接口路径。",
        429: "达到平台限流条件，稍后再试，避免连续点击。",
        503: "模型服务繁忙，稍后再试。",
        504: "上游响应超时，请先核对用量。",
    }
    return ModelError(f"硅基流动 HTTP {status}。" + hints.get(status, "请核对平台服务状态与用量。"))


def schema_instruction(schema):
    fields = schema["properties"]
    note = ""
    if "args_json" in fields:
        note = (
            "choices 只选题面明确要求的可选工具，每项只有 tool 和 quote。"
            "manual 与 args_json 都是字符串数组，最多 8 项。以上三项没有内容时返回 []。"
        )
    elif "code" in fields:
        note = "code 是完整函数的 Python 源码字符串，用 JSON 转义换行。只改必要的行。"
    return (
        "\n仅输出一个 JSON 对象，字段及类型必须符合以下 JSON Schema。"
        "不要输出 Schema 本身，不使用 Markdown。" + note + "\n" + dump(schema)
    )


@dataclass(frozen=True)
class SiliconFlow:
    key: str = field(repr=False)
    timeout: int = 120
    request_limit: int = 20
    provider = "cloud"
    name = MODEL

    def __post_init__(self):
        check_key(self.key)
        if not 1 <= self.timeout <= 300 or not 1 <= self.request_limit <= 200:
            raise ValueError("超时允许 1 到 300 秒，每次启动的推理上限允许 1 到 200 次。")

    def status(self):
        # 读状态不出网，不把“提供了密钥”当作一次推理成功。
        return {"ok": False, "name": self.name, "why": "云端已配置，实际结果以教师发起的请求为准。"}

    def _request(self, payload):
        conn = None
        try:
            conn = http.client.HTTPSConnection(
                HOST, timeout=self.timeout, context=ssl.create_default_context()
            )
            conn.request(
                "POST",
                PATH,
                dump(payload).encode("utf-8"),
                {
                    "Content-Type": "application/json",
                    "Authorization": "Bearer " + self.key,
                },
            )
            res = conn.getresponse()
            if res.status != 200:
                raise http_error(res.status)
            raw = res.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise ModelError("硅基流动响应过大。")
            data = decode(raw)
            if not isinstance(data, dict):
                raise ModelError("硅基流动响应不是 JSON 对象。")
            return data
        except ssl.SSLError as exc:
            raise ModelError("HTTPS 证书或 TLS 连接异常，请检查电脑时间、系统证书和网络。") from exc
        except TimeoutError as exc:
            raise ModelError("硅基流动超时，先查用量再重试。") from exc
        except (OSError, http.client.HTTPException) as exc:
            raise ModelError(
                "连接硅基流动失败，请检查 DNS 和到 api.siliconflow.cn 的 HTTPS 直连。"
            ) from exc
        except (ValueError, RecursionError) as exc:
            raise ModelError("平台响应不是有效的 JSON，请稍后重试。") from exc
        finally:
            if conn is not None:
                conn.close()

    def ask(self, messages, schema, *, temp=0, max_tokens=1100, seed=None):
        # 与 SGLang 共用上层接口，云端只发平台支持的字段。
        first = dict(messages[0])
        first["content"] += schema_instruction(schema)
        payload = {
            "model": self.name,
            "messages": [first, *messages[1:]],
            "stream": False,
            "temperature": temp,
            "max_tokens": max_tokens,
            "enable_thinking": False,
            "response_format": {"type": "json_object"},
        }
        start = time.monotonic()
        result = self._request(payload)
        try:
            item = result["choices"][0]
            if item.get("finish_reason") == "length":
                raise ModelError("模型输出被截断，请精简题面或调整输出长度。")
            raw = item["message"]["content"]
            if not isinstance(raw, str) or self.key in raw:
                raise ValueError
            doc, note = reply.read(raw, schema)
            if self.key in dump(doc):
                raise ValueError
        except (KeyError, TypeError, AttributeError, ValueError, IndexError, RecursionError) as exc:
            raise ModelError("云端返回的 JSON 字段不符合约定，请核对提示词或改用规则。") from exc
        usage = result.get("usage")
        return doc, {
            "note": note,
            "ms": _ms(start),
            "prompt": _tokens(usage, "prompt_tokens"),
            "tokens": _tokens(usage, "completion_tokens"),
            "cached": _tokens(usage.get("prompt_tokens_details"), "cached_tokens")
            if isinstance(usage, dict)
            else None,
        }


def probe(model):
    """一次真实的小请求。独立进程，不读取数据库，不影响正式服务计数。"""
    from .planning import S, obj

    print("只会把一道固定算术题发往硅基流动，共 1 次请求，可能计费。")
    if input("输入 YES 并回车发送，其他输入取消 > ").strip() != "YES":
        print("已取消，未发送请求。")
        return
    result, metric = model.ask(
        [
            {"role": "system", "content": "请计算题目的结果。answer 的值用阿拉伯数字字符串表示。"},
            {"role": "user", "content": "计算 17 + 25。"},
        ],
        obj(answer=S),
        max_tokens=80,
    )
    if result["answer"] != "42":
        raise ModelError("收到响应，但内容未通过校验。预期 answer 为字符串 42。")
    print(f"PASS  {model.name}  answer=42  {metric['ms']} ms")
    print(
        "输入 token",
        metric["prompt"],
        "输出 token",
        metric["tokens"],
        "。下一步运行 Start-Qwen.cmd。",
    )
