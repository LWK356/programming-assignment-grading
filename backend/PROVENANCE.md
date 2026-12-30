# 赛前基线与改动范围

这份代码用于孤炬的赛前联调与学习。以下功能、样例、协议和测试在开赛前已存在或已经完成。后续如重写或复用，应如实披露，通过新的提交记录区分赛期新增工作。不要把换目录、改框架或重录演示算作赛期创新。

## 本机账号联调 · 2026-12-30

- 基于学生端后端 `6473ce6` 和 12 月 29 日双端复核中的后端补丁，在本地 `feat/admin-accounts-83` 上增加 `backend.campus` 入口、教学班与学生档案、统一登录、管理员操作和权限检查。SQLite 使用专用目录，旧练习库不合并。成绩册和受限评测沿用此前机制，按账号、班级和具体作业重新组织访问范围。
- `campus/web/` 是方便演练身份切换的独立页面。未改动队友的前端工作区。接口定义和虚构样例通过 `python -m backend.campus.check --export 输出目录` 从临时库录制，含密码和会话校验值的位置均为占位符。
- 本轮成果属于赛前开发。未连接真实模型，未做校方身份对接与生产部署。教学规则和实验条件见[三端联调手册](docs/三端统一登录与管理员联调.md)。

## 师生联调 · 2026-12-28

- 本地合并教师端 `8cd5b6f` 和学生 API `445917c`。新增独立课堂模式、原稿映射、反馈读取、发布版次、分层规则提示、提问答疑、教师确认自述、临时库测试。成绩册入口沿用 Team83，目前只使用单机虚构班级。接口与规则的取舍见 [师生联调与学习](docs/师生联调与学习.md)。
- 纯后端分支不含彭帅的 React 工程及队长的八份教师静态资源。`classroom/` 中的教师口令页和学生跟进页是用于配合联调的最小页面。课堂模式给本机预览增加跟进入口，不修改队长交付的文件。前端联调分支另行保留原学生演示页 `89a8d30` 的历史。
- 上述都是赛前已有工作。无真实模型推理或付费调用，不能当作 SGLang 验证。公开数据署名沿用下文引用说明。

## Team83 增量 · 2026-12-27

- 此轮基于 `feat/teacher-fastapi` 的 `76b57e5d8ba7772d45bef7d6cdfa4168451fed24`。队长提供的 `EduGrade-Team83.zip` 的 SHA-256 为 `bcdc314088cf1aec82a12f95ae694b4d733c7dbb62290d3bbf31e643fcb77ff9`，包内清单 648 项核验通过。以 `docs/integration/API-Team83.md` 和教师页面实际字段为扩展依据。
- 沿用队长 `backend/gradebook.py` 的单作业 SQLite 结构、评分、发布快照、版本控制和 CSV 规则。迁移到 `books/`，用显式 FastAPI 路由与 Pydantic 字段接入已有执行器，增加并发冲突、原测类型、链接失效、失败回滚及重启验证。将 `teacher_http.py` 的教师页面白名单与模式提示适配为 `preview.py`，未将原生前端、旧学生端和管理员端纳入后端分支。
- 根据 `ai.py` 和 `provider.py` 接入教师评语与开发模式。服务默认 CPU，本机 SGLang 与可选云端分别限定并发。模型测试用替身。赛期预留 `asks`、`blocked`、`say` 未在本轮实现。
- `demo`、`peak`、`pairs` 和第一轮题包逐项相等。新增的两份去标识质数题节选来自队长包中 `backend/samples`，保留 [ProgFeed 数据署名、许可和改动说明](examples/数据说明.md)。这些是公开数据节选，不能当成新收集的教学数据或模型独立发现的反例。

## 第一轮对照材料

- 2026-12-27 赛前增量基于教师端本地提交 `76b57e5`。学生练习参考 v4 的六行模板、三道原题和三道变式、自造反例及补测规则。字段来自 Q01 v0.1 讨论稿与 12 月 23 日接口讨论稿。实现包括练习身份、SQLite、版本快照、学习追问、离线页面入口和测试。A4 分组、本机 30 天时间窗、10 次限额均为可讨论的体验设置，不代表队长已定稿。
- 联调前端基于彭帅的 `feat/frontend-q01` 提交 `93a3bb0`。本次单独添加 `student.html` 和 `src/student`，复用原示例的蓝色书本标识与前端锁文件。教师题包 `examples/q01-review.json` 仅含学生端的三组公开样例以及合成代码，复查结论不会写回学生练习库。

