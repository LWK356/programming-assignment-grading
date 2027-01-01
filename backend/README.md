# EduGrade 三端账号、教师成绩册与学生练习 · Team83 赛前联调

**三端统一登录版 0.6 为主入口。** 赛前分支 `feat/backend-integration-83`。先按[准备环境](#只有源码时准备环境)安装 Python 3.12 依赖。在仓库根目录运行 `.\backend\run.cmd campus-check`，再按下面选择一种方式。默认地址为 `http://127.0.0.1:6010/`，以终端为准。

| 用途 | Windows 命令 | 数据与登录 |
| --- | --- | --- |
| 日常开发 | `.\backend\run.cmd` | 首次为 `admin01` 设置密码，再登录给虚构师生设置密码。沿用 `backend/private/campus/campus.sqlite3`。 |
| 合并演示 | `.\backend\run.cmd --demo` | 首次自动生成 6 个虚构账号各自的随机密码。仅写入独立的 `backend/private/campus/demo/`，再次启动保留原库和已改密码。 |

演示时在本机打开 `backend/private/campus/demo/demo-accounts.txt` 查看初始密码。用学生 `202311012116` 提交 Q01，再用教师 `T10001` 进入 Python 一班批改。演示库同样要登录。初始密码文件是明文，仅限本机，切勿分享、截图或打包。需要全新演示时加 `--data-dir backend/private/rehearsal2`，会在该目录下另建 `demo/`。Linux 用 `sh backend/run.sh --demo`。也可用 `python -m backend --demo`。

**队长合并时**，保留 `backend/` 和 `frontend/` 同级。将同一次可信构建的 `campus.html` 和 `assets/` 放在 `frontend/dist/`，启动后 `/` 和 `/campus.html` 共用 React 与本机 API，无需另开 Vite。也可加 `--frontend-dist "构建目录"` 指向别处。默认目录没有校园入口时用内置页，显式指定的目录缺件会报错。数据目录请放在静态资源之外。模型默认关闭，接入点见[模型联验](docs/模型联验.md)。

**从 0.5 更新的同学请先替换 Mock 和接口类型。** 同学期同门课学生只进一个班。转班后原班在任教师能处理原作业、原求助。两题交一题算已提交，交齐另计。学生看到每题当前正式成绩和评语，稿次只供教师复核。撤回第二稿 95 分后，仍在发布的第一稿 82 分恢复。详见[0.6 联调变化](docs/三端统一登录与管理员联调.md#06-与旧版的差异)。

| 你要联调什么 | 入口及边界 |
| --- | --- |
| 一个账号进入对应工作台 | [三端手册](docs/三端统一登录与管理员联调.md) · [数据关系](docs/账号与教学班数据库设计.md) · [完整协议](docs/openapi.json) · [脱敏样例](docs/mock.json) |
| 教师复核班级原稿 | [质检与发布](docs/校园版教师质检与发布.md)。教师登录后从任教班进入，查看满分补测、复验、试改、写评语和发布。 |
| 教师导入样例 | 校园版教师登录后可调用 `/api/tasks` 和 `/api/new/*`。仅演练，不写入班级。 |
| 连接本机推理 | 默认只用规则。已配置本机模型时才用 `python -m backend.campus --model 本机模型别名 --model-port 30000 --timeout 120`。仅允许回环地址，教师可选择规则或手动试改。 |

账号版、旧课堂和独立服务各用自己的身份规则与数据。旧版不提供校园权限。下面保留历史联调步骤，默认联调从上表开始。

## 旧版独立演练与兼容性检查

以下 `teacher`、`classroom`、`student` 使用各自的旧协议和独立数据，仅供原有用例回归。不要与统一登录版混用。旧版独立教师启动参数请放在 `teacher` 之后，例如 `python -m backend teacher --port 6006`。

**12 月 28 日新增师生联调模式**。Windows 在仓库顶层执行 `.\backend\run.cmd classroom-check` 可离线自检，执行 `.\backend\run.cmd classroom` 可启动。想看完整界面，请使用附带学生构建文件和 Team83 教师资源的演示包。学生用 127.0.0.1，教师用 localhost 和本次启动口令。详见 [师生联调、接口与学习笔记](docs/师生联调与学习.md)。

下面介绍保留的独立入口。常规模式不会联通两份旧数据库。

教师可以导入匿名 Python 作业，按原测评分，利用补测发现差异，试改并复验，再保存、发布或撤回评语和成绩。**补测不会自动扣分，试改不改原稿。只有教师确认发布后，本机成绩单才会更新。** 不连接学校教务系统。

保留第一轮 4 个质检接口，新增 12 个成绩册接口和教师模型状态接口。[Team83 联调清单](docs/成绩册.md) 说明按钮如何接线。默认使用 CPU 和 Python 自带的 SQLite，首次访问成绩册自动初始化。无需 GPU、密钥或单独安装数据库。仅供本机可信练习，未实现用户登录。

**学生端先看 [学生接口与自检](docs/student-api.md) 和 [验收与学习笔记](docs/学生端学习与验收.md)**。在仓库根目录执行 `.\backend\run.cmd student-check` 可以在隔离数据库中重演 Q01 → 预测与举例 → V01。日常练习记录保存在被 Git 忽略的 `backend/local/student.sqlite3`。教师单独质检的临时报告保存在内存中。

若已准备 `frontend/dist/student.html`，运行 `.\backend\run.cmd student` 即可启动本机 CPU 服务并自动打开学生页。优先使用 6006，若被占用则分配空闲端口，按窗口实际网址访问。Windows 离线包也可直接双击 `Start-Student.cmd`。

## 独立教师版如何运行

下列命令都从包含 `backend` 的顶层目录执行。先选与你手上材料相符的一行。

| 手上的材料 | 准备方式 |
| --- | --- |
| 已准备好 `backend/.venv` 的 Windows 工作区 | 直接运行下面的自检 |
| Windows x64 离线包，旁边有 `runtime` | 完整解压到可写短路径，保留目录布局。可双击顶层 `Check-CPU.cmd`，无需安装 Python |
| 只有源代码 | 先按下文建立 Python 3.12 虚拟环境 |

```powershell
.\backend\run.cmd check
```

自检使用随机本机端口、临时数据库和 [六份虚构提交](examples/teacher-demo.json)。先检查质检人数 **3 → 1 → 3 → 1** 和手动复验，再检查初评、草稿、发布、撤回及重启读回。不会访问正在运行的 6006 服务，也不会写日常成绩册。

要对照旧版独立教师前端，请在一个终端中保持以下服务运行。

```powershell
.\backend\run.cmd teacher
```

另开终端检查 [教师模型状态](http://127.0.0.1:6006/api/teacher/status) 或 [OpenAPI 字段](http://127.0.0.1:6006/openapi.json)。CPU 模式下 `model.ok=false` 正常。默认数据库在 `backend/private/teacher.sqlite3`，可用 `--data-dir` 指定独立可写目录。关机后成绩册仍保留，试改令牌会失效。

配套 Windows 演示包可直接打开 [教师工作台](http://127.0.0.1:6006/teacher)。纯后端 Git 分支不包含前端源码，彭帅可继续用 Vite 代理。要对照队长演示，将可信 Team83 包中 `EduGrade/frontend/teacher/` 的八个页面资源放入 `backend/local/teacher/` 后重启即可，目录已忽略。后端只提供固定资源和三个合成题，未合并旧管理端。

```powershell
(Invoke-RestMethod -Uri "http://127.0.0.1:6006/api/tasks").model
.\backend\run.cmd test
```

`test` 需要开发依赖。它使用单独的本机端口、合成数据和模拟的模型服务。**真实 SGLang 推理、React 页面、Linux 部署要分别验收**。跑通测试不代表这些环节已经通过。

## 独立服务的接口与分工

| 时机 | 请求 | 返回及下一步 |
| --- | --- | --- |
| 打开页面 | `GET /api/tasks` | 读取 `model.ok/name/why`。返回的旧演示题只作兼容 |
| 读题 | `POST /api/new/plan` | 输入域、可选工具、引用和候选输入，交给教师确认 |
| 复查和重扫 | `POST /api/new/scan` | 每份提交的分类与反例、班级计数、分歧和一枚新报告令牌 |
| 单份试改 | `POST /api/new/repair` | `ok`、`trace`、`message`。仅通过时返回候选、解释和差异 |

- 前端同学从 [对接说明](docs/联调.md) 和 [导入题包](examples/teacher-demo.json) 开始。影响预览、两份报告对比、脱敏导出由浏览器完成。
- 要读懂代码，按 [学习路线](docs/学习路线.md) 跟一遍 S02 的第 14 天反例。接口层在 [app.py](app.py)，业务流程在 [review.py](review.py)，执行器在 [engine/](engine/)。
- 模型同学使用 [模型对接与联验](docs/模型联验.md)。默认不探测模型。显式启动 `.\backend\run.cmd teacher --model edugrade-base --model-port 30000` 后，只会访问本机 127.0.0.1 的模型服务。别名由模型负责人确认。失败时页面应展示错误并让教师选择 CPU 或手改。
- 赛前来源、旧版差异见 [PROVENANCE.md](PROVENANCE.md)。本机成绩单链接仅用于演示。未提供跨班身份映射、旧课堂迁移、管理员权限或附录的 29 个旧接口。

## 只有源码时准备环境

推荐 CPython 3.12，当前验证版为 Windows x64 3.12.10。Windows 上先执行下面两条命令准备环境，再启动默认的统一登录版。使用独立目录，已有虚拟环境时先查看版本和路径。

```powershell
py -3.12 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-dev.txt
.\backend\run.cmd campus-check
.\backend\run.cmd
```

Linux 端预期使用下列命令。本轮只验证了 shell 语法。目标机器还需要实际检查进程限额、耗时、模型和前端。

```bash
python3.12 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements-dev.txt
sh backend/run.sh campus-check
sh backend/run.sh
```

`requirements.txt` 足够启动、自检和模型联验。跑 pytest 和 Ruff 才需要 `requirements-dev.txt`。需要在断网环境从源码准备依赖时，在**相同系统、架构、Python 版本**的联网准备机上先下载匹配的包。

```bash
python3.12 -m pip download --only-binary=:all: -r backend/requirements-dev.txt -d wheelhouse
```

将 `wheelhouse` 和源码复制到目标机器后，在断网环境执行以下命令。Windows 缓存不能代替 Linux 依赖。

```bash
python3.12 -m venv backend/.venv
backend/.venv/bin/python -m pip install --no-index --find-links wheelhouse -r backend/requirements-dev.txt
backend/.venv/bin/python -m pip check
sh backend/run.sh campus-check
```

整套比赛作品另需准备前端静态文件、目标 GPU 的 SGLang 环境和本地模型权重。赛前交付与赛期新增需各自留记录。[官方赛事规则](https://zero-to-sglang.datawhale.cc/ch/hackathon/rules)

## 运行边界

- 仅在可信单机使用匿名、已确认来源的课程练习。独立服务与旧课堂只适合本机演练。服务绑定 `127.0.0.1`，单进程，保留 Host 和 Origin 核对。独立服务没有用户鉴权。校园模式检查账号与班级，不提供生产环境多租户隔离。不要监听公网或将端口直接转发给陌生人。
- 学生练习只解析六行模板并计算其行为。教师质检用的参考解、学生函数和候选都只在受限子进程中执行。单批最多 256 个输入，墙钟超时 7 秒，Windows 和 Linux 代码路径设置了 256 MiB 内存限额。语法规则、系统资源限制和独立进程仍不足以承接公开的不可信代码。禁止把用户源码直接交给主进程运行。
- 每份作业在 SQLite 保留最新质检报告，重新初评会清除旧报告。试改所需的完整执行快照在内存中最多保留 5 份，30 分钟过期。评分、质检和模型调用共用单进程互斥锁。成绩册写入另有版本检查。
- 日志只记录已知路由、状态、耗时和模型用量等元数据。不要在题面、函数或注释中放入姓名、学号、凭据。不要将报告令牌、真实代码、数据库或本机日志提交到 Git。
- 发生异常时优先检查 `error` 或 `message`。保留本地导入内容，修正后再发起请求。端口被占用时可改用 `.\backend\run.cmd teacher --port 6016`，并同步修改 Vite 代理目标，不要终止不明进程。
