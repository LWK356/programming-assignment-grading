// Run only on the isolated build. Report identifiers never leave memory.
import { createRequire } from 'node:module'
import { createHash } from 'node:crypto'
import { readFile } from 'node:fs/promises'
import { isDeepStrictEqual as same } from 'node:util'
import assert from 'node:assert/strict'

const base = 'http://127.0.0.1:4186'
const before = process.argv.includes('--before')
const sample = await readFile(new URL('../src/teacher/teacher-demo.json',import.meta.url),'utf8')
assert.equal(createHash('sha256').update(sample.replaceAll('\r\n','\n').trim()).digest('hex'),
  '1cfffd193ed69090cd9a9abf139e8f79a1745425a28cc9575c67b543a7287863')
const { students, reference } = JSON.parse(sample)
const invalid = reference.slice(0,-3)
const longer = '# start\n'+Array.from({length:14},(_,i)=>'# '+i).join('\n')+'\n'+reference+'\n'
const spacer='# unchanged\n'.repeat(10)
const revised='# revised\n'+spacer+reference
const changed={...students,S02:'# initial\n'+spacer+students.S02,S07:reference}
let roster=students
const { chromium } = createRequire(import.meta.url)(process.env.EDU_PLAYWRIGHT || 'playwright')
const browser = await chromium.launch({headless:true,executablePath:process.env.EDU_CHROME})
const p = await browser.newPage({hasTouch:true,serviceWorkers:'block',viewport:{width:1366,height:768}})
const btn = name => p.getByRole('button',{name,exact:true})
const click = name => btn(name).click()
const editor = p.locator('textarea:visible')
const alert = p.getByRole('alert')
const verdict = p.locator('#verification')
const dir = process.env.EDU_OUT
const path = key => dir+'/'+(before?'before-':'after-')+key
const shot = name => dir && p.screenshot({path:path(name+'.png'),fullPage:true})
const counts = {tasks:0,plan:0,scan:0,repair:0}
const keys = new Set()
const checks = []
let expected, current, fixture, lastScan, errors=0, http400=0, downloads=0, realScans=0, realRepairs=0
const pass = name => { checks.push(name); console.log('OK',name) }
p.setDefaultTimeout(20000)
p.on('dialog',d=>d.accept())
p.on('pageerror',()=>errors++)
p.on('console',msg=>{
  if(msg.type()!=='error') return
  if(msg.location().url===base+'/api/new/repair' && /Failed to load resource.*400/.test(msg.text())) http400++
  else errors++
})
function unique(data) {
  assert.ok(data.token && !keys.has(data.token))
  keys.add(data.token)
  realScans++
}
await p.route('**/*',async route=>{
  const req=route.request(), u=new URL(req.url()), pending=expected
  try {
    assert.ok(u.origin===base && u.pathname!=='/favicon.ico')
    if (!u.pathname.startsWith('/api/') && req.method()==='GET') return await route.continue()
    assert.ok(pending && !pending.used && req.url()===pending.url)
    pending.used=true
    const {op,mutate,model}=pending
    counts[op]++
    const body=req.postDataJSON()
    assert.equal(req.method(),op==='tasks'?'GET':'POST')
    if(op==='plan') assert.ok(body.mode==='cpu' && !body.students)
    if(op==='scan') {
      assert.ok(body.confirmed && same(body.students,roster) && body.task.reference===reference)
      lastScan=body
    }
    if(op==='repair') {
      assert.ok(body.id===pending.id && body.token===current.token && body.mode===(model?'model':'manual'))
      assert.ok(model ? !('code' in body) : body.code===pending.code && [invalid,students.S02,reference,longer,revised].includes(body.code))
    }
    let data, status=200
    if(model) {
      assert.ok(op==='repair' && fixture)
      data=structuredClone(fixture) // protocol simulation, never send a model request
    } else {
      const res=await route.fetch({maxRedirects:0})
      try { status=res.status(); data=await res.json() } finally { await res.dispose() }
      if(op==='scan') unique(data)
      if(op==='repair') realRepairs++
    }
    if(mutate) {
      assert.equal(status,200)
      if(op==='repair') assert.ok(data.ok && data.code===reference)
      mutate(data)
    }
    await route.fulfill({json:data,status})
  } catch {
    errors++
    await route.abort().catch(()=>{})
  }
})
async function call(op,action,opts={}) {
  const url=base+(op==='tasks'?'/api/':'/api/new/')+op
  expected={op,url,...opts}
  const [res]=await Promise.all([p.waitForResponse(url),action()])
  assert.equal(res.status(),opts.status??200)
  const data=await res.json()
  await p.locator('.waiting').waitFor({state:'hidden'})
  await p.getByText('检查本机服务中…').waitFor({state:'hidden'})
  assert.ok(expected.used && !errors,'request duplication, invalid request or browser error')
  expected=undefined
  return data
}
const scan = async (action,mutate)=>{
  const data=await call('scan',action,{mutate})
  if(!mutate || before) {
    current=data
    await btn('待复核 '+data.counts.flag).waitFor()
  } else {
    await alert.waitFor()
    assert.match(await alert.innerText(),/没有更新报告编号/)
  }
  return data
}
async function configure(){
  await call('plan',()=>click('分析题目'))
  const boxes=p.locator('.config-actions input')
  assert.equal(await boxes.count(),2)
  assert.ok(await btn('开始全班质检').isDisabled())
  await boxes.first().check()
  await boxes.last().check()
}
const start=()=>click('开始全班质检')
async function load(){
  await call('tasks',()=>p.goto(base+'/teacher.html'))
  await click('载入示例')
  await configure()
  return scan(start)
}
async function hold(day){
  await click('搁置 ['+day+']')
  await p.locator('dialog select').selectOption({index:day===0?1:2})
  return scan(()=>click('搁置并重算全班'))
}
async function download(name){
  const [file]=await Promise.all([p.waitForEvent('download'),click('导出脱敏 JSON')])
  const raw=await readFile(await file.path(),'utf8')
  const {exportedAt,...out}=JSON.parse(raw)
  assert.ok(exportedAt && !/token|def |diff|reference|prompt|code|message/i.test(raw) && [...keys].every(k=>!raw.includes(k)))
  assert.ok(out.impact.written===0 && same(out.counts,current.counts) && out.rows.length===6)
  if(dir && name) await file.saveAs(path(name+'.json'))
  downloads++
  return out
}
async function verify(code=reference,opts={}) {
  if(!opts.model) await editor.fill(code)
  const result=await call('repair',()=>click(opts.model?'AI 修复并验证':'验证手动修改'),{code,id:'S02',...opts})
  if(opts.status===400) {await alert.waitFor();return result}
  if(opts.reject && !before) {
    await alert.waitFor()
    assert.match(await alert.innerText(),/数据|格式|不一致|不完整/)
    assert.equal(await verdict.count(),0)
    assert.doesNotMatch(await p.locator('body').innerText(),/通过本轮验证|通过验证的候选|最终差异 Diff/)
    assert.equal(await editor.inputValue(),code)
    assert.ok(await btn('验证手动修改').isEnabled())
  } else {
    await verdict.waitFor()
    assert.match(await verdict.innerText(),result.ok?/通过本轮验证/:/未通过验证/)
    if(result.ok) {
      await verdict.locator('.compare summary').click()
      const lines=await verdict.locator('.compare pre').last().locator('.line > span:last-child').allTextContents()
      assert.equal(lines.join('\n'),result.code.replaceAll('\r\n','\n'))
    }
  }
  return result
}
async function widths(stage) {
  for(const width of [320,360,375,390,768,821,1024,1280,1366,1440]) {
    await p.setViewportSize({width,height:812})
    assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1 &&
      (innerWidth>390 || [...document.querySelectorAll('button')].every(el=>{
        const {width:w,height:h}=el.getBoundingClientRect()
        return !w || !h || (w>=43.9 && h>=43.9)
      }))),stage+' overflow or button too small at '+width)
    if(width===375) await shot(stage+'-375')
  }
  await p.setViewportSize({width:1366,height:768})
}