- 团队仓库起点为 `425d5c93c54bed4a8831001c3c85f044d71b6990`。原 README 保留。
- 需求以《EduGrade｜教师端优先 · 三人开发分工与统一接口》为准。收到的 Markdown 文件 SHA-256 为 `daa0855d8f1d2bedd3242fcc01f03927ea5d5211f39c3a51b5cf960f58f83880`。
- 队长提供的 `EduGrade(1).zip` 的 SHA-256 为 `2e7386b81b0a55ca6957d86e2165af3c3c726bb7baa86671bce540eb45faf2ce`。包内 `SHA256SUMS` 的 SHA-256 为 `18252baf145425c3e96cb8f9ddf2930773f0ac4024df3e112a1c415477c2bc78`，原样副本的 610 项核验通过。统一文档所列冻结压缩包的哈希为 `a1363a05aef39600f18ab8165f1e65c4cc3109e1c740006529a38e93be996ca4`。两份压缩包的哈希不同，本轮只认定收到的版本和已复现的行为，不能证明两个包字节相同。
- `examples/` 和回归用例来自统一文档的虚构图书题，以及 v8.2 的 `examples/new/peak.json`、`pairs.json` 两个合成题包。未纳入原始压缩包、真实作业、个人目录、旧数据库或聊天记录。

## 迁移对应关系

| 原版 backend 下的位置 | 本轮位置与处理 |
| --- | --- |
| `openwork/spec.py`、`openwork/typed.py`、`openwork/explore.py` | `engine/` 下同名文件。保留输入域、补测、留出、类型比较与随机种子。加强约束校验和空列表处理。 |
| `openwork/checks.py`、`quality/observe.py` | `engine/checks.py`、`policy.py`、`worker.py`。保留四类结果和反例复跑，拆开语法规则与执行流程。 |
| 旧版独立执行流程 | 新增 `engine/execution.py`、`limits.py`。按批发送 JSON，独立临时目录，限制运行时间和进程内存。仅在独立 Python 进程内编译运行受限函数。 |
| `openwork/api.py`、`openwork/spec.py`、`quality/model.py` | `review.py`、`repair.py`、`planning.py`、`model.py`。复用计划规则、提示、候选排序和一次性留出判定。快照改为每个服务实例独享，模型仅能显式接入本机。 |
| `server.py` | `app.py`、`schemas.py`、`boundary.py`、`codec.py`、`__main__.py` 重组为 FastAPI 四个接口。`data/legacy-tasks.json` 为从原版 GET /api/tasks 取出的五道合成演示题和静态选项，已移除动态模型状态。未迁移附录 29 个旧接口。 |
| 统一文档第 4～6、8、10 节 | `examples/`、`tests/contract/` 用作请求、预期输出与本机模型协议回放。删除占位令牌，动态耗时单独断言。`selfcheck.py` 和 `tests/` 是本轮的回归工具。 |

## 第一轮有意保留的行为差异

- 传感器题 `peak` 的题面明确允许空列表，旧实现从两个非空样例推断出 `nonempty`。新实现允许空列表，并保留教师显式输入域。两版对照中 A04 的失败检查数从 62 变为 61，四份作业的分类与展示的反例相同。固定种子与当前样例以外，数字可能变化。
- 只在补测或留出中指定 `after` 时也观察第一个参数。任一组出现多解时暂停自动补测。模型建议的引文需要和工具含义相符，避免截取否定句造成误导。仍须教师确认。
- 拒绝重复 JSON 键、未约定字段、非布尔确认值和过大输入。默认 CPU，显式指定本机模型后才会查询其状态。旧入口 `/new` 由新前端接替，不由此服务提供。

原版在仓库外只读保留，运行与测试无须它。这里的进程约束只用于本机受控练习。Windows 限制参考微软的 [基本限制字段](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_basic_limit_information) 和 [扩展限制字段](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_extended_limit_information)。
