// Run only against the separate v8.2 CPU test instance behind the build on 4186.
// Reuse one real response per group of corruptions to avoid evicting the live report.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { setTimeout as delay } from 'node:timers/promises'
import { isDeepStrictEqual } from 'node:util'

const origin = 'http://127.0.0.1:4186'
const sample = await readFile(new URL('../src/teacher/teacher-demo.json', import.meta.url), 'utf8')
assert.equal(createHash('sha256').update(sample.replaceAll('\r\n', '\n').trim()).digest('hex'),
  '1cfffd193ed69090cd9a9abf139e8f79a1745425a28cc9575c67b543a7287863', '示例已变动，请先复核来源')
const { students, reference } = JSON.parse(sample)
const invalidPython = 'def is_overdue(days):\n    return days >'
const { chromium } = createRequire(import.meta.url)(process.env.EDU_PLAYWRIGHT || 'playwright')
const browser = await chromium.launch({ executablePath: process.env.EDU_CHROME, headless: true })
const page = await browser.newPage({ serviceWorkers: 'block' })
page.setDefaultTimeout(15000)

const button = name => page.getByRole('button', { name, exact: true })
const click = name => button(name).click()
const alert = page.getByRole('alert')
const editor = page.locator('textarea:visible')
const verify = () => click('验证手动修改')
const analyze = () => click('分析题目')
const scan = () => click('开始全班质检')
const invalid = /数据|JSON|格式|不完整|字段|协议/
const endpoint = op => origin + (op === 'tasks' ? '/api/tasks' : '/api/new/' + op)
const calls = { tasks: 0, plan: 0, scan: 0, repair: 0 }
const faults = []
let active, latest, blocked = 0, pageErrors = 0, consoleErrors = 0
const expectedErrors = []

page.on('pageerror', () => pageErrors++)
page.on('console', msg => {
  if (msg.type() !== 'error') return
  const i = expectedErrors.findIndex(({ url, pattern }) =>
    msg.location().url === url && /^Failed to load resource/.test(msg.text()) && pattern.test(msg.text()))
  if (i >= 0) expectedErrors.splice(i, 1)
  else consoleErrors++
})

// Permit only the reviewed local exercise and exactly one API call per UI action.
await page.route('**/*', async route => {
  const req = route.request()
  const url = new URL(req.url())
  if (url.origin === origin && req.method() === 'GET' && !url.pathname.startsWith('/api/')) {
    return route.continue()
  }
  const op = active?.op
  if (!op || req.url() !== endpoint(op) || req.method() !== (op === 'tasks' ? 'GET' : 'POST') || active.used) {
    blocked++
    return route.abort()
  }
  active.used = true
  calls[op]++
  try {
    const body = req.postDataJSON()
    if (op === 'plan' || op === 'scan') {
      assert.ok(!body.task.students && [reference, ''].includes(body.task.reference))
      if (op === 'plan') assert.ok(!body.students && body.mode === 'cpu')
      else assert.ok(body.confirmed === true && isDeepStrictEqual(body.students, students))
    }
    if (op === 'repair') {
      assert.ok(body.id === 'S02' && body.mode === 'manual' && body.token === latest)
      assert.ok([reference, invalidPython].includes(body.code))
    }
    if (active.inject) return await active.inject(route)
    await route.continue()
  } catch {
    blocked++
    await route.abort().catch(() => {})
  }
})

async function call(op, action, inject, disconnected = false) {
  active = { op, inject, used: false }
  const [response] = await Promise.all([
    page.waitForEvent(disconnected ? 'requestfailed' : 'response', r => r.url() === endpoint(op)),
    action(),
  ])
  assert.ok(active.used && !blocked, '请求重复、地址或合成输入不符')
  active = undefined
  if (!disconnected) await response.finished()
  await page.locator('.waiting').waitFor({ state: 'hidden' })
  assert.equal(pageErrors, 0, '浏览器出现未捕获异常')
  if (inject) return
  assert.equal(response.status(), 200, op + ' 真实服务未正常响应')
  const result = await response.json()
  if (op === 'scan') {
    assert.ok(result.token && latest !== result.token, '新报告未更新')
    latest = result.token
  }
  await alert.waitFor({ state: 'hidden' })
  return result
}