async function repairs(){
  await load()
  await click('复核 S02')
  if(!before) {
    const failure=await verify(students.S02)
    assert.ok(!failure.ok && failure.trace[0].issue.length)
    await widths('failure')
    pass('真实错误候选 + 失败态十屏')
    const syntax=await verify(invalid)
    assert.ok(!syntax.ok && syntax.trace[0].valid===0 && typeof syntax.trace[0].issue==='string')
    pass('真实语法失败字符串')
  }
  fixture=await verify()
  assert.ok(fixture.ok && fixture.trace[0].valid===1)
  pass('首次成功')
  const bad=[
    ['original',r=>{r.code=students.S02}],
    ['empty-diff',r=>{r.diff=''}],
    ['over',r=>{r.trace[0].valid=2}],
    ['spaces',r=>{r.code=' \t\n'}],
    ['empty',r=>{r.code=''}],
    ['wrong-code',r=>{r.code=reference+' # change'}],
    ['indent',r=>{r.code=reference.replace('    ','\t')}],
    ['newlines',r=>{r.code=reference+'\n\n'}],
    ['null-diff',r=>{r.diff=null}],
    ['wrong-add',r=>{r.diff=r.diff.replace('> 14','> 16')}],
    ['wrong-remove',r=>{r.diff=r.diff.replace('>= 14','>= 17')}],
    ['wrong-count',r=>{r.diff=r.diff.replace('-1,2','-1,3')}],
    ['no-trace',r=>{r.trace=[]}],
    ['turn-zero',r=>{r.trace[0].turn=0}],
    ['turn-gap',r=>{r.trace[0].turn=2}],
    ['turn-duplicate',r=>{r.trace.push({...r.trace[0]})}],
    ['valid-zero',r=>{r.trace[0].valid=0}],
    ['n-zero',r=>{r.trace[0].n=0}],
    ['manual-many',r=>{r.trace[0].n=4}],
    ['final-hit',r=>{r.trace[0].issue=current.rows.find(x=>x.id==='S02').hits}],
    ['final-error',r=>{r.trace[0].issue='未能执行'}],
  ]
  for(const [name,mutate] of before ? bad.slice(0,3) : bad) {
    await verify(reference,{mutate,reject:true})
    if(['original','empty-diff','over'].includes(name)) await shot(name)
    if(!before && name==='original') {
      assert.ok(await alert.evaluate(el=>document.activeElement===el))
      await widths('conflict')
    }
    await click('返回报告')
    const out=await download(name==='original'?'echo':null)
    const row=out.rows.find(r=>r.id==='S02')
    assert.equal(row.status,'flag')
    assert.ok(before? row.verification?.ok===true : row.verification===null)
    await click('复核 S02')
    assert.equal(await editor.inputValue(),reference)
    pass((before?'复现错误放行 ':'阻断并下载复查 ')+name)
  }
  if(before) return
  await verify()
  pass('主动重验成功')
  await verify(reference,{mutate:r=>{r.code=reference.replace('\n','\r\n')+'\r\n'}})
  pass('CRLF + 末尾换行')
  await verify(reference,{mutate:r=>{r.say=null}})
  pass('可选说明为空')
  await verify(longer)
  pass('真实长候选')
  await call('tasks',()=>click('刷新模型状态'),{mutate:r=>{r.model.ok=true}})
  const model = r=>{r.trace=[{turn:1,n:4,valid:0,issue:'格式错误'},{turn:2,n:4,valid:2,issue:[]}]}
  await verify(longer,{model:true,mutate:model})
  assert.equal(await editor.inputValue(),longer)
  pass('模拟模型两轮成功，独立于手改草稿')
  for(const [name,change] of [
    ['单轮少于四份',r=>{r.trace[1].n=2}],
    ['单轮超四份',r=>{r.trace[1].n=5}],
    ['超过三轮',r=>{r.trace=[1,2,3].map(turn=>({...r.trace[0],turn})).concat({...r.trace[1],turn:4})}],
    ['可见通过后再次生成',r=>{r.trace[0]={turn:1,n:4,valid:3,issue:[]}}],
    ['原稿伪装改动',r=>{r.code=students.S02}],
    ['候选与差异冲突',r=>{r.code=reference.replace('14','17')}],
    ['候选变化无差异',r=>{r.diff=''}],
    ['未改原稿却通过',r=>{r.code=students.S02;r.diff=''}],
  ]) {
    await verify(longer,{model:true,mutate:r=>{model(r);change(r)},reject:true})
    await click('返回报告')
    assert.ok((await download()).rows.every(row=>row.verification===null))
    await click('复核 S02')
    pass('模拟模型拒绝 '+name)
  }
  await verify()
  await click('返回报告')
  const out=await download('recovered')
  assert.ok(out.rows.some(r=>r.id==='S02' && r.status==='flag' && r.verification.ok))
  pass('恢复后下载核实')
  await hold(0)
  await click('复核 S02')
  const prior=counts.repair
  for (const ok of [false,true,false,true]) {
    const result=await verify(ok?reference:students.S02)
    assert.equal(result.ok,ok)
    assert.equal(await verdict.locator('.compare').count(),Number(ok))
    assert.equal(await verdict.locator('pre[aria-label="最终差异 Diff"]').count(),Number(ok))
  }
  assert.equal(counts.repair,prior+4)
  pass('S02 失败、成功、失败、成功')
  await click('返回报告')
  await click('原测未过 1')
  await p.getByLabel('搜索提交编号').fill('S05')
  assert.equal(await p.locator('tbody tr').count(),1)
  for (const points of [0,5,10]) {
    await click(points?'模拟扣'+points+'分':'只提醒')
    const full=await download('impact-'+points)
    assert.deepEqual(full.impact.affectedIds,points?['S02']:[])
    assert.equal(full.impact.simulatedScore,100-points)
    assert.ok(full.rows.some(r=>r.id==='S02' && r.status==='flag' && r.verification.ok))
    pass('筛选后下载 '+points)
  }
}

