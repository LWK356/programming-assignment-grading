// Edge + isolated local CPU service only. No user files or external traffic.
import { createHash } from 'node:crypto'
import { readFile } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { isDeepStrictEqual as same } from 'node:util'
import assert from 'node:assert/strict'

const before = process.argv.includes('--before')
const base = 'http://127.0.0.1:4186'
const source = await readFile(new URL('../src/teacher/teacher-demo.json', import.meta.url), 'utf8')
assert.equal(createHash('sha256').update(source.replaceAll('\r\n','\n').trim()).digest('hex'),
  '1cfffd193ed69090cd9a9abf139e8f79a1745425a28cc9575c67b543a7287863')
const demo = JSON.parse(source)
const { chromium } = createRequire(import.meta.url)(process.env.EDU_PLAYWRIGHT || 'playwright')
const browser = await chromium.launch({executablePath:process.env.EDU_CHROME, headless:true})
const page = await browser.newPage({serviceWorkers:'block', viewport:{width:1366,height:768}})
const btn = name => page.getByRole('button',{name,exact:true})
const click = name => btn(name).click()
const start = '开始全班质检'
const tokens = new Set()
let work = demo, current, errors = 0, downloads = 0, repairs = 0
page.setDefaultTimeout(25000)
page.on('pageerror',()=>errors++)
page.on('console',m=>{ if (m.type()==='error') errors++ })
page.on('dialog',d=>d.accept())
function allowed(req) {
  const url = new URL(req.url())
  if (url.origin!==base) return false
  if (req.method()==='GET') return !url.pathname.startsWith('/api/') || url.pathname==='/api/tasks'
  if (req.method()!=='POST') return false
  const body = req.postDataJSON()
  if (url.pathname==='/api/new/repair') {
    return body.mode==='manual' && body.code===demo.reference && body.id==='S02' &&
      body.token===current.token && ++repairs===1
  }
  if (body.task?.reference!==work.reference || body.task?.students) return false
  if (url.pathname==='/api/new/plan') return body.mode==='cpu' && !body.students
  return url.pathname==='/api/new/scan' && body.confirmed===true && same(body.students,work.students)
}
await page.route('**/*',route=>{
  if (allowed(route.request())) return route.continue()
  errors++
  return route.abort()
})
async function post(op, action) {
  const [response] = await Promise.all([page.waitForResponse(base+'/api/new/'+op),action()])
  assert.ok(response.status()===200,op+' HTTP')
  const result = await response.json()
  await page.locator('.waiting').waitFor({state:'hidden'})
  if (op==='scan') {
    assert.ok(result.token && !tokens.has(result.token),'new report required')
    tokens.add(result.token)
    current = result
    await btn('导出脱敏 JSON').waitFor()
  }
  return result
}
async function analyze(configure) {
  await post('plan',()=>click('分析题目'))
  if (configure) await configure()
  const checks = page.locator('.config-actions input')
  assert.ok(await btn(start).isDisabled())
  await checks.first().check()
  await checks.last().check()
  await post('scan',()=>click(start))
}
async function load(data=demo) {
  work = data
  if (data===demo) await click('载入示例')
  else {
    await click('粘贴 JSON')
    await page.locator('dialog textarea').fill(JSON.stringify(data))
    await click('导入')
  }
}
async function hold() {
  await click('搁置 [0]')
  await page.locator('dialog select').selectOption({index:1})
  await post('scan',()=>click('搁置并重算全班'))
  assert.ok(same(current.excluded,[[0]]))
}
function checkOfficial(out, held) {
  assert.ok(out.title===demo.title)
  assert.ok(same(out.rows.map(r=>r.id).sort(),Object.keys(demo.students)))
  assert.ok(same(out.exclude,held ? [[0]] : []))
  assert.ok(same(out.impact.affectedIds.slice().sort(),held ? ['S02'] : ['S02','S03','S04']))
  const days = out.rows.flatMap(r=>r.hits).map(h=>h.args).filter(a=>a!==null)
  assert.ok(days.every(a=>Array.isArray(a) && a.length===1 && Number.isInteger(a[0]) && a[0]>=0 && a[0]<=31))
  assert.ok(days.some(a=>a[0]===14) && days.some(a=>a[0]===0)!==held)
}
function checkCustom(out, raw) {
  const ids = out.rows.map(row=>row.id)
  assert.ok(!raw.includes(work.title) && !raw.includes(work.function))
  assert.ok(Object.keys(work.students).every(id=>!raw.includes(id)),'custom identifiers hidden')
  assert.ok(new Set(ids).size===ids.length && ids.every(id=>/^匿名-\d+$/.test(id)))
  const masked = args=>typeof args==='string' && /^输入组-\d+$/.test(args)
  assert.ok(out.exclude.every(masked))
  for (const hit of out.rows.flatMap(r=>r.hits)) {
    assert.ok(hit.args===null || masked(hit.args))
    for(const value of [hit.want,hit.got]) assert.ok(/^(true|false|True|False|None|null|已隐藏)$/.test(value))
  }
}
async function download(name, official, held=false, expected) {
  await click('模拟扣5分')
  const [file] = await Promise.all([page.waitForEvent('download'),click('导出脱敏 JSON')])
  const raw = await readFile(await file.path(),'utf8')
  assert.ok(!/token|reference|reserve|holdout|def |is_overdue|diff|code|prompt|message|合成输出甲|测试备注/i.test(raw))
  assert.ok([...tokens].every(value=>!raw.includes(value)))
  const {exportedAt,...out} = JSON.parse(raw)
  assert.ok(exportedAt && out.impact.written===0 && out.impact.penalty===5)
  assert.ok(same(out.counts,current.counts) && out.rows.length===Object.keys(work.students).length)
  const flagged = out.rows.filter(r=>r.status==='flag').map(r=>r.id).sort()
  assert.ok(same(flagged,out.impact.affectedIds.slice().sort()) && out.impact.changed===flagged.length)
  assert.ok(out.exclude.length===current.excluded.length)
  if (official) checkOfficial(out,held)
  else checkCustom(out,raw)
  if (work.function==='mark') {
    assert.ok(!/2837[012]|8732/.test(raw.replace(exportedAt,'')))
    const hits = out.rows.flatMap(r=>r.hits)
    assert.ok(out.rows.every(row=>row.hits.length>0))
    assert.ok(hits.every(h=>h.want==='已隐藏' && h.got==='已隐藏'))
    assert.ok(new Set(out.rows.map(r=>r.hits[0].args)).size===1)
  }
  // Object member order can affect row presentation only.
  out.rows.sort((a,b)=>a.id.localeCompare(b.id))
  out.impact.affectedIds.sort()
  if (expected) assert.ok(same(out,expected)===official,'compare with baseline, excluding timestamp')
  if (process.env.EDU_OUT) await file.saveAs(process.env.EDU_OUT+'/identity-'+(before?'before-':'after-')+name+'.json')
  console.log(++downloads,name,official?'official':'masked', 'affected='+flagged.length,
    expected ? 'baselineEqual='+same(out,expected) : '')
  return out
}
function reversed(value) {
  if (Array.isArray(value)) return value.map(reversed)
  if (!value || typeof value!=='object') return value
  return Object.fromEntries(Object.entries(value).reverse().map(([k,v])=>[k,reversed(v)]))
}
async function imported(name, data, baseline) {
  await click('修改作业')
  await load(data)
  await analyze()
  await download(name,Boolean(baseline),false,baseline)
}
try {
  await page.goto(base+'/teacher.html')
  await btn('载入示例').waitFor()
  await page.getByText('检查本机服务中…').waitFor({state:'hidden'})
  await load()
  await analyze()
  const baseline = await download('initial',true)
  await hold()
  const held = await download('initial-held',true,true)
  await post('scan',()=>click('恢复'))
  if (!before) await download('restored',true,false,baseline)
  await click('修改作业')
  await analyze()
  await download('unchanged',!before,false,baseline)
  await hold()
  await download('unchanged-held',!before,true,held)
  await click('修改作业')
  await click('重新载入示例')
  await click('高级设置')
  await click('保存')
  await analyze()
  await download('saved',!before,false,baseline)
  await hold()
  await download('saved-held',!before,true,held)
  if (!before) {
    await post('scan',()=>click('恢复'))
    await download('saved-restored',true,false,baseline)
    for (let i=1; i<=2; i++) {
      await click('修改作业')
      await analyze()
      await download('repeat-'+i,true,false,baseline)
    }
    await click('复核 S02')
    await page.locator('textarea:visible').fill(demo.reference)
    const repair = await post('repair',()=>click('验证手动修改'))
    assert.ok(repair.ok && repairs===1)
    await page.locator('#verification').waitFor()
    await click('返回报告')
    const verified = await download('manual',true)
    const row = verified.rows.find(r=>r.id==='S02')
    assert.ok(row.verification?.mode==='manual' && row.verification.ok && row.status==='flag')
    row.verification = null
    assert.ok(same(verified,baseline),'manual verification must not mutate the report')
    await imported('reordered',reversed(demo),baseline)
    await imported('defaults',{...demo,confirmed:[],reserve:[],compare:'exact'},baseline)
    for (const [name, configure] of [
      ['tools',()=>page.locator('.tool-list label').filter({hasText:'boolean'}).locator('input').uncheck()],
      ['probe',async()=>{await click('添加输入'); await page.getByLabel('候选补测 1').fill('[7]')}],
    ]) {
      await click('修改作业')
      await analyze(configure)
      await download(name,false)
    }
    const {S02,...others} = demo.students
    const changes = {
      code:{students:{...demo.students,S03:demo.reference}},
      answer:{reference:'def is_overdue(days):\n    return 14 < days'},
      roster:{students:{...others,'练习甲':S02}},
      tests:{tests:[{args:[4],expected:false},demo.tests[1]]},
      domain:{domain:[{type:'int',min:0,max:32}]},
      confirmed:{confirmed:[{args:[7],expected:false}]},
      reserve:{reserve:[{args:[6],expected:false}]},
      compare:{compare:'lower'},
      prompt:{prompt:demo.prompt+'测试备注'},
      rubric:{rubric:demo.rubric+'测试备注'},
    }
    for (const [name,change] of Object.entries(changes)) await imported(name,{...demo,...change})
    await imported('collision',{
      function:'mark',title:'合成分组',prompt:'返回输入值。',tests:[{args:[28371],expected:28371}],
      domain:[{type:'int',min:28370,max:28372}],reference:'def mark(n):\n    return n',
      students:{'匿名-001':'def mark(n):\n    return 8732',S02:'def mark(n):\n    return "合成输出甲"',
        '合成乙':'def mark(n):\n    return 8732',Z987:'def mark(n):\n    return "合成输出甲"'}
    })
  }
  assert.equal(errors,0)
  assert.equal(downloads,before ? 6 : 26)
  console.log(before?'P2-01 reproduced':'P2-01 passed',{downloads,scans:tokens.size,repairs,errors})
} finally {
  await browser.close()
}