function corrupt() {
  let template
  return mutate => async route => {
    if (!template) {
      const response = await route.fetch({ maxRedirects: 0 })
      try {
        assert.equal(response.status(), 200)
        template = await response.json()
      } finally { await response.dispose() }
    }
    const json = structuredClone(template)
    mutate(json)
    await route.fulfill({ status: 200, json })
  }
}

async function reject(name, op, action, inject, message = invalid, disconnected = false) {
  console.log('检查', op, name)
  await call(op, action, inject, disconnected)
  await alert.waitFor()
  const warning = await alert.innerText()
  assert.ok(message.test(warning), '错误提示不符 ' + name)
  assert.ok(!/全部通过|已更新成绩|修复成功/.test(warning))
  assert.equal(await page.locator('h1:visible').count(), 1)
  assert.equal(pageErrors, 0)
  faults.push(name)
  return warning
}

function http(code) {
  return async route => {
    expectedErrors.push({ url: route.request().url(), pattern: new RegExp(String(code)) })
    await route.fulfill({ status: code, json: { error: '注入的服务错误 ' + code } })
  }
}
function breakConnection(route) {
  expectedErrors.push({ url: route.request().url(), pattern: /ERR_(FAILED|ABORTED|CONNECTION_RESET)/ })
  return route.abort('connectionreset')
}
async function timeoutOnce() {
  // Shorten just the next native AbortSignal timeout, without faking the fetch error.
  await page.evaluate(() => {
    const original = AbortSignal.timeout
    AbortSignal.timeout = ms => {
      AbortSignal.timeout = original
      return original.call(AbortSignal, Math.min(ms, 350))
    }
  })
}
async function stall(route) {
  expectedErrors.push({ url: route.request().url(), pattern: /ERR_(FAILED|ABORTED|TIMED_OUT)/ })
  await delay(900)
  await route.abort('timedout').catch(() => {})
}
async function configure() {
  await call('plan', analyze)
  const checks = page.locator('.config-actions input')
  await checks.first().check()
  await checks.last().check()
}
async function hold() {
  await click('搁置 [0]')
  await page.locator('dialog select').selectOption({ label: '题意不明确' })
  await click('搁置并重算全班')
}