async function history() {
  const first=await load()
  await p.setViewportSize({width:375,height:812})
  await btn('复核 S03').tap()
  await editor.fill(reference)
  await btn('返回报告').tap()
  await p.setViewportSize({width:1366,height:768})
  const a=await hold(0)
  const b=await hold(14)
  const resume=()=>btn('恢复').first().click()
  const replace=old=>r=>{r.token=old.token}
  const status=d=>d.rows.find(row=>row.id==='S03').status
  assert.equal(status(a),'clear')
  assert.equal(b.counts.flag,0)
  const table=p.locator('tbody tr'), held=p.locator('.held')
  const rows=await table.allInnerTexts(), reasons=await held.allInnerTexts()
  assert.equal(reasons.length,2)
  const snapshot=await download()
  const c=await scan(resume,replace(a))
  assert.equal(status(c),'flag')
  await shot('replay')
  if(before) {
    await click('复核 S03')
    const result=await verify(reference,{id:'S03',status:400})
    assert.match(result.error,/仅能试改有明确证据/)
    pass('复现 A → B → A 错用旧编号触发真实 400')
    return
  }
  for(const [name,old] of [['A → B → A',null],['连续重复',b],['多轮重复',first]]) {
    if(old) await scan(resume,replace(old))
    assert.deepEqual(await table.allInnerTexts(),rows)
    assert.deepEqual(await held.allInnerTexts(),reasons)
    assert.ok(await btn('待复核 0').isVisible())
    assert.equal(await alert.evaluate(el=>document.activeElement===el),true)
    assert.ok(same(await download(old?null:'preserved'),snapshot))
    pass(name+' 保留有效报告、搁置与理由')
  }
  const repairCount=counts.repair
  await call('tasks',()=>click('刷新模型状态'),{mutate:r=>{r.model.ok=true}})
  await scan(resume,replace(a))
  assert.ok(same(await download(),snapshot))
  pass('更新连接状态后防重')
  const newest=await scan(resume)
  assert.ok(![a,b,first].some(old=>old.token===newest.token))
  assert.ok(same(newest.excluded,[[14]]) && status(newest)==='flag')
  await click('复核 S03')
  assert.equal(await editor.inputValue(),reference)
  assert.equal(counts.repair,repairCount)
  assert.ok((await verify(reference,{id:'S03'})).ok)
  pass('主动重算，保留草稿并用最新报告验证')
  for(let i=0;i<5;i++) {
    const res=await p.request.post(base+'/api/new/scan',{data:lastScan,headers:{Origin:base},maxRedirects:0})
    assert.equal(res.status(),200)
    unique(await res.json())
    await res.dispose()
  }
  await verify(reference,{id:'S03',status:400})
  assert.match(await alert.innerText(),/报告已过期/)
  // Observe the browser's copy event without replacing the user's system clipboard.
  await editor.press('Control+a')
  await editor.evaluate(el=>{
    el.addEventListener('copy',event=>{
      event.preventDefault()
      el.dataset.fullCopy=String(el.value.length>0 && el.selectionStart===0 && el.selectionEnd===el.value.length)
    },{once:true})
  })
  await editor.press('Control+c')
  assert.equal(await editor.getAttribute('data-full-copy'),'true')
  assert.equal(await editor.inputValue(),reference)
  pass('过期后全选及复制事件')
  await scan(()=>click('重新质检'),replace(first))
  assert.equal(await editor.inputValue(),reference)
  assert.ok(await btn('验证手动修改').isDisabled())
  await scan(()=>click('重新质检'))
  await click('复核 S03')
  assert.equal(await editor.inputValue(),reference)
  assert.equal(await verdict.count(),0)
  assert.equal(counts.repair,repairCount+2)
  assert.ok((await verify(reference,{id:'S03'})).ok)
  pass('五次真实扫描淘汰、400、拒绝旧号、重扫重验')
  await click('返回报告')
  await click('修改作业')
  await configure()
  await scan(start,replace(a))
  assert.equal(await table.count(),0)
  await scan(start)
  await click('复核 S03')
  assert.equal(await editor.inputValue(),reference)
  assert.equal(await verdict.count(),0)
  pass('原样返回重分析仍防重')
  await click('返回报告')
  await click('修改作业')
  await p.locator('#prompt').fill('请判断借阅天数是否超过 14 天，返回布尔值。')
  await configure()
  await scan(start,replace(b))
  await scan(start)
  await click('复核 S03')
  assert.equal(await editor.inputValue(),students.S03)
  pass('更换题面仍防重且不带旧草稿')
  await click('返回报告')
  await click('修改作业')
  await click('粘贴 JSON')
  roster=changed
  await p.locator('dialog textarea').fill(JSON.stringify({...JSON.parse(sample),students:roster}))
  await click('导入')
  await configure()
  await scan(start,replace(a))
  await scan(start)
  await click('复核 S02')
  assert.equal(await editor.inputValue(),changed.S02)
  const multi=await verify(revised)
  assert.ok(multi.ok && multi.diff.match(/^@@ /gm)?.length===2)
  pass('名单变化后拒旧号，真实多段差异')
  assert.ok(await p.evaluate(()=>!localStorage.length && !sessionStorage.length))
  pass('未写入浏览器存储')
}
try {
  if(!process.argv.includes('--history')) await repairs()
  if(!process.argv.includes('--repair')) await history()
  assert.equal(http400,process.argv.includes('--repair')?0:1)
  assert.equal(errors,0)
  console.log({cases:checks.length,before,counts,realScans,realRepairs,http400,downloads,errors})
} finally {
  await browser.close()
}
