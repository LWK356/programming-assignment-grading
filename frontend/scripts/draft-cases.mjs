// Uses five genuine scans to evict a snapshot. Run on the isolated test instance only.
import { createRequire } from 'node:module'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { createHash } from 'node:crypto'

const raw = await readFile(new URL('../src/teacher/teacher-demo.json', import.meta.url), 'utf8')
assert.equal(createHash('sha256').update(raw.replaceAll('\r\n','\n').trim()).digest('hex'),
  '1cfffd193ed69090cd9a9abf139e8f79a1745425a28cc9575c67b543a7287863')
const { students, reference } = JSON.parse(raw)
const origin = 'http://127.0.0.1:4186'
const { chromium } = createRequire(import.meta.url)(process.env.EDU_PLAYWRIGHT || 'playwright')
const browser = await chromium.launch({ executablePath:process.env.EDU_CHROME, headless:true })
const p = await browser.newPage({ viewport:{width:1366,height:768} })
p.setDefaultTimeout(20000)
const btn = name => p.getByRole('button',{name,exact:true})
const click = name => btn(name).click()
const editor = p.locator('textarea:visible')
const verify = '验证手动修改'
const custom = reference.replace('days > 14','14 < days')
let latest, snapshot, calls = 0, sent = 0, errors = 0
const seen = new Set()
p.on('dialog', d => d.accept())
p.on('pageerror', () => errors++)
p.on('console', m => {
  if (m.type()==='error' && !(m.location().url.endsWith('/repair') && m.text().includes('400'))) errors++
})
p.on('request', r => {
  if (new URL(r.url()).origin !== origin) errors++
  if (r.url().endsWith('/repair')) calls++
})
async function post(op, name, status=200) {
  const [res] = await Promise.all([p.waitForResponse(r=>r.url()===origin+'/api/new/'+op),click(name)])
  assert.equal(res.status(),status)
  const body = res.request().postDataJSON(), out = await res.json()
  await p.locator('.waiting').waitFor({state:'hidden'})
  if (op==='scan') {
    assert.ok(out.token && !seen.has(out.token))
    latest=out.token; seen.add(latest); snapshot=body
    assert.ok(out.rows.find(r=>r.id==='S02').status==='flag')
  } else {
    sent++
    assert.ok(body.token===latest && body.id==='S02' && body.code===await editor.inputValue())
    assert.equal(calls,sent)
  }
  return out
}
async function scan() {
  await click('分析题目')
  const checks=p.locator('.config-actions input')
  await checks.first().check(); await checks.last().check()
  await post('scan','开始全班质检')
}
async function expectDraft(draft) {
  assert.equal(await editor.inputValue(),draft)
  assert.equal(calls,sent)
}
try {
  await p.goto(origin+'/teacher.html'); await click('载入示例'); await scan()
  await click('复核 S02')
  for (const ok of [false,true,false,true]) {
    const code=ok ? reference : students.S02
    await editor.fill(code)
    const out=await post('repair',verify)
    assert.equal(out.ok,ok)
    assert.equal(await p.getByText('最终差异 Diff',{exact:true}).count(),Number(ok))
    if (!ok) assert.equal(await p.locator('#verification .code-view').count(),0)
    await expectDraft(code)
    assert.equal(snapshot.students.S02,students.S02)
  }
  console.log('S02 false / true / false / true, no stale candidate')
  await editor.fill(custom)
  await click('返回报告'); await click('复核 S03')
  await expectDraft(students.S03); await editor.fill(students.S04)
  await click('返回报告'); await click('复核 S02'); await expectDraft(custom)
  for(let i=0;i<5;i++) {
    const r=await p.request.post(origin+'/api/new/scan',{data:snapshot,headers:{Origin:origin}})
    assert.equal(r.status(),200)
    const {token}=await r.json()
    assert.ok(token && !seen.has(token)); seen.add(token)
    await r.dispose()
  }
  const result=await post('repair',verify,400)
  assert.match(result.error,/报告已过期/)
  await expectDraft(custom)
  assert.ok(await btn(verify).isDisabled())
  assert.equal(await p.locator('#verification').count(),0)
  if(process.env.EDU_OUT) await p.screenshot({path:process.env.EDU_OUT+'/expired.png',fullPage:true})
  await editor.focus()
  await editor.press('Control+a')
  assert.equal(await editor.evaluate(el=>el.selectionEnd-el.selectionStart), custom.length)
  await click('返回报告')
  assert.match(await p.getByRole('alert').innerText(),/报告已过期/)
  await click('复核 S02'); await expectDraft(custom)
  const original=snapshot
  await post('scan','重新质检')
  assert.deepEqual(snapshot,original)
  await click('复核 S02'); await expectDraft(custom)
  assert.equal(await p.locator('#verification').count(),0)
  assert.equal((await post('repair',verify)).ok,true)
  await click('返回报告'); await btn('待复核 3').waitFor()
  await click('复核 S03'); await expectDraft(students.S04)
  await click('恢复学生原稿'); await expectDraft(students.S03)
  console.log('5 genuine scans, expired 400, text selection, return, rescan, new verification, isolated drafts passed')
  await click('返回报告'); await click('修改作业'); await click('高级设置'); await click('保存'); await scan()
  await click('复核 S02'); await expectDraft(custom)
  await click('返回报告'); await click('修改作业')
  await click('S02'); await click('编辑这份代码')
  await p.locator('dialog textarea').fill(students.S04); await click('保存')
  await scan(); await click('复核 S02'); await expectDraft(students.S04)
  await editor.fill(custom); await click('返回报告'); await click('修改作业')
  await p.getByLabel('题目名称').fill('合成练习乙')
  await scan(); await click('复核 S02'); await expectDraft(students.S04)
  assert.equal(await p.evaluate(()=>localStorage.length+sessionStorage.length),0)
  assert.equal(errors,0)
  console.log('same task retained, source change reset, new task reset, storage empty, repair requests',calls)
} finally { await browser.close() }
