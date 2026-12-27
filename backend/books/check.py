"""只在调用方的临时服务上执行，绝不对用户正在使用的成绩册写测试数据。"""

import http.client
import json


def check_book(port):
    def request(action, status=200, **fields):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=90)
        try:
            conn.request(
                "POST",
                "/api/book/" + action,
                json.dumps(fields).encode(),
                {"Content-Type": "application/json"},
            )
            res = conn.getresponse()
            data = json.loads(res.read())
            if res.status != status:
                raise RuntimeError(f"成绩册 {action} 返回 {res.status}，期望 {status}")
            return data
        finally:
            conn.close()

    b = request("get", book="demo")

    def change(action, **fields):
        nonlocal b
        response = request(action, book=b["id"], rev=b["rev"], **fields)
        b = response["book"]

    def verify(ok, label):
        if not ok:
            raise RuntimeError("成绩册检查失败 · " + label)
        print("通过  " + label)

    change("grade", trusted=True)
    verify(
        [item["score"] for item in b["auto"].values()] == [100, 100, 100, 100, 50, None],
        "全班初评 100、100、100、100、50、转人工",
    )
    change(
        "scan", task=b["task"], students=b["students"], tools=["output", "boolean"], confirmed=True
    )
    verify(
        b["report"]["counts"]["flag"] == 3
        and b["auto"]["S02"]["score"] == 100
        and "token" not in b["report"],
        "补测只提示复核，S02 的原测初分仍是 100",
    )
    draft = request("suggest", book="demo", rev=b["rev"], sid="S02", mode="rule")
    verify("14" in draft["text"], "本地模板指出第 14 天，没有调用模型")
    change("publish", sid="S02", score=95, comment="请检查第 14 天。", confirm=True)
    key = b["published"]["S02"]["key"]
    change("save", sid="S02", score=97, comment="新草稿")
    receipt = request("result", book="demo", key=key)
    verify(
        receipt["score"] == 95 and b["marks"]["S02"]["score"] == 97,
        "学生看到 95，教师保留 97 的新草稿",
    )
    request("save", 400, book="demo", rev=1, sid="S02", score=0, comment="旧窗口")
    change("release", ids=["S02"], confirm=True)
    request("result", 400, book="demo", key=key)
    latest = b["published"]["S02"]
    verify(
        latest["version"] == 2 and latest["score"] == 97, "过期写入被拒绝，第 2 版发布后旧链接失效"
    )
    change("withdraw", sid="S02", confirm=True)
    request("result", 400, book="demo", key=latest["key"])
    verify(not b["published"] and b["marks"]["S02"]["score"] == 97, "撤回后不再可查，草稿仍在")
