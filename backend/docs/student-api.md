# 学生练习的接口与自检

> 本篇保留原独立入口的说明。12 月 28 日的 [师生联调模式](师生联调与学习.md) 使用专用数据库、匿名学生会话和本机教师口令，已支持实际提交、答疑、自述认可与成绩收件箱。普通启动方式不会自动连接两端。

在顶层运行 `.\backend\run.cmd student-check`。只用合成数据，在临时目录创建练习库，验证后关闭服务。要保留个人练习历史，正常执行 `.\backend\run.cmd teacher`。使用相同的浏览器、相同的主机名。`localhost` 和 `127.0.0.1` 会有不同的 Cookie。

## 先记住这五个名字

`A3` 是作业，`I1` 是这份作业内的一道题，`Q01` 是展示题号，`T1` 是测试版本。以 `S` 开头的 ID 指一次提交。新提交会生成新的 ID，历史代码、版本和试算分保持原样。以 `R` 开头的 ID 指通过原题后保存的一次学习轮次。

## 给前端的约定

同源请求统一加 `/api/v1`。首次发送 `POST /practice/session`，正文是空对象 `{}`。服务器生成本机匿名身份，返回 `csrf_token` 并设 HttpOnly Cookie。刷新时用相同请求恢复，或 `GET /me` 查看。新身份无法读取旧身份的练习记录。不要在网页里提供任意指定用户的输入框。

后面的 POST 都发送 JSON 以及 `X-CSRF-Token`。会写入记录的请求还要有 `Idempotency-Key`，建议一次确认生成一个 `crypto.randomUUID()`。网络中断、超时或收到 503 时，重发原始正文和原键。明确再次提交才换键。相同键换正文或接口会返回 409。

| 动作 | 请求 | 使用的字段 |
| --- | --- | --- |
| 找作业 | GET `/courses` 和 `/courses/C1/assignments` | `items` 中的课程、作业 ID 和开放状态 |
| 06 读题 | GET `/assignments/A3` | `items` 里的题号、题干、初始代码、输入域、公开组、测试版本、规则修订和剩余次数 |
| 07 试跑 | POST `/items/I1/runs` | `source` 与 `mode`。`public` 不带输入，`custom` 必须带 `input` 数组。返回 `results`，`counted=false` |
| 08 提交 | POST `/items/I1/submissions` | `source`、`expected_suite_id` 和 `expected_policy_rev`。变式另带 `parent_round_id`。成功 201 |
| 09 历史 | GET `/items/I1/submissions?limit=20` | 由新到旧。下页传 `cursor`，值为上页 `next_cursor`。`effective_grade` 为空表示未发布，0 分有效 |
| 10 回看 | GET `/submissions/{submission_id}` | 当时的 `source`、`public_results`、该次批注和有效成绩来源。不覆盖编辑器 |
| 24 进度 | GET `/assignments/A3/progress` | 每道原题最新一次的阶段状态、学习轮次和自述状态 |
| 25 追问 | GET `/learning-rounds/{round_id}` | 新旧提交、修订号、当前追问、过往作答、自述和变式。`archived=true` 时只读 |
| 26 作答 | POST `/learning-rounds/{round_id}/attempts` | `round_rev` 与 `kind`。预测带 `challenge_id`、`pick`，定位带 `challenge_id`、`positions`，举例带 `input`。还支持 `peek` 和 `recall` |
| 27 自述 | POST `/learning-rounds/{round_id}/explanations` | `round_rev` 和 1～120 字的 `text`。修订另存，教师确认状态从 `pending` 开始 |

### 提交示例

仅示意下面这次请求。实际测试版本和规则修订从读题响应获取。

```json
{
  "source": "def count_pass(scores):\n    n = 0\n    for s in scores:\n        if s > 60:\n            n += 1\n    return n",
  "expected_suite_id": "T1",
  "expected_policy_rev": 1
}
```

首版提交的响应节选如下。

```json
{
  "attempt_no": 1,
  "suite_id": "T1",
  "passed_count": 3,
  "total_count": 5,
  "provisional_score": 60,
  "status": "needs_fix",
  "probe_status": "not_run",
  "effective_grade": null
}
```

`review_required` 表示原测试拿到满分但额外检查发现冲突，仍保留试算分。`passed` 表示已通过这套检查。教师端旧工作台的复查任务与学生练习库相互独立。测试用夹具模拟发布和退回，页面不会伪造正式成绩或教师确认。学生无法调用写分接口。

### 错误如何处理

- 401 或 CSRF 校验失败时停止当前操作，提示刷新身份。不要把旧草稿自动提交给新身份。
- 409 `SUITE_CHANGED` 或 `POLICY_CHANGED` 时保留草稿，重新读题，等学生确认后用新键提交。`CLOSED` 和 `ATTEMPTS_EXHAUSTED` 禁止继续提交，仍能看记录和试跑。
- 409 `ROUND_STALE` 或 `CHALLENGE_USED` 时重新取学习轮次。不要沿用旧题的选项。
- 422 显示 `message`，并根据 `field` 定位到源码或输入。422 不扣次数。
- 503 保留原内容和操作编号。需要排查时记下 `request_id`，不要转发 Cookie、源码或 CSRF 令牌。

## 数据和适用范围

要与彭帅的教师工作台联调，先打开学生提交历史，选定版本，点击“复制这版代码”。教师在自己的本机工作台导入 [Q01 复查题包](../examples/q01-review.json)，再点“粘贴代码”，使用新的虚构编号如 `S04`。该题包只包含三组公开样例和三份虚构提交。复查使用教师确认的输入范围和独立的补测，不应把教师报告中的通过组数与学生试算分直接换算。复制动作不包含分数、身份或测试明细，但源码可能有个人注释，仍需自行检查。

- 仅限本机虚构练习。第一次建库起约 30 天开放，截止为第 30 天晚上 22 点，按东八区计算。单题 10 次。练习 Cookie 有效期 30 天。清除 Cookie、到期或换设备均不能自动找回旧身份。
- A3 首次只有 Q01，A4 有 Q02 和 Q03。每题通过后才列出对应变式。允许独立尝试变式，不能把一次通过解释成学生已经掌握。旧轮次一直可在对应的历史提交上读取。
- 六行函数只提取有限操作，不运行提交的源码。保留题目函数名和参数，初始化、循环、条件、加减赋值和返回的缩进分别为 4、4、8、12、4 个空格。允许空行和注释。自定义运行最多 100 个整数，自造反例为 1～8 个整数。Q01 满分后检查整个分数域的单元素输入，其余题只做有限补测。
- 只在学生路由保存本机练习数据，可通过 `EDUGRADE_STUDENT_DB` 指定单独的可写路径。数据库含源码和内部结果，不要上传或发到群里。学生接口不会返回内部结果。本机文件拥有者可读数据库，本版本不能用于真实课堂或公网服务。
- 提示与求助按 Q01 首轮约定暂不开启。真实账号、教师确认自述、发布成绩、启用新测试及前后端权限闭环要和队友继续对齐。`/openapi.json` 提供实现中的完整类型，赛前讨论稿仍作为联调参考。
