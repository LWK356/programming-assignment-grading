"""可选的 A 岗联调练习。用内置 Q01 构造一份作业，只走模型和评测层，不读写课堂库。"""

import json
from datetime import datetime
from pathlib import Path

from .books.feedback import suggest
from .classroom.delivery import public_task
from .model import ModelError
from .provider import TeacherModel
from .review import ReviewService
from .siliconflow import SiliconFlow
from .student.catalog import ITEMS


def run_lab(transport: SiliconFlow, root: Path):
    print("可选实验：只用固定 Q01 合成题，向硅基流动发送题目、公开样例、合成代码和可见证据。")
    print(
        "读题 1 次、试改 1 到 3 次、评语 1 次。共最多 5 次，可能计费。候选会在本机受限子进程复验。"
    )
    print("不使用课堂数据库，不发布成绩。统计只存入 reports，单独计数。")
    if input("输入 YES 并回车允许本次实验，其他输入取消 > ").strip() != "YES":
        print("已取消，没有发送请求。")
        return
    teacher = TeacherModel(transport)
    review = ReviewService(teacher)
    sample = ITEMS["I1"]
    task = public_task(sample, "T1", 1)
    original = sample.starter.replace("> 60", "% 100 >= 60")
    results = {
        "model": teacher.name,
        "provider": teacher.kind,
        "exercise": "Q01",
        "context": "synthetic-lab",
        "published": False,
        "completed": False,
    }
    try:
        print("1 / 3   读题规划")
        plan = review.plan(task, "model")
        results["candidate_inputs"] = len(plan["probes"])
        results["proposed_100"] = [[100]] in plan["probes"]
        print(
            "通过输入校验的候选数",
            len(plan["probes"]),
            "，其中是否含单独的 [100]",
            results["proposed_100"],
        )
        print("本地扫描固定加入 [100]，与模型是否提出它无关。")
        scanned = review.scan(
            {
                "task": task,
                "students": {"DEMO": original},
                "confirmed": True,
                "probes": [[[100]]],
                "tools": ["output"],
                "exclude": [],
            }
        )
        row = scanned["rows"][0]
        results["detected"] = row["status"] == "flag"
        if not results["detected"]:
            raise ValueError("固定示例未复现，请先运行 Check.cmd。")
        print("2 / 3   单稿试改")
        verdict = review.repair(scanned["token"], "DEMO", "model")
        results["repair_rounds"] = len(verdict["trace"])
        results["verified"] = verdict["ok"]
        print("试改轮数", results["repair_rounds"], "。", verdict["message"])
        print("3 / 3   评语草稿")
        # 这是固定合成练习。T1 五组试算，所选原稿在 T1 全部通过。
        auto = {"score": 100, "passed": 5, "total": 5}
        entry = {
            "task": task,
            "students": {"DEMO": original},
            "auto": {"DEMO": auto},
            "report": scanned,
            "practice": True,
        }
        draft = suggest(review, entry, "DEMO", "model")
        results["feedback_chars"] = len(draft["text"])
        print("评语通过长度校验，共", results["feedback_chars"], "字。内容质量请在教师端单独核对。")
        results["completed"] = True
        print("三个步骤均已返回。请单独查看 verified 判断试改结果。")
    except (ValueError, ModelError) as exc:
        raise SystemExit("实验中止。" + str(exc)) from None
    finally:
        results.update(teacher.metrics())
        now = datetime.now().astimezone()
        results["created_at"] = now.isoformat(timespec="seconds")
        folder = root / "reports"
        try:
            folder.mkdir(exist_ok=True)
            target = folder / now.strftime("lab-%Y%m%d-%H%M%S-%f.json")
            target.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
            print("统计已写入", target)
        except OSError:
            print("统计无法落盘，请检查目录写权限。")
        print("请求", results["attempts"], "次，格式有效", results["valid_responses"], "次。")
