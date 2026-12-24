// Run only against the isolated Vite preview with its own CPU backend.
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
import { readFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { isDeepStrictEqual as equal } from 'node:util'

const origin = 'http://127.0.0.1:4186'
const sample = await readFile(new URL('../src/teacher/teacher-demo.json', import.meta.url), 'utf8')
assert.equal(createHash('sha256').update(sample.replaceAll('\r\n', '\n').trim()).digest('hex'),
  '1cfffd193ed69090cd9a9abf139e8f79a1745425a28cc9575c67b543a7287863', '题包已变更，请重新核实来源')
const { students, ...task } = JSON.parse(sample)
const expected = { ...students }
const { chromium } = createRequire(import.meta.url)(process.env.EDU_PLAYWRIGHT || 'playwright')
const browser = await chromium.launch({ executablePath: process.env.EDU_CHROME, headless: true })
const page = await browser.newPage({ serviceWorkers: 'block' })
page.setDefaultTimeout(15000)
const button = name => page.getByRole('button', { name, exact: true })
const click = name => button(name).click()
const editor = page.locator('dialog textarea')
const identifier = page.locator('dialog input')
const alert = page.getByRole('alert')
const title = page.getByLabel('题目名称')
const rubric = page.locator('#rubric')
const first = page.getByLabel('用例 1 输入', { exact: true })
const badId = /编号|重复|文件名|空白|空格|冲突|不可见|零宽/
const marker = '保留我的手动输入'
let stage = '进入隔离预览', allow = 'tasks', errors = 0, blocked = 0, rejected = 0
const path = op => origin + (op === 'tasks' ? '/api/tasks' : '/api/new/' + op)
const calls = []
page.on('pageerror', () => errors++)
page.on('console', event => { if (event.type() === 'error') errors++ })
page.on('dialog', dialog => dialog.accept())

// Inspect requests before execution as well as the real response's originating request.
// Never include a raw request body, code or report identifier in assertion output.
await page.route('**/*', async route => {
  const r = route.request()
  const url = new URL(r.url())
  if (url.origin === origin && r.method() === 'GET' && !url.pathname.startsWith('/api/')) return route.continue()
  if (allow && r.url() === path(allow) && r.method() === (allow === 'tasks' ? 'GET' : 'POST')) {
    const body = allow === 'tasks' ? null : r.postDataJSON()
    if (allow === 'tasks' || (allow === 'plan' && equal(body, { task, mode: 'cpu' })) ||
        (allow === 'scan' && equal(body, {
          task, students: expected, tools: ['output', 'boolean'], confirmed: true, probes: [], exclude: [],
        }))) {
      calls.push(allow)
      allow = ''
      return route.continue()
    }
  }
  blocked++
  return route.abort()
})

async function pick(label, files) {
  const chooser = page.waitForEvent('filechooser')
  await click(label)
  await (await chooser).setFiles(files)
}
const py = names => names.map((id, i) => ({
  name: id + '.py', mimeType: 'text/plain', buffer: Buffer.from(i ? students.S03 : students.S02),
}))
async function drop(names) {
  const dataTransfer = await page.evaluateHandle(files => {
    const data = new DataTransfer()
    for (const { name, text } of files) data.items.add(new File([text], name, { type: 'text/plain' }))
    return data
  }, py(names).map(({ name, buffer }) => ({ name, text: buffer.toString() })))
  try {
    await page.locator('.drop').dispatchEvent('dragover', { dataTransfer })
    await page.locator('.drop').dispatchEvent('drop', { dataTransfer })
  } finally { await dataTransfer.dispose() }
}
async function reject(pattern = badId) {
  await alert.waitFor({ timeout: 3500 })
  assert.ok(pattern.test(await alert.innerText()))
  rejected++
}
async function verifyRoster(roster) {
  const ids = Object.keys(roster)
  assert.ok(equal(await page.locator('.ids button').allTextContents(), ids))
  assert.equal(await page.locator('.roster .count').textContent(), String(ids.length))
  for (const id of ids) {
    await click(id)
    await click('编辑这份代码')
    assert.ok(await identifier.inputValue() === id && !(await identifier.isEditable()))
    assert.ok(await editor.inputValue() === roster[id])
    await click('取消')
  }
}
async function unchanged() {
  assert.ok(await title.inputValue() === marker)
  assert.ok(await rubric.inputValue() === task.rubric + marker)
  assert.ok(await page.locator('#prompt').inputValue() === task.prompt)
  assert.ok(await page.getByLabel('Python 函数名').inputValue() === task.function)
  assert.ok(await first.inputValue() === '[ 3 ]')
  assert.ok(equal(await page.locator('.ids button').allTextContents(), Object.keys(expected)))
  await click('查看 / 编辑')
  assert.ok(await editor.inputValue() === task.reference)
  await click('取消')
}
async function paste(raw) {
  await click('粘贴 JSON')
  await editor.fill(raw)
  await click('导入')
}
async function saveEdit(id, source) {
  await click(id)
  await click('编辑这份代码')
  assert.ok(await editor.inputValue() === expected[id])
  await editor.fill(source)
  await click('保存')
  expected[id] = source
  await verifyRoster(expected)
}
async function post(op, label) {
  allow = op
  const result = page.waitForResponse(r => r.url() === path(op) && r.request().method() === 'POST')
  await click(label)
  const response = await result
  assert.equal(response.status(), 200)
  await response.finished()
  await page.locator('.waiting').waitFor({ state: 'hidden' })
  return response
}

try {
  await page.goto(origin + '/teacher.html')
  await button('载入示例').waitFor()
  await button('刷新模型状态').waitFor()
  await page.getByText('检查本机服务中…').waitFor({ state: 'hidden' })
  stage = '空名单拖放失败与恢复'
  for (const names of [['S02', 'S02'], [' S02 '], ['S02', 'Ｓ０２']]) {
    await title.fill(marker)
    await drop(names)
    await reject()
    assert.ok(await title.inputValue() === marker && await button('批量选择文件').isVisible())
    await title.fill('')
  }
  await drop(['S02', '匿名甲'])
  await button('匿名甲').waitFor()
  await verifyRoster({ S02: students.S02, 匿名甲: students.S03 })

  stage = '正常单个 S02 与完整六份文件'
  await paste(JSON.stringify({ ...task, students: { S02: students.S02 } }))
  await verifyRoster({ S02: students.S02 })
  const json = raw => ({ name: 'exercise.json', mimeType: 'application/json', buffer: Buffer.from(raw) })
  await pick('导入题包', json(sample))
  await button('S06').waitFor()
  await verifyRoster(expected)
  await title.fill(marker)
  await rubric.fill(task.rubric + marker)
  await first.fill('[ 3 ]')

  // Build raw keys, since constructing a JS object would discard duplicates.
  const cases = [
    ['完全重复', '"S02"', '"S02"'],
    ['转义后重复', '"S02"', '"S\\u0030\\u0032"'],
    ['单独空白', '" S02 "'],
    ['成对空白', '"S02"', '" S02 "'],
    ['结尾全角空格', '"S02\\u3000"'],
    ['零宽字符', '"S0\\u200b2"'],
    ['全角兼容冲突', '"S02"', '"Ｓ０２"'],
  ]
  for (const [label, ...keys] of cases) {
    const entries = keys.map((key, i) => key + ':' + JSON.stringify(i ? students.S03 : students.S02))
    const suffix = ',"students":{' + entries.join(',') + '}}'
    const raw = JSON.stringify(task).slice(0, -1) + suffix
    stage = '文件导入 ' + label
    await pick('导入题包', json(raw))
    await reject()
    await unchanged()
    stage = '粘贴题包 ' + label
    const pasted = label === '成对空白' ? raw : '{"task":' + JSON.stringify(task) + suffix
    await paste(pasted)
    await reject()
    assert.ok(await editor.inputValue() === pasted)
    if (label === '成对空白' && process.env.EDU_OUT) {
      await page.screenshot({path:process.env.EDU_OUT+'/id-conflict.png'})
    }
    await click('取消')
    await unchanged()
  }
  await verifyRoster(expected)
  console.log('JSON file and paste rejected', cases.length * 2, 'invalid packages, retained all drafts')

  stage = '错误嵌套、双名单和无效原测'
  for (const data of [
    { task: { ...task, students } },
    { task: { ...task, students }, students: { S02: students.S03 } },
    { ...task, tests: [{args:[],expected:0}], students },
    { ...task, reserve: [task.tests[0]], students },
  ]) {
    await paste(JSON.stringify(data))
    await reject(/同级|位置参数|输入重复/)
    await click('取消'); await unchanged()
  }
  stage = '重新批量导入同名或近似文件'
  for (const names of [['S02', 'S02'], [' S02 '], ['S02', ' S02 '], ['S02', 'Ｓ０２'], ['S0\u200b2']]) {
    await pick('重新批量导入', py(names))
    await reject()
    await unchanged()
  }
  await verifyRoster(expected)
  stage = '手动添加已有编号和歧义编号'
  for (const id of ['S02', ' S02 ', 'Ｓ０２', 'S0\u200b2']) {
    await click('粘贴代码')
    await identifier.fill(id)
    await editor.fill(students.S03)
    await click('保存')
    await reject(id === 'S02' ? /编号重复/ : badId)
    assert.ok(await identifier.inputValue() === id && await editor.inputValue() === students.S03)
    await click('取消')
    await unchanged()
  }
  stage = '中文编号和逐份编辑比对'
  await click('粘贴代码')
  await identifier.fill('匿名乙')
  await editor.fill(students.S03)
  await click('保存')
  expected['匿名乙'] = students.S03
  await verifyRoster(expected)
  await saveEdit('匿名乙', students.S04)
  await saveEdit('S02', task.reference)
  await unchanged()
  console.log('Drag, batch, manual and edit checks passed, total rejected', rejected)

  stage = '核查最新七份编号与真实 CPU 扫描正文'
  await title.fill(task.title)
  await rubric.fill(task.rubric)
  await first.fill('[3]')
  await post('plan', '分析题目')
  const checks = page.locator('.config-actions input')
  await checks.first().check()
  await checks.last().check()
  const result = await post('scan', '开始全班质检')
  assert.ok(equal(result.request().postDataJSON().students, expected))
  const report = await result.json()
  assert.ok(equal(report.rows.map(row => row.id).sort(), Object.keys(expected).sort()))
  assert.ok(report.rows.some(row => row.id === 'S02' && row.status === 'clear'))
  assert.ok(report.rows.some(row => row.id === '匿名乙' && row.status === 'flag'))
  await button('复核 S02').waitFor()
  assert.deepEqual(calls, ['tasks', 'plan', 'scan'])
  assert.equal(blocked + errors, 0)
  console.log('CPU scan matched all seven IDs and exact sources, no unexpected requests or errors')
} catch (err) {
  throw new Error(stage + ' 失败，' + err.name + '。已拦截请求 ' + blocked + '，浏览器错误 ' + errors)
} finally {
  await browser.close()
}
