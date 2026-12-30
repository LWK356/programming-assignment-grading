import { useState, type ReactNode } from 'react'
import { api } from './api'
import type { Checked, Hit, PlanResponse, Rejected, Repair, Scan, Scanned, Skipped, Verified, VisibleBook } from './types'
import { Badge, CodeBlock, Dialog } from './ui'

export type Finding = Checked | Skipped
export type Run = <T>(request: () => Promise<T>, accept: (data: T) => void) => Promise<void>
export const scanLabel = { clear: '本轮未见差异', flag: '新增差异', old: '公开样例有差异', skip: '未完成检查' }
export const probeLabel = { clear: '补测未见差异', conflict: '补测有差异', not_run: '未补测' }
export const identity = (b: Pick<VisibleBook, 'id' | 'rev'>) => ({ book: b.id, rev: b.rev })

export function warning(book: VisibleBook, sid: string, finding?: Finding) {
  const warnings = []
  const r = book.reviews[sid]
  if (r.status === 'review_required' || r.probe_status === 'conflict') warnings.push('满分补测有差异')
  if (finding && finding.status !== 'clear') warnings.push('质检' + scanLabel[finding.status])
  return warnings.length ? warnings.join('，') + '，请人工核对。' : ''
}

function HitList({ hits }: { hits: Hit[] }) {
  return hits.map((hit, i) => <div key={i} className="tch-hit">
    <strong>{hit.source}</strong> <code>{JSON.stringify(hit.args?.[0] ?? hit.args)}</code>
    <small>预期 {hit.want} · 实际 {hit.got}</small>
  </div>)
}

export function Evidence({ book, sid, finding }: { book: VisibleBook, sid: string, finding?: Finding }) {
  const a = book.auto[sid], r = book.reviews[sid]
  const note = warning(book, sid, finding)
  return <>
    <div className="between"><h3>原测 {a.passed ?? '—'} / {a.total}</h3>
      <Badge tone={a.passed === a.total ? 'good' : 'warn'}>{a.passed === a.total ? '原测全部通过' : '原测未全部通过'}</Badge>
    </div>
    {a.note && <small>{a.note}</small>}
    {!!a.hits.length && <HitList hits={a.hits}/>}
    {note && <div className="tch-warning">{note}</div>}
    {r.probe && <div className="tch-hit">
      <strong>额外补测</strong> <code>{JSON.stringify(r.probe.input)}</code>
      <small>预期 {r.probe.expected} · 实际 {r.probe.actual} · 教师可见</small>
    </div>}
    {finding && <div className="stack">
      <h3>本轮质检 · {scanLabel[finding.status]}</h3>
      {finding.status === 'skip' && <small>{finding.note}</small>}
      <HitList hits={finding.hits.filter(x => x.source !== '原测')}/>
    </div>}
  </>
}

type DialogProps = {
  book: VisibleBook
  context: string
  busy: boolean
  notice: ReactNode
  onClose: () => void
  run: Run
  value: string
  onChange: (v: string) => void
}

function parseProbes(input: string, plan: PlanResponse) {
  const lines = input.split(/\r?\n/).map(x => x.trim()).filter(Boolean)
  if (lines.length > 8) throw new Error('最多填写 8 组补充输入。')
  const spec = plan.domain[0]
  return lines.map((line, i) => {
    let a: unknown
    try { a = JSON.parse(line) } catch { /* below */ }
    if (!Array.isArray(a) || !a.every(Number.isSafeInteger)) throw new Error('第 ' + (i + 1) + ' 行需要整数列表。')
    if (spec && (
      typeof spec.minLen === 'number' && a.length < spec.minLen ||
      typeof spec.maxLen === 'number' && a.length > spec.maxLen ||
      a.some(n => typeof spec.min === 'number' && n < spec.min || typeof spec.max === 'number' && n > spec.max)
    )) throw new Error('第 ' + (i + 1) + ' 行超出输入范围。')
    return [a as number[]]
  })
}

