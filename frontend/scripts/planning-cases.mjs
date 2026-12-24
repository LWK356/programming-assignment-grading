// P2-02/03. Serve an isolated CPU build on 4186. --before reproduces two bugs
// on the previous build. --votes or --modes can be run separately after fixes.
// Only CPU requests leave the browser. A model request is always fulfilled locally.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { join } from 'node:path'
import { isDeepStrictEqual } from 'node:util'

const origin = 'http://127.0.0.1:4186'
const args = process.argv.slice(2)
assert.ok(args.every(x => ['--before', '--votes', '--modes'].includes(x)))
const before = args.includes('--before')
const sample = await readFile(new URL('../src/teacher/teacher-demo.json', import.meta.url), 'utf8')
assert.equal(createHash('sha256').update(sample.replaceAll('\r\n', '\n').trim()).digest('hex'),
  '1cfffd193ed69090cd9a9abf139e8f79a1745425a28cc9575c67b543a7287863', '示例已变动，请先复核来源')
const demo = JSON.parse(sample)
// Nine distinct answers at one unknown input exceed most_common(8).
const many = { ...demo, reference:'', students:Object.fromEntries(Array.from({length:9},(_,n)=>[
  'P'+n,'def is_overdue(days):\n    return '+(n+2)+' if days == 14 else days > 14',
])) }
let roster = demo.students
const { chromium } = createRequire(import.meta.url)(process.env.EDU_PLAYWRIGHT || 'playwright')
const browser = await chromium.launch({ executablePath: process.env.EDU_CHROME, headless: true })
const page = await browser.newPage({ serviceWorkers: 'block', viewport: { width: 1366, height: 768 } })
page.setDefaultTimeout(18000)
const button = name => page.getByRole('button', { name, exact: true })
const click = name => button(name).click()
const visible = text => page.getByText(text, { exact: true }).first().waitFor()
const shot = name => process.env.EDU_OUT && page.screenshot({ fullPage: true,
  path: join(process.env.EDU_OUT, 'planning-' + (before ? 'before-' : 'after-') + name + '.png') })
const alert = page.getByRole('alert')
const start = '开始全班质检'
const analyze = '分析题目'
const scan = () => click(start)
const plan = () => click(analyze)
const endpoint = op => origin + (op === 'tasks' ? '/api/tasks' : '/api/new/' + op)
const calls = { tasks: 0, plan: 0, scan: 0 }
const totals = { votesRejected: 0, modeRejected: 0, realScans: 0, simulatedModelPlans: 0, historyChecks: 0 }
let active, stage, template, cpuPlan, pageErrors = 0, consoleErrors = 0, blocked = 0

page.on('pageerror', () => pageErrors++)
page.on('console', msg => { if (msg.type() === 'error') consoleErrors++ })
page.on('dialog', dialog => dialog.accept())

async function real(route) {
  const response = await route.fetch({ maxRedirects: 0 })
  try {
    assert.equal(response.status(), 200)
    return await response.json()
  } finally { await response.dispose() }
}

await page.route('**/*', async route => {
  const req = route.request()
  const url = new URL(req.url())
  if (url.origin === origin && req.method() === 'GET' && !url.pathname.startsWith('/api/')) {
    return route.continue()
  }
  try {
    const current = active
    assert.ok(current && !current.used && req.url() === endpoint(current.op))
    const { op, mode = 'cpu', reply, inject } = current
    assert.equal(req.method(), op === 'tasks' ? 'GET' : 'POST')
    current.used = true
    calls[op]++
    if (op !== 'tasks') {
      const body = req.postDataJSON()
      current.body = body
      assert.ok(!body.task.students && [demo.reference, ''].includes(body.task.reference))
      if (op === 'plan') {
        assert.ok(!body.students && body.mode === mode)
        // Never fetch or continue a model plan, including the wrong-mode case.
        if (mode === 'model') {
          assert.ok(cpuPlan && ['cpu', 'model'].includes(reply))
          totals.simulatedModelPlans++
          return await route.fulfill({ json: { ...cpuPlan, mode: reply } })
        }
        assert.equal(mode, 'cpu')
      } else {
        assert.ok(!body.mode && body.confirmed === true && isDeepStrictEqual(body.students, roster))
      }
    }
    if (inject) return await route.fulfill({ json: await inject(route) })
    await route.continue()
  } catch {
    blocked++
    await route.abort().catch(() => {})
  }
})

async function call(op, action, options = {}) {
  const current = active = { op, ...options }
  const [response] = await Promise.all([page.waitForResponse(r => r.url() === endpoint(op)), action()])
  await response.finished()
  assert.ok(current.used && !blocked, '请求重复、地址或合成输入不符')
  assert.equal(response.status(), 200)
  await page.locator('.waiting').waitFor({ state: 'hidden' })
  active = undefined
  assert.equal(pageErrors, 0)
  const result = await response.json()
  if (options.reject) {
    await alert.waitFor()
    assert.match(await alert.innerText(), /数据|格式|协议|模式|规划|异常|字段|不完整/)
  } else {
    await alert.waitFor({ state: 'hidden' })
    if (op === 'scan' && !options.inject) {
      assert.ok(result.token)
      totals.realScans++
    }
  }
  return { result, body: current.body }
}

