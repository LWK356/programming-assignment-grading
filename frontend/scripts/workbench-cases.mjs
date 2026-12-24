// Browser regression for layout, keyboard interaction, scope, re-scans and redaction.
// Only reviewed synthetic examples, only against the local isolated 8.2 instance.
import { createRequire } from 'node:module'
import { createHash } from 'node:crypto'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { setTimeout as delay } from 'node:timers/promises'

const sample = await readFile(new URL('../src/teacher/teacher-demo.json', import.meta.url), 'utf8')
assert.equal(createHash('sha256').update(sample.replaceAll('\r\n','\n').trim()).digest('hex'),
  '1cfffd193ed69090cd9a9abf139e8f79a1745425a28cc9575c67b543a7287863')
const demo = JSON.parse(sample)
const base = 'http://127.0.0.1:4186'
const { chromium } = createRequire(import.meta.url)(process.env.EDU_PLAYWRIGHT || 'playwright')
const browser = await chromium.launch({ executablePath:process.env.EDU_CHROME, headless:true })
const p = await browser.newPage({ serviceWorkers:'block' })
const widths = [320,360,375,390,768,821,1024,1280,1366,1440]
const size = width => p.setViewportSize({ width, height:width===1366 ? 768 : 812 })
const btn = name => p.getByRole('button',{name,exact:true})
const click = name => btn(name).click()
const byText = name => p.getByText(name,{exact:true}).first().waitFor()
const focused = loc => loc.evaluate(el=>document.activeElement===el)
const y = sel => p.locator(sel).first().evaluate(el=>Math.round(el.getBoundingClientRect().top+scrollY))
const shot = name => process.env.EDU_OUT && p.screenshot({path:process.env.EDU_OUT+'/'+name+'.png',fullPage:true})
const errors = [], calls = [], seen = new Set()
let original, latest, downloads=0
p.setDefaultTimeout(20000)
p.on('pageerror', e=>errors.push(e.name))
p.on('console', m=>{if(m.type()==='error') errors.push(m.type())})
p.on('dialog', d=>d.accept())
await p.route('**/*', async route=>{
  const req=route.request(), url=new URL(req.url())
  if (url.origin!==base || url.pathname==='/favicon.ico') {errors.push('unexpected resource');return route.abort()}
  if (url.pathname.startsWith('/api/')) {
    if(!/^\/api\/(tasks|new\/(plan|scan|repair))$/.test(url.pathname)) {
      errors.push('unexpected endpoint'); return route.abort()
    }
    calls.push(url.pathname.split('/').at(-1))
    if(url.pathname.endsWith('/repair')) await delay(1500)
  }
  await route.continue()
})
async function layout(stage) {
  for(const width of widths) {
    await size(width)
    const result=await p.evaluate(()=>{
      const small=[...document.querySelectorAll('button')].filter(el=>{
        const rect=el.getBoundingClientRect()
        return rect.width && rect.height && (rect.height<43.9 || rect.width<43.9)
      })
      return { overflow:document.documentElement.scrollWidth-innerWidth, small:small.map(el=>el.textContent.slice(0,10)) }
    })
    assert.ok(result.overflow<=1,stage+' overflow '+width+' '+result.overflow)
    if (width<=390) assert.deepEqual(result.small,[],stage+' tap targets '+width+' '+result.small.join('/'))
    if (stage==='report' && width===375) {
      const positions=await Promise.all(['td .evidence','.group-list','.policy','#redaction'].map(y))
      console.log('375 y coordinates',positions)
      assert.ok(positions[0]<812)
      assert.deepEqual(positions,positions.slice().sort((a,b)=>a-b))
      await shot('phone-report')
    }
    if (stage==='report' && width===821) await shot('tablet-report')
    if (stage==='success' && width===1366) {
      const top=await y('#verification .code-view')
      console.log('desktop Diff y',top)
      assert.ok(top<500)
      await shot('desktop-diff')
    }
  }
  console.log(stage,'10 widths pass')
  await size(1366)
}
async function paste(data) {
  await click('粘贴 JSON'); await p.locator('dialog textarea').fill(JSON.stringify(data)); await click('导入')
  assert.equal(await p.locator('dialog').count(),0)
}
async function post(op,action) {
  const [res]=await Promise.all([p.waitForResponse(r=>r.url()===base+'/api/new/'+op),action()])
  assert.equal(res.status(),200,op)
  const input=res.request().postDataJSON(), out=await res.json()
  await p.locator('.waiting').waitFor({state:'hidden'})
  if(op==='plan') assert.ok(input.mode==='cpu' && !input.students && !input.task.students)
  if(op==='repair') assert.ok(input.token===latest)
  if(op==='scan') {
    assert.ok(out.token && !seen.has(out.token))
    seen.add(out.token); latest=out.token
    assert.equal(input.confirmed,true)
    assert.deepEqual(out.excluded,input.exclude)
    await byText('本机后端 · CPU 规则规划')
  }
  return {input,out}
}
const checks=p.locator('.config-actions input')
const start='开始全班质检'
async function plan() {
  await post('plan',()=>click('分析题目'))
  assert.ok(await btn(start).isDisabled())
  await checks.last().check()
  assert.ok(await btn(start).isDisabled())
  await checks.first().check()
  assert.ok(await btn(start).isEnabled())
}
async function invalid(pattern) {
  assert.match(await p.getByRole('alert').innerText(),pattern)
  assert.ok(await btn(start).isDisabled() && !await checks.first().isChecked())
  assert.ok(await checks.last().isChecked())
}
async function scan(action,exclude,counts) {
  const {input,out}=await post('scan',action)
  if (!original) original=input
  assert.deepEqual(input,{...original,exclude})
  assert.deepEqual(['clear','flag','old','skip'].map(k=>out.counts[k]),counts)
  assert.equal(await p.locator('.summary strong').innerText(),String(out.counts.flag))
  console.log('scan',JSON.stringify(exclude),counts.join('/'))
}
async function hold(n) {
  await click('搁置 ['+n+']')
  assert.ok(await btn('搁置并重算全班').isDisabled())
  await p.locator('dialog select').selectOption({index:1})
  await click('搁置并重算全班')
}
async function note(action,delta,ids) {
  const msg=await p.locator('.range-change').innerText()
  for (const text of [action,delta,'原始代码未改变',...ids]) assert.ok(msg.includes(text))
}
async function download() {
  const [file]=await Promise.all([p.waitForEvent('download'),click('导出脱敏 JSON')])
  const raw=await readFile(await file.path(),'utf8')
  assert.ok(!/token|reference|reserve|holdout|def |is_overdue|diff|code|reason"|message|prompt|原始姓名|真实草稿/i.test(raw))
  assert.ok(!raw.includes(latest))
  const out=JSON.parse(raw)
  assert.equal(out.impact.written,0)
  downloads++
  return {out,raw,file}
}

try {
  await p.goto(base+'/teacher.html'); await btn('载入示例').waitFor()
  await p.getByText('检查本机服务中…').waitFor({state:'hidden'})
  await layout('empty')
  await click('载入示例')
  await layout('import')
  await plan(); await layout('plan')
  const max=p.getByLabel('最大值')
  await max.fill('14'); await invalid(/第 2 条原测输入为 15，超出当前最大值 14/)
  await shot('invalid-maximum')
  await max.fill('15.5'); await invalid(/整数/)
  await max.fill('-1'); await invalid(/上下界/)
  await max.fill('31'); await checks.first().check()
  await click('添加输入')
  const probe=p.getByLabel('候选补测 1')
  await probe.fill('[32]'); await invalid(/候选补测.*32.*31/)
  await probe.fill('[14,1]'); await invalid(/参数数量/)
  await probe.fill('["14"]'); await invalid(/整数/)
  await probe.fill('[14]'); await checks.first().check()
  await click('删除补测'); assert.ok(await btn(start).isDisabled())
  await click('编辑完整范围 JSON')
  const area=p.locator('textarea:visible')
  await area.fill('[{"type":"string"}]'); await invalid(/不支持/)
  await area.fill('[]'); await invalid(/数量/)
  await area.fill(JSON.stringify(demo.domain)); await click('应用范围')
  assert.equal(calls.filter(k=>k==='scan').length,0)
  await checks.first().check()
  await scan(()=>click(start),[],[1,3,1,1])
  assert.deepEqual(original.tools,['output','boolean']); assert.deepEqual(original.probes,[])
  assert.deepEqual(original.task.domain,demo.domain)
  await layout('report')
  await size(375)
  await p.locator('a[href="#checks"]').focus(); await p.keyboard.press('Enter')
  await p.waitForFunction(()=>document.activeElement?.id==='checks')
  const firstHold=btn('搁置 [0]')
  await firstHold.focus(); await p.keyboard.press('Enter')
  assert.ok(await focused(p.locator('dialog select')))
  await p.keyboard.press('Tab'); assert.ok(await focused(btn('取消')))
  await p.keyboard.press('Escape'); await p.locator('dialog').waitFor({state:'detached'})
  assert.ok(await focused(firstHold),'dialog should return focus')
  await scan(()=>hold(0),[[0]],[3,1,1,1])
  await note('搁置输入 [0]','3 → 1',['S03','S04'])
  await scan(()=>click('恢复'),[],[1,3,1,1])
  await note('恢复输入 [0]','1 → 3',['S03','S04'])
  await scan(()=>hold(0),[[0]],[3,1,1,1])
  await scan(()=>hold(14),[[0],[14]],[4,0,1,1])
  await note('搁置输入 [14]','1 → 0',['S02'])
  await scan(()=>btn('恢复').first().click(),[[14]],[2,2,1,1])
  await note('恢复输入 [0]','0 → 2',['S03','S04'])
  await scan(()=>click('全部恢复'),[],[1,3,1,1])
  await scan(()=>hold(0),[[0]],[3,1,1,1])
  await click('复核 S02')
  await layout('review')
  await size(360)
  await area.fill(demo.reference)
  const repair=await post('repair',async()=>{
    await click('验证手动修改')
    await byText('已等待 1 秒')
    assert.equal(await p.locator('#verification').count(),0)
    assert.ok(await btn('验证手动修改').isDisabled())
    assert.ok(await p.locator('main').evaluate(el=>!!el.closest('[inert]')))
    await p.keyboard.press('Enter')
  })
  assert.ok(repair.out.ok && calls.filter(k=>k==='repair').length===1)
  await p.waitForFunction(()=>document.activeElement?.id==='verification')
  assert.equal(await p.locator('.code-view:visible').count(),1)
  await layout('success')
  await p.locator('.compare summary').press('Enter')
  assert.equal(await p.locator('.compare .code-view:visible').count(),2)
  await shot('compare')
  await click('返回报告')
  await p.waitForFunction(()=>document.activeElement?.getAttribute('aria-label')==='复核 S02')
  await click('原测未过 1')
  await p.getByLabel('搜索提交编号').fill('S05')
  assert.equal(await p.locator('tbody tr').count(),1)
  for (const penalty of [0,5,10]) {
    await click(penalty ? '模拟扣'+penalty+'分' : '只提醒')
    const {out}=await download()
    assert.deepEqual(out.impact.affectedIds,penalty?['S02']:[])
    assert.equal(out.impact.changed,penalty?1:0)
    assert.equal(out.impact.simulatedScore,100-penalty)
    assert.equal(out.rows.length,6)
    const row=out.rows.find(r=>r.id==='S02')
    assert.ok(row.status==='flag' && row.verification.ok)
    assert.deepEqual(row.hits[0].args,[14])
  }
  console.log('keyboard, delay guard, expanded comparison and 3 full-class exports passed')

  // Neither the demo-like IDs nor short custom labels should leak into a custom export.
  const reference='def over_limit(n):\n    return n > 8'
  const wrong='def over_limit(n):\n    return n >= 8'
  const other={function:'over_limit',title:'合成小组甲',prompt:'整数超过 8 返回真，其他情况返回假。',rubric:'返回布尔值',
    domain:[{type:'int',min:1,max:40}],reference,tests:[{args:[2],expected:false},{args:[9],expected:true}],
    students:{Z987:wrong,'练习甲':reference,S02:reference}}
  await click('修改作业'); await paste(other)
  await plan()
  const custom=await post('scan',()=>click(start))
  assert.deepEqual(custom.out.counts,{clear:2,flag:1,old:0,skip:0})
  assert.deepEqual(custom.input.exclude,[])
  await click('模拟扣5分')
  const file=await download()
  assert.ok(!/Z987|练习甲|S02|合成小组甲|over_limit/.test(file.raw))
  assert.ok(file.out.rows.every(r=>/^匿名-\d+$/.test(r.id)))
  const flag=file.out.rows.find(r=>r.status==='flag')
  assert.deepEqual(file.out.impact.affectedIds,[flag.id])
  assert.match(flag.hits[0].args,/^输入组-/)
  if(process.env.EDU_OUT) await file.file.saveAs(process.env.EDU_OUT+'/custom.json')
  await click('修改作业'); await click('Z987'); await click('编辑这份代码')
  await p.locator('dialog textarea').fill(reference); await click('保存'); await plan()
  const clear=await post('scan',()=>click(start))
  assert.deepEqual(clear.out.counts,{clear:3,flag:0,old:0,skip:0})
  await p.getByText(/有限测试无法覆盖所有情况/).waitFor()
  console.log('new function, custom IDs, all clear passed')
  // Free numeric/text outputs and group consistency across rows.
  const numberCase={function:'mark',title:'合成分组',prompt:'返回输入值。',tests:[{args:[28371],expected:28371}],
    domain:[{type:'int',min:28370,max:28372}],reference:'def mark(n):\n    return n',
    students:{Z987:'def mark(n):\n    return 8732',S02:'def mark(n):\n    return "合成输出甲"'}}
  await click('修改作业'); await paste(numberCase); await plan()
  const num=await post('scan',()=>click(start))
  assert.equal(num.out.counts.old,2)
  const hidden=await download()
  assert.ok(!/Z987|S02|合成输出甲|2837[012]|8732/.test(hidden.raw.replace(hidden.out.exportedAt,'')))
  for(const row of hidden.out.rows) {
    assert.ok(row.hits.length)
    assert.ok(row.hits.every(h=>h.want==='已隐藏' && h.got==='已隐藏'))
  }
  assert.equal(hidden.out.rows[0].hits[0].args,hidden.out.rows[1].hits[0].args)

  await click('修改作业')
  const pair='def pair_length(text, items):\n    return len(text) + len(items)'
  await paste({function:'pair_length',prompt:'给定字符串和数字列表，返回长度之和。',
    tests:[{args:['ab',[1,2]],expected:4}],reference:pair,
    domain:[{type:'str',minLen:0,maxLen:5,alphabet:'ab'},{type:'int[]',min:0,max:5,minLen:0,maxLen:5}],
    students:{A:pair+'\n# '+'x'.repeat(170)}})
  await size(320)
  const pre=p.locator('.roster pre')
  assert.ok(await pre.evaluate(el=>el.scrollWidth<=el.clientWidth+1))
  await click('取消换行')
  assert.ok(await pre.evaluate(el=>el.scrollWidth>el.clientWidth))
  await pre.focus(); await p.keyboard.press('End')
  assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1))
  await click('自动换行'); await size(1366); await plan()
  const maxLen=p.getByLabel('最长长度')
  await maxLen.first().fill('1'); await invalid(/长度为 2/)
  await maxLen.first().fill('5'); await maxLen.last().fill('1025'); await invalid(/1024/)
  await maxLen.last().fill('5'); await max.fill('1'); await invalid(/超出当前最大值 1/)
  await max.fill('5'); await click('添加输入')
  await probe.fill('["c",[1,2]]'); await invalid(/字符表/)
  await probe.fill('["a",[1,6]]'); await invalid(/最大值 5/)
  await probe.fill('["a",[1,2]]'); await checks.first().check()
  assert.ok(await btn(start).isEnabled())
  console.log('numeric and text masking, wrap, string and array limits passed')

  await p.goto(base)
  assert.match(await p.locator('h1').innerText(),/统计及格人数/)
  assert.deepEqual((await p.locator('.results dd').allTextContents()).slice(-2),['2','1'])
  await p.locator('.samples button').first().click()
  await p.locator('.results .pass').waitFor()
  await click('教师质检')
  assert.deepEqual((await p.locator('.results dd').allTextContents()).slice(-2),['3','2'])
  assert.match(await p.locator('link[rel="icon"]').getAttribute('href'),/^data:/)
  assert.deepEqual(errors,[])
  console.log('practice, browser and external request guards passed',{scans:seen.size,downloads,errors:errors.length})
} finally { await browser.close() }