export function ScanDialog({ book, context, busy, notice, onClose, run, value, onChange, plan, done }:
  DialogProps & { plan: PlanResponse, done: (data: Scanned) => void }) {
  const [checked, setChecked] = useState(false)
  const [tools, setTools] = useState(['output'])
  const spec = plan.domain[0]
  const exclude = book.reviewConfig?.exclude ?? []
  return <Dialog title="班级质检规划" wide busy={busy} onClose={onClose}>
    <div className="stack">
      <strong>{context}</strong>
      <p>{book.task.prompt}</p>
      {plan.summary && <div className="tch-note">{plan.mode === 'model' ? '模型建议' : '规则分析'} · {plan.summary}</div>}
      <div className="row">
        {Object.entries({ ...plan.options, output: '输出与参考值对照' }).map(([id, label]) =>
          <label key={id} className="tch-check">
            <input type="checkbox" checked={tools.includes(id)} disabled={id === 'output' || busy} onChange={e => {
              setChecked(false)
              setTools(e.target.checked ? [...tools, id] : tools.filter(v => v !== id))
            }}/>{label}
          </label>)}
      </div>
      <label>补充输入 · 可选，每行一个整数列表，最多 8 行
        <textarea rows={4} className="mono" disabled={busy} value={value} placeholder="[59,60,61]" spellCheck={false}
          onChange={e => { onChange(e.target.value); setChecked(false) }}/>
      </label>
      {spec && <small>每个整数 {String(spec.min)} 至 {String(spec.max)}，列表长度 {String(spec.minLen)} 至 {String(spec.maxLen)}。</small>}
      {!!exclude.length && <div className="tch-warning">
        <strong>沿用上次搁置的 {exclude.length} 组输入，请核对</strong>
        {exclude.map((args, i) => <div className="mono tch-text" key={i}>{JSON.stringify(args)}</div>)}
      </div>}
      <div className="tch-note">本次扫描本班当前组全部 {Object.keys(book.students).length} 份可见原稿。保存报告后固定本组，后续提交另开一组，试算分和正式成绩不变。</div>
      <label className="tch-check"><input type="checkbox" checked={checked} disabled={busy} onChange={e => setChecked(e.target.checked)}/>
        已核对本组原稿、检查工具、输入范围及搁置项，确认学生代码来源可信、在受控隔离环境执行。</label>
      {notice}
      <button className="primary" disabled={busy || !checked} onClick={() => run(async () => api<Scanned>('book/scan', {
        ...identity(book), tools, probes: parseProbes(value, plan), exclude, confirmed: true,
      } satisfies Scan), done)}>{busy ? '正在扫描…' : '确认全班扫描 · 当前组'}</button>
    </div>
  </Dialog>
}

export function RepairDialog({ book, sid, context, token, model, busy, notice, onClose, run, value, onChange }:
  DialogProps & { sid: string, token: string, model?: boolean }) {
  const [out, setOut] = useState<Verified | Rejected>()
  function check(mode: 'manual' | 'model') {
    setOut(undefined)
    void run(() => api<Verified | Rejected>('book/repair', {
      ...identity(book), sid, token, mode, ...(mode === 'manual' ? { code: value } : {}),
    } satisfies Repair), setOut)
  }
  return <Dialog title="单稿试改" wide busy={busy} onClose={onClose}>
    <div className="stack">
      <strong>{context}</strong>
      <small>仅复验候选，保留学生原稿与成绩。</small>
      <label>试改代码<textarea className="tch-editor mono" spellCheck={false} rows={9} value={value} maxLength={10000}
        disabled={busy} onChange={e => { onChange(e.target.value); setOut(undefined) }} /></label>
      <div className="row">
        <button className="primary" disabled={busy || !value.trim()} onClick={() => check('manual')}>复验试改</button>
        {model !== false && <button disabled={busy || !model} onClick={() => check('model')}>模型试改</button>}
        {busy && <small role="status">正在复验候选…</small>}
      </div>
      {notice}
      {out && <>
        <div className="row"><Badge tone={out.ok ? 'good' : 'warn'}>{out.ok ? '有限复验通过' : '未通过复验'}</Badge><span>{out.message}</span></div>
        <small>{out.trace.map(x => '第 ' + x.turn + ' 轮 · ' + x.valid + ' / ' + x.n + ' 个有效候选').join('，')}</small>
        {out.ok && <><h3>候选改动 · Diff</h3><CodeBlock code={out.diff || out.code} diff={!!out.diff}/><p>{out.reason}</p></>}
      </>}
    </div>
  </Dialog>
}