try {
  await reject('model.ok 类型', 'tasks', () => page.goto(origin + '/teacher.html'),
    route => route.fulfill({ json: { model: { ok: 'yes', name: 'fake', why: '' } } }))
  assert.ok(await button('模型模式').isDisabled())
  await call('tasks', () => click('刷新模型状态'))
  await click('载入示例')
  const plan = corrupt()
  for (const [field, mutate] of [
    ['options', p => { p.options.output = {} }],
    ['selected 未列出的工具', p => { p.selected.unknown = '返回布尔值' }],
    ['selected', p => { p.selected.boolean = [] }],
    ['domain', p => { p.domain = [null] }],
    ['probes', p => { p.probes = [null] }],
  ]) {
    await reject(field, 'plan', analyze, plan(mutate))
    await button('S06').waitFor()
    assert.ok(await button('分析题目').isEnabled())
  }
  await configure()
  const first = await call('scan', scan)
  assert.equal(first.counts.flag, 3)
  await button('待复核 3').waitFor()
  const table = page.locator('tbody tr')
  const before = await table.allInnerTexts()
  assert.equal(before.length, 6)

  const held = corrupt()
  const s02 = r => r.rows.find(row => row.id === 'S02')
  for (const [name, inject, message, disconnected] of [
    ['hits[0] 为空', held(r => { s02(r).hits = [null] })],
    ['tool 非约定键名', held(r => { s02(r).hits[0].tool = '__proto__' })],
    ['got 类型', held(r => { s02(r).hits[0].got = true })],
    ['rows 空成员', held(r => { r.rows[0] = null })],
    ['报告编号复用', held(r => { r.token = latest }), /没有更新报告编号/],
    ['搁置输入未同步', held(r => { r.excluded = [] })],
    ['原名单不匹配', held(r => { s02(r).id = '合成新编号' })],
    ['counts 与行不符', held(r => { r.counts.flag = 0 })],
    ['非 JSON', route => route.fulfill({ contentType: 'text/html', body: '<p>bad response</p>' })],
    ['400', http(400), /注入的服务错误 400/],
    ['500', http(500), /注入的服务错误 500/],
    ['502', http(502), /注入的服务错误 502/],
    ['重算中断', breakConnection, /网络|连接/, true],
    ['重算超时', stall, /超时/, true],
  ]) {
    if (inject === stall) await timeoutOnce()
    const warning = await reject(name, 'scan', hold, inject, message, disconnected)
    assert.match(warning, /未生效|保留/)
    assert.deepEqual(await table.allInnerTexts(), before)
    assert.ok(await button('待复核 3').isVisible())
    assert.equal(await button('恢复').count(), 0)
    if (name === 'hits[0] 为空' && process.env.EDU_OUT) {
      await page.screenshot({path:process.env.EDU_OUT+'/preserved.png',fullPage:true})
    }
  }

  // A real v8.2 syntax failure supplies issue as a string. The initial report must still work.
  await click('复核 S02')
  await editor.fill(invalidPython)
  const failed = await call('repair', verify)
  assert.equal(failed.ok, false)
  const issue = failed.trace.at(-1).issue
  assert.ok(typeof issue === 'string' && issue.length > 0)
  const details = page.locator('#verification details').last()
  await details.waitFor({ state: 'attached' })
  if (!await details.evaluate(el => el.open)) await details.locator('summary').click()
  await page.locator('#verification').getByText(issue, { exact: true }).waitFor()
  console.log('合法 trace.issue 字符串与旧报告可用性通过')
  await click('返回报告')
  const retry = await call('scan', hold)
  assert.equal(retry.counts.flag, 1)
  assert.deepEqual(retry.excluded, [[0]])
  await button('待复核 1').waitFor()
  await click('复核 S02')
  await editor.fill(reference)
  assert.equal((await call('repair', verify)).ok, true)
  await page.getByText('最终差异 Diff', { exact: true }).waitFor()

  const repair = corrupt()
  for (const [name, inject, message, disconnected] of [
    ['trace 空成员', repair(r => { r.trace = [null] })],
    ['issue 空成员', repair(r => { r.trace[0].issue = [null] })],
    ['trace.valid 类型', repair(r => { r.trace[0].valid = '1' })],
    ['通过却缺少候选', repair(r => { delete r.code })],
    ['空候选', repair(r => { r.code = ' ' })],
    ['diff 类型', repair(r => { r.diff = {} })],
    ['验证中断', breakConnection, /网络|连接/, true],
    ['验证超时', stall, /超时/, true],
  ]) {
    if (inject === stall) await timeoutOnce()
    await reject(name, 'repair', verify, inject, message, disconnected)
    assert.ok((await editor.inputValue()) === reference, '验证失败不应清空手改草稿')
    assert.equal(await page.locator('#verification').count(), 0)
    assert.equal(await page.getByText('最终差异 Diff', { exact: true }).count(), 0)
    assert.ok(await button('验证手动修改').isEnabled())
  }
  assert.equal((await call('repair', verify)).ok, true)
  await page.getByText('最终差异 Diff', { exact: true }).waitFor()

  await click('返回报告')
  page.once('dialog', dialog => dialog.accept())
  await click('修改作业')
  await click('查看 / 编辑')
  await click('清除内容')
  await click('保存')
  await configure()
  const questions = corrupt()
  for (const [name, mutate] of [
    ['distribution 缺失', r => { delete r.questions[0].distribution }],
    ['distribution 计数类型', r => { r.questions[0].distribution[0][1] = '2' }],
  ]) {
    await reject(name, 'scan', scan, questions(mutate))
    await button('开始全班质检').waitFor()
    assert.equal(await table.count(), 0)
  }
  const recovered = await call('scan', scan)
  assert.equal(recovered.questions.length, 2)
  await page.getByText('输出分歧 2', { exact: true }).waitFor()
  assert.equal(blocked, 0)
  assert.equal(pageErrors, 0)
  assert.equal(consoleErrors, 0, '发现非预期控制台错误')
  console.log('四接口异常恢复通过', { cases: faults.length, calls, blocked, pageErrors, consoleErrors })
} finally {
  await browser.close()
}