async function open(noRef = false) {
  const { result } = await call('tasks', () => page.goto(origin + '/teacher.html'))
  assert.ok(result.model.ok === false, '隔离服务应处于离线 CPU 模式')
  await visible('模型未连接')
  if (noRef) {
    await click('粘贴 JSON')
    await page.locator('dialog textarea').fill(JSON.stringify({ ...demo, reference: '' }))
    await click('导入')
  } else await click('载入示例')
  assert.equal(await button('CPU 规则').getAttribute('aria-pressed'), 'true')
  assert.ok(await button('模型模式').isDisabled())
}

async function approve() {
  const checks = page.locator('.config-actions input')
  await checks.first().waitFor()
  assert.equal(await checks.count(), 2)
  assert.ok(await button(start).isDisabled())
  await checks.first().check()
  assert.ok(await button(start).isDisabled())
  await checks.last().check()
}

const count = n => q => { q.distribution[0][1] = n }
const votes = [
  ['999', count(999)],
  ['超过全班', count(7)],
  ['超过参与人数', count(5)],
  ['合计超出参与人数', count(3)],
  ['负数', count(-1)],
  ['零', count(0)],
  ['非安全整数', count(Number.MAX_SAFE_INTEGER + 1)],
  ['小数', count(1.5)],
  ['字符串', count('2')],
  ['缺失票数', q => q.distribution[0].pop()],
  ['缺失分布', q => { delete q.distribution }],
  ['空分布', q => { q.distribution = [] }],
  ['重复结果', q => { q.distribution[1][0] = q.distribution[0][0] }],
  ['split超限', q => { q.split = 999 }],
  ['split为零', q => { q.split = 0 }],
  ['split不符', q => { q.split = 1 }],
  ['分歧数超过未知输入', (_,r) => { r.disagreements = r.total-r.known+1 }],
  ['分歧数少于代表问题', (_,r) => { r.disagreements = 1 }],
  ['代表问题过多', (_,r) => { r.questions.push(...r.questions); r.disagreements=4 }],
]

async function testVotes() {
  stage = '无参考解'
  await open(true)
  await call('plan', plan)
  await approve()
  for (const [name, mutate] of votes) {
    stage = '分歧 · ' + name
    await call('scan', scan, { reject: !before, inject: async route => {
      // Each case starts from the same unmodified real CPU response.
      template ??= await real(route)
      const data = structuredClone(template)
      assert.ok(data.questions.length === 2 && data.counts.clear + data.counts.flag === 4)
      const q = data.questions[0]
      assert.ok(q.split === 2 && isDeepStrictEqual(q.distribution.map(p => p[1]), [2, 2]))
      mutate(q,data)
      return data
    } })
    if (before) {
      await visible('999 份')
      await shot('votes')
      console.log('整改前复现 1 项：无参考解页面展示 999 份')
      return
    }
    await button(start).waitFor()
    assert.ok(await button(start).isEnabled())
    assert.equal(await page.getByLabel(/教师期望输出/).count(), 0)
    assert.equal(await page.getByText('999 份').count(), 0)
    if (name === '999') await shot('votes')
    totals.votesRejected++
  }

  stage = '无参考解重试和教师补测'
  const { result: recovered } = await call('scan', scan)
  assert.ok(recovered.token !== template.token && recovered.questions.length === 2)
  await visible('输出分歧 2')
  assert.ok(isDeepStrictEqual(recovered.questions[0].args, [0]))
  await page.getByLabel('教师期望输出 1').fill('false')
  await page.getByText('加入教师补测并重新配置').first().click()
  const { body } = await call('plan', plan)
  const confirmed = [{ args: [0], expected: false }]
  assert.ok(isDeepStrictEqual(body.task.confirmed, confirmed))
  await approve()
  const extra = await call('scan', scan)
  assert.ok(isDeepStrictEqual(extra.body.task.confirmed, confirmed))
  assert.ok(extra.result.token !== recovered.token && extra.result.counts.flag > 0)
  await button('待复核 ' + extra.result.counts.flag).waitFor()

  stage = '真实九种输出只列八项'
  await click('修改作业')
  await click('粘贴 JSON')
  await page.locator('dialog textarea').fill(JSON.stringify(many))
  await click('导入')
  roster = many.students
  await call('plan', plan)
  await approve()
  const { result: partial } = await call('scan', scan)
  assert.equal(partial.counts.clear + partial.counts.flag,9)
  const question = partial.questions.find(q => q.args[0]===14)
  assert.equal(question.split,8)
  assert.equal(question.distribution.length,8)
  assert.equal(question.distribution.reduce((s,pair)=>s+pair[1],0),8)
  await visible('输出分歧 1')
  await shot('partial')
  console.log('真实 9 份提交、8 项分布、split=8 通过')
  roster = demo.students
  stage = '搁置重算保护旧报告'
  await open()
  await call('plan', plan)
  await approve()
  const { result: initial } = await call('scan', scan)
  const hold = async () => {
    await click('搁置 [0]')
    await page.locator('dialog select').selectOption({ label: '题意不明确' })
    await click('搁置并重算全班')
  }
  await call('scan', hold, { reject: true, inject: async route => {
    const data = await real(route)
    assert.ok(data.token !== initial.token && data.counts.flag === 1)
    // Change only the questions field of a fresh rescan, preserving its new token.
    data.questions = structuredClone(template.questions)
    count(999)(data.questions[0])
    return data
  } })
  await button('待复核 3').waitFor()
  assert.equal(await page.locator('tbody tr').count(), 6)
  assert.equal(await page.getByText('999 份').count(), 0)
  const retry = await call('scan', hold)
  assert.ok(retry.result.token !== initial.token && retry.result.counts.flag === 1)
  await button('待复核 1').waitFor()
  assert.equal(totals.votesRejected, votes.length)
  console.log('逐项异常已拒绝', votes.length, '真实教师补测及重扫 1 组，异常搁置保留旧报告并重试 1 组')
}

