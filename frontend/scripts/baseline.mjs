// Only run with the reviewed, synthetic six-submission fixture on a local test backend.
import { readFileSync } from 'node:fs'
import assert from 'node:assert/strict'
import { createHash } from 'node:crypto'
const file = readFileSync(new URL('../src/teacher/teacher-demo.json', import.meta.url), 'utf8')
assert.equal(createHash('sha256').update(file.replaceAll('\r\n', '\n').trim()).digest('hex'), '1cfffd193ed69090cd9a9abf139e8f79a1745425a28cc9575c67b543a7287863', '示例已变动，请先核查来源')
const { students, ...task } = JSON.parse(file)
const origin = process.env.EDU_ISOLATED === '1' ? 'http://127.0.0.1:4186' : 'http://127.0.0.1:5173'

async function post(op, data, status = 200, from = origin) {
  const response = await fetch(origin + '/api/new/' + op, {
    method: 'POST', headers: { 'Content-Type': 'application/json', Origin: from },
    body: JSON.stringify(data), redirect: 'error',
  })
  const result = await response.json()
  assert.equal(response.status, status, result.error || op)
  if (status !== 200) assert.equal(typeof result.error, 'string')
  return result
}
const plan = await post('plan', { task, mode: 'cpu' })
const input = { task, students, tools: ['output', ...Object.keys(plan.selected)], probes: plan.probes, confirmed: true, exclude: [] }
assert.deepEqual(input.tools, ['output', 'boolean'])
assert.deepEqual(input.probes, [])
const seen = new Set()
async function scan(req, counts) {
  const r = await post('scan', req)
  assert.ok(r.token && !seen.has(r.token), '报告没有更新')
  seen.add(r.token)
  const actual = ['clear', 'flag', 'old', 'skip'].map(k => r.counts[k])
  console.log('clear/flag/old/skip', actual.join('/'), 'flag', r.rows.filter(row => row.status === 'flag').map(row => row.id), 'holdout', r.holdout)
  assert.deepEqual(actual, counts)
  return r
}
const original = await scan(input, [1,3,1,1])
assert.ok(original.rows.find(row => row.id === 'S06').note)
const held = { ...input, exclude: [[0]] }
const after = await scan(held, [3,1,1,1])
assert.deepEqual(after.rows.filter(row => original.rows.find(o => o.id === row.id).status !== row.status).map(row => row.id).sort(), ['S03', 'S04'])
await scan(input, [1,3,1,1])
const last = await scan(held, [3,1,1,1])
const req = { mode: 'manual', token: last.token, id: 'S02', code: students.S02 }
assert.equal((await post('repair', req)).ok, false)
assert.equal((await post('repair', { ...req, code: task.reference })).ok, true)
await post('repair', { ...req, id: 'S06' }, 400)
await post('repair', { ...req, id: 'S01' }, 400)
await post('repair', { ...req, token: 'expired' }, 400)
await post('scan', { ...input, confirmed: false }, 400)
await post('scan', { ...input, exclude: [[3]] }, 400)
await post('scan', { ...input, task: { ...task, reference: students.S05 } }, 400)
await post('plan', { task, mode: 'cpu' }, 403, 'http://127.0.0.1:6006')
const missing = await scan({ ...input, task: { ...task, reference: '' } }, [4,0,1,1])
assert.equal(missing.holdout, 0)
assert.equal(missing.questions.length, 2)
await post('repair', { ...req, token: missing.token, id: 'S05' }, 400)
console.log('CPU 代理、错误、修订及无参考解检查通过')
