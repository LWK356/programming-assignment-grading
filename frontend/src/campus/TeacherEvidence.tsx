import { useRef, useState, type ReactNode } from 'react'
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
  const fresh = finding?.hits.filter(x => x.source !== '原测') ?? []
  return <>
    <div className="between"><h3>原测 {a.passed ?? '—'} / {a.total}</h3>
      <Badge tone={a.passed === a.total ? 'good' : 'warn'}>{a.passed === a.total ? '原测全部通过' : '原测未全部通过'}</Badge>
    </div>
    {a.note && <small>{a.note}</small>}
    {!!(a.hits.length || r.probe || fresh.length) &&
      <small>读法　方括号里是传入的参数，预期是题目要求的结果，实际是这份代码算出的结果。</small>}
    {!!a.hits.length && <HitList hits={a.hits}/>}
    {note && <div className="tch-warning">{note}</div>}
    {r.probe && <div className="tch-hit">
      <strong>额外补测</strong> <code>{JSON.stringify(r.probe.input)}</code>
      <small>预期 {r.probe.expected} · 实际 {r.probe.actual} · 教师可见</small>
    </div>}
    {finding && <div className="stack">
      <h3>本轮质检 · {scanLabel[finding.status]}</h3>
      {finding.status === 'skip' && <small>{finding.note}</small>}
      <HitList hits={fresh}/>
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
  const [tools, setTools] = useState(() => [...new Set(['output', ...Object.keys(plan.selected).filter(k => Object.hasOwn(plan.options,k))])])
  const spec = plan.domain[0]
  const exclude = book.reviewConfig?.exclude ?? []
  return <Dialog title="班级质检规划" wide busy={busy} onClose={onClose}>
    <div className="stack">
      <strong>{context}</strong>
      <p>{book.task.prompt}</p>
      {plan.metric && <small>模型规划用时 {plan.metric.ms} 毫秒 · 候选输入 {plan.probes.length} 组</small>}
      {plan.manual.map((line,i)=><div key={i} className="tch-warning">请核对　{line}</div>)}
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
      {Object.values(book.reviews).some(r => r.probe) && <div className="row">
        <button className="small" type="button" disabled={busy} onClick={() => {
          const inputs = Object.values(book.reviews).flatMap(r => r.probe ? [JSON.stringify(r.probe.input)] : [])
          const previous = value.split(/\r?\n/).map(x => x.trim()).filter(Boolean)
          onChange([...new Set([...previous,...inputs])].join('\n'))
          setChecked(false)
        }}>加入已发现的补测反例</button>
        <small>可编辑，确认后复验本组所有原稿。</small>
      </div>}
      {value.split(/\r?\n/).filter(x=>x.trim()).length > 8 && <strong role="alert">请精简到 8 组以内再复验。</strong>}
      {spec && <small>每个整数 {String(spec.min)} 至 {String(spec.max)}，列表长度 {String(spec.minLen)} 至 {String(spec.maxLen)}。</small>}
      {!!exclude.length && <div className="tch-warning">
        <strong>沿用上次搁置的 {exclude.length} 组输入，请核对</strong>
        {exclude.map((args, i) => <div className="mono tch-text" key={i}>{JSON.stringify(args)}</div>)}
      </div>}
      <div className="tch-note">本次扫描本班当前组全部 {Object.keys(book.students).length} 份可见原稿。保存报告后固定本组，后续提交另开一组，试算分和正式成绩不变。</div>
      <label className="tch-check"><input type="checkbox" checked={checked} disabled={busy} onChange={e => setChecked(e.target.checked)}/>
        已核对本组原稿、检查工具、输入范围及搁置项，确认学生代码来源可信、在受控隔离环境执行。</label>
      {notice}
      <button className="primary" disabled={busy || !checked || value.split(/\r?\n/).filter(x=>x.trim()).length > 8} onClick={() => run(async () => api<Scanned>('book/scan', {
        ...identity(book), tools, probes: parseProbes(value, plan), exclude, confirmed: true,
      } satisfies Scan), done)}>{busy ? '正在扫描…' : '确认全班扫描 · 当前组'}</button>
    </div>
  </Dialog>
}

// 一次试改的结果。run 是依据第几次质检，submitted 是手动复验时提交的代码。
export type Trial = { mode: Repair['mode'], run: number, submitted?: string, result: Verified | Rejected }
export type Passed = Trial & { result: Verified }
export const hasPassed = (trial?: Trial): trial is Passed => !!trial?.result.ok

