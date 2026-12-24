# EduGrade 前端

教师工作台用于检查编程作业的测试覆盖。教师可以查看学生提交的反例、搁置有争议的输入、重算全班结果并验证修订候选。成绩只做模拟，学生原稿保持不变。

| 页面 | 用途 | 运行条件 |
| --- | --- | --- |
| [教师工作台](http://127.0.0.1:5173/teacher.html) | 当前联调入口。载入[六人合成题](./src/teacher/teacher-demo.json)，选择 CPU 规则 | 完整流程需要本机 6006 后端。模型离线时可用手动验证 |
| [静态练习页](http://127.0.0.1:5173/) | 保留原有的学生与教师示例切换 | 仅前端，不执行 Python |

## 第一次运行

以下命令适用于 Windows PowerShell。已验证的环境为 Node.js 24、npm 11 和 Python 3.12。首次安装 npm 依赖可能需要联网。

从仓库根目录进入前端目录，按锁文件安装依赖。已有依赖且锁文件未变时可跳过安装。

```powershell
Set-Location frontend
npm.cmd ci --ignore-scripts
```

**终端一 · 后端**　如果队友的兼容服务已经在 6006 运行，跳过这一步。否则在 `frontend` 下使用团队单独提供的原版 v8.2 压缩包。启动器会校验文件摘要，原包不随仓库分发。

```powershell
$archive = (Read-Host "请输入 EduGrade.zip 的完整路径").Trim('"')
python -I -B -X utf8 scripts/cpu.py "$archive"
```

**终端二 · 前端**　在另一个终端从仓库根目录运行。确认 5173 空闲，启动后打开输出地址下的 `/teacher.html`。需要停止时在各自的终端按 Ctrl+C。

```powershell
Set-Location frontend
npm.cmd run dev
```

**快速核对**　载入示例 → 分析题目 → 核对并勾选两项确认 → 开始全班质检。首扫应有 3 份待复核。搁置输入 `[0]` 后只剩 S02，恢复后回到 3 份。只使用已审核的匿名练习，刷新或关闭页面前请复制需要保留的草稿。

## 构建与联调

在 `frontend` 下执行 `npm.cmd run check` 做类型检查，`npm.cmd run build` 构建两个页面。运行 `npm.cmd run preview` 后访问 [构建预览](http://127.0.0.1:4173/teacher.html)。

前端通过 Vite 将同源 `/api` 请求转到 `127.0.0.1:6006`，保留 Host。请求定义见 [api.ts](./src/teacher/api.ts)，回包核验见 [response.ts](./src/teacher/response.ts)。

| 请求 | 负责的功能 |
| --- | --- |
| `GET /api/tasks` | 检查模型连接状态 |
| `POST /api/new/plan` | 分析题目与工具，不传学生名单 |
| `POST /api/new/scan` | 质检全班、搁置或恢复输入后重算 |
| `POST /api/new/repair` | 按当前报告和提交编号验证候选 |

[五分钟演示与隔离测试](./docs/教师端演示.md) · [赛前成果与接口约定](./docs/赛前成果.md)

本阶段已验证原版 v8.2 CPU 流程。新版 FastAPI、真实 SGLang 推理和比赛机器断网启动仍待联调。浏览器回归需另备 Playwright 和 Chromium 内核浏览器。批量测试请使用隔离端口，以免让正在演示的报告过期。