async function refresh(ok, history) {
  // Simulate only model availability. The history label must stay unchanged.
  await call('tasks', () => click('刷新模型状态'), {
    inject: () => ({ tasks: [], model: { ok, name: '协议模拟', why: ok ? '' : '协议模拟离线' } }),
  })
  await visible(ok ? '模型列表已连接' : '模型未连接')
  await visible('本机后端 · ' + history)
  totals.historyChecks++
}

async function testModes() {
  stage = 'CPU 请求与模型标记冲突'
  await open()
  await call('plan', plan, { reject: !before, inject: async route => {
    const data = await real(route)
    assert.ok(data.mode === 'cpu')
    data.mode = 'model'
    return data
  } })
  if (before) {
    await approve()
    await call('scan', scan)
    await visible('本机后端 · 模型规划')
    await shot('mode')
    console.log('整改前复现 1 项：CPU 规划错误回显模型来源')
    return
  }
  await button(analyze).waitFor()
  assert.equal(await button(start).count(), 0)
  assert.equal(await button('CPU 规则').getAttribute('aria-pressed'), 'true')
  await shot('mode')
  totals.modeRejected++

  stage = 'CPU 离线重试及历史来源'
  await call('plan',plan,{inject: async route => ({
    ...await real(route), metric:{ms:17,prompt:98765,tokens:50,cached:null},
  })})
  await visible('CPU 规则建议')
  assert.doesNotMatch(await page.locator('main').innerText(),/98765/)
  console.log('CPU 模式不显示错误的模型用量')
  await click('修改作业')
  cpuPlan = (await call('plan', plan)).result
  assert.equal(cpuPlan.mode, 'cpu')
  await approve()
  await call('scan', scan)
  await visible('本机后端 · CPU 规则规划')
  await refresh(true, 'CPU 规则规划')
  await click('修改作业')
  await click('模型模式')

  stage = '模型请求与 CPU 标记冲突（仅浏览器模拟）'
  await call('plan', plan, { mode: 'model', reply: 'cpu', reject: true })
  await button(analyze).waitFor()
  assert.equal(await button(start).count(), 0)
  assert.equal(await button('模型模式').getAttribute('aria-pressed'), 'true')
  totals.modeRejected++

  stage = '模型请求正常回显与历史来源（仅浏览器模拟）'
  await call('plan', plan, { mode: 'model', reply: 'model' })
  await approve()
  await call('scan', scan)
  await visible('本机后端 · 模型规划')
  await refresh(false, '模型规划')
  assert.equal(totals.simulatedModelPlans, 2)
  assert.equal(totals.modeRejected, 2)
  assert.equal(totals.historyChecks, 2)
  console.log('规划协议 4 组，刷新后来源 2 组。模型请求 2 次均由浏览器拦截模拟，未调用真实模型。')
}

try {
  if (args.includes('--votes') || !args.includes('--modes')) await testVotes()
  if (args.includes('--modes') || !args.includes('--votes')) await testModes()
  assert.equal(pageErrors + consoleErrors + blocked, 0)
  console.log(before ? '整改前复现完成' : '整改后验证通过', totals)
} catch (error) {
  console.error('失败阶段', stage, error.name, error.stack?.split('\n').find(s => s.includes('planning-cases.mjs:')))
  process.exitCode = 1
} finally {
  console.log({ calls, blocked, pageErrors, consoleErrors })
  await browser.close()
}