function Rounds({ result }: { result: Verified | Rejected }) {
  const last = result.trace.at(-1)?.issue
  return <>
    {result.trace.map(t => <div key={t.turn} className="stack">
      <small>第 {t.turn} 轮 · {t.n} 份候选，{t.valid} 份能运行</small>
      {typeof t.issue === 'string' ? t.issue && <div className="tch-warning">{t.issue}</div>
        : !!t.issue.length && <><strong>没通过的输入 · 最多展示 2 例</strong><HitList hits={t.issue}/></>}
    </div>)}
    {!result.ok && Array.isArray(last) && !last.length &&
      <small>看得到的检查都通过了，没通过的是独立留出的输入。为避免泄题，不显示具体内容。</small>}
  </>
}

// 通过复验的候选，弹窗和原稿页共用。只展示，不写回学生原稿。
export function Candidate({ trial, current, action }: { trial: Passed, current: number, action?: ReactNode }) {
  const { mode, run, result } = trial
  return <div className="stack">
    <div className="between"><h3>{mode === 'model' ? '模型候选' : '手改候选'} · {run === current ? '已通过有限复验' : '质检已更新，请重新复验'}</h3>{action}</div>
    <CodeBlock code={result.diff || result.code} diff={!!result.diff}/>
    {mode === 'model' && <p><strong>模型解释（未核实）　</strong>{result.reason}</p>}
    <details><summary>查看完整代码</summary><CodeBlock code={result.code}/></details>
    <small>学生原稿和成绩没有改动。候选只在本页保留，刷新网页后清除。</small>
  </div>
}

type RepairProps = DialogProps & {
  sid: string, token: string, model?: boolean
  trial?: Trial, candidate?: Passed, onTrial: (trial?: Trial) => void
}

export function RepairDialog({ book, sid, context, token, model, busy, notice, onClose, run, value, onChange, trial, candidate, onTrial }: RepairProps) {
  const editor = useRef<HTMLTextAreaElement>(null)
  const source = book.students[sid]
  // 结论只对应当时检查的代码。手动看提交内容，模型看通过的候选。
  const subject = trial?.mode === 'manual' ? trial.submitted : hasPassed(trial) ? trial.result.code : undefined
  const stale = subject !== undefined && value !== subject && !(trial?.mode === 'model' && value === source)
  function check(mode: Repair['mode']) {
    onTrial(undefined)
    void run(() => api<Verified | Rejected>('book/repair', {
      ...identity(book), sid, token, mode, ...(mode === 'manual' ? { code: value } : {}),
    } satisfies Repair), result => onTrial({ mode, run: book.run, submitted: mode === 'manual' ? value : undefined, result }))
  }
  // 候选由教师点击后才写入，已有手改时先确认，避免盖掉。
  function fill(code: string) {
    if (value !== source && !confirm('编辑框里有手改内容，用模型候选替换？')) return
    onChange(code)
    editor.current?.focus()
  }
  return <Dialog title="单稿试改" wide busy={busy} onClose={onClose}>
    <div className="stack">
      <strong>{context}</strong>
      <small>仅复验候选，保留学生原稿与成绩。</small>
      <label>试改代码<textarea ref={editor} className="tch-editor mono" spellCheck={false} rows={9} value={value} maxLength={10000}
        disabled={busy} onChange={e => onChange(e.target.value)} /></label>
      <div className="row">
        <button className="primary" disabled={busy || !value.trim()} onClick={() => check('manual')}>复验试改</button>
        {model !== false && <button disabled={busy || !model} onClick={() => check('model')}>模型试改</button>}
        {value === source ? <small>尚未改动，当前是学生原稿。</small> : <button className="small" disabled={busy} onClick={() => {
          if (confirm('丢弃编辑框里的改动，恢复学生原稿？')) onChange(source)
        }}>恢复学生原稿</button>}
        {busy && <small role="status">正在复验候选…</small>}
      </div>
      {notice}
      {trial && <>
        <div className="row"><strong>{trial.mode === 'model' ? '模型试改' : '手动复验'}</strong>
          <Badge tone={trial.result.ok ? 'good' : 'warn'}>{trial.result.ok ? '有限复验通过' : '未通过复验'}</Badge><span>{trial.result.message}</span></div>
        {stale && <div className="tch-warning">编辑框里的代码已经不同，这次结论不适用于它，请重新复验。</div>}
        {!trial.result.ok && trial.submitted === source && <div className="tch-warning">这次复验的就是学生原稿，还没有改动，所以结果和质检一样。</div>}
        <Rounds result={trial.result}/>
        {trial.mode === 'manual' && hasPassed(trial) && <Candidate trial={trial} current={book.run}/>}
      </>}
      {candidate && <Candidate trial={candidate} current={book.run} action={
        <button className="small" disabled={busy || value === candidate.result.code} onClick={() => fill(candidate.result.code)}>
          {value === candidate.result.code ? '已填入编辑框' : '填入编辑框'}</button>}/>}
    </div>
  </Dialog>
}
