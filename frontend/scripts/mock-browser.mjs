// Isolated auxiliary check. Uses the older HTTP simulator, never the CPU acceptance workflow.
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import { spawn } from 'node:child_process'
import { createServer } from 'vite'
import { setTimeout as delay } from 'node:timers/promises'

const { chromium } = createRequire(import.meta.url)(process.env.EDU_PLAYWRIGHT || 'playwright')
if (!process.argv[2]) throw Error('请提供接口包.zip 路径')
const mock = spawn('python', ['-I','-B','-X','utf8','-u','scripts/mock.py',process.argv[2],'--port','6007'], {
  windowsHide:true, stdio:'inherit',
})
let browser, vite
try {
  await delay(1200)
  assert.equal(mock.exitCode,null)
  vite = await createServer({ mode:'mock', server:{port:5174,strictPort:true,host:'127.0.0.1'},cacheDir:'node_modules/.vite-edu-mock' })
  await vite.listen()
  browser = await chromium.launch({executablePath:process.env.EDU_CHROME, headless:true})
  const p = await browser.newPage()
  const errors = []
  let calls=0
  p.setDefaultTimeout(10000)
  p.on('pageerror', e => errors.push(e.message))
  p.on('request', r => { if(r.url().includes('/repair')) calls++ })
  const btn = name => p.getByRole('button',{name,exact:true})
  const click = name => btn(name).click()
  const idle = async () => p.locator('.waiting').waitFor({state:'hidden'})
  async function start(query) {
    await p.goto('http://127.0.0.1:5174/teacher.html?' + query)
    await click('粘贴 JSON')
    // Only structural input for the old mock, which always returns its own fixed four rows.
    const source='def f(a, b):\n    return b'
    await p.locator('dialog textarea').fill(JSON.stringify({
      function:'f',prompt:'验证旧版客户端的异常反馈',reference:source,
      tests:[{args:[[1],2],expected:2}],students:{DEMO:source},
    }))
    await click('导入')
    await click('模型模式')
    await click('分析题目')
    await idle()
  }
  async function scan() {
    const checks = p.locator('.config-actions input')
    await checks.first().check(); await checks.last().check()
    await click('开始全班质检'); await idle()
  }
  for (const [query, error] of [['mock=error',/用例格式/],['mock=down',/SGLang 无响应/]]) {
    await start(query)
    assert.match(await p.getByRole('alert').innerText(),error)
    assert.equal(await p.locator('#prompt').inputValue(),'验证旧版客户端的异常反馈')
  }
  await start('mock=slow&step=repair'); await scan()
  await click('复核 A01')
  await click('AI 修复并验证')
  await p.getByText('已等待 1 秒').waitFor()
  assert.equal(await p.locator('main').evaluate(el=>el.closest('[inert]') !== null),true)
  assert.ok(await p.locator('button').filter({hasText:'AI 修复并验证'}).isDisabled())
  assert.equal(await p.locator('#verification').count(),0)
  await idle()
  await p.getByText('通过本轮验证').waitFor()
  await p.getByText('模型解释（未核实）').waitFor()
  assert.equal(await p.locator('.round').count(),2)
  await click('返回报告')
  await click('复核 A02'); await click('AI 修复并验证'); await idle()
  await p.getByText('未通过验证').waitFor()
  assert.equal(await p.locator('.round').count(),3)
  assert.equal(await p.locator('#verification .code-view').count(),0)
  await start('mock=expired'); await scan()
  await click('复核 A01'); await click('AI 修复并验证')
  await btn('重新质检').waitFor()
  assert.match(await p.getByRole('alert').innerText(),/报告已过期/)
  await click('重新质检'); await idle()
  await click('复核 A01'); await click('AI 修复并验证'); await idle()
  await p.getByText('通过本轮验证').waitFor()
  assert.equal(calls,4)
  assert.deepEqual(errors,[])
  console.log('Mock-only browser checks passed: error, down, slow, repair success/failure, expired')
} finally {
  await browser?.close()
  await vite?.close()
  if (mock.exitCode===null) mock.kill()
}
