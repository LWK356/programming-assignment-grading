import { useRef, useState } from 'react'
import { api, url } from './api'
import type { CampusPage, CampusSubmission, CodeSummary, CustomRun, Item, Observation, PublicRun, Submit, TrialResult } from './types'
import { Badge, CodeBlock, Dialog, EmptyState, ErrorNotice, Icon, Segmented, toast } from './ui'
import { integers, useDraft, type StudentAction } from './StudentLearning'

const statusLabel = { passed: '通过', needs_fix: '待修改', review_required: '待复核' }
const time = (iso: string) => iso.replace('T', ' ').slice(0, 19)

function Results({ rows }: { rows: Observation[] }) {
  return <div className="table-wrap"><table>
    <thead><tr><th>输入</th><th>期望</th><th>实际</th><th>结果</th></tr></thead>
    <tbody>{rows.map((r, index) => <tr key={index}>
      <td className="mono stu-input">{JSON.stringify(r.input)}</td><td>{r.expected}</td><td>{r.actual}</td>
      <td><Badge tone={r.passed ? 'good' : 'warn'}>{r.passed ? '通过' : '待修正'}</Badge></td>
    </tr>)}</tbody>
  </table></div>
}

// Preserve indentation. Mark a changed range between the common prefix and suffix.
function difference(before: string, after: string) {
  const a = before.replace(/\r\n?/g, '\n').split('\n')
  const b = after.replace(/\r\n?/g, '\n').split('\n')
  let start = 0, endA = a.length, endB = b.length
  while (start < endA && a[start] === b[start]) start++
  while (endA > start && endB > start && a[endA - 1] === b[endB - 1]) { endA--; endB-- }
  if (start === endA && start === endB) return ''
  return [
    ...a.slice(0, start).map(x => ' ' + x),
    ...a.slice(start, endA).map(x => '-' + x),
    ...b.slice(start, endB).map(x => '+' + x),
    ...a.slice(endA).map(x => ' ' + x),
  ].join('\n')
}

function History({ initial, latest, path, starter }: {
  initial: CampusPage; latest: CampusSubmission | null; path: string; starter: string
}) {
  const [page, setPage] = useState(initial)
  const [entry, setEntry] = useState<CampusSubmission>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  const compareLatest = latest && latest.submission_id !== entry?.submission_id
  const diff = entry ? difference(compareLatest ? entry.source : starter, compareLatest ? latest.source : entry.source) : ''
  async function read(row?: CodeSummary) {
    setError(undefined)
    setBusy(true)
    try {
      if (row) {
        setEntry(row.submission_id === latest?.submission_id ? latest :
          await api<CampusSubmission>('v1/submissions/' + row.submission_id))
      } else {
        const next = await api<CampusPage>(url(path + '/submissions', { cursor: page.next_cursor, limit: 100 }))
        setPage({ ...next, items: [...page.items, ...next.items] })
      }
    } catch (e) { setError(e) } finally { setBusy(false) }
  }
  return <section className="panel stack">
    <div className="between">
      <h2>提交历史</h2>
      <small>按时间倒序显示，试算分仅供参考。正式成绩请查看「成绩与反馈」。</small>
    </div>
    <ErrorNotice error={error} />
    {!page.items.length ? <EmptyState>尚未正式提交，试跑不会写入历史。</EmptyState> :
      <div className="table-wrap"><table className="stu-table stu-history">
        <thead><tr><th>提交时间</th><th>测试版本</th><th>原测通过</th><th>试算分</th><th>状态</th><th>操作</th></tr></thead>
        <tbody>{page.items.map(row => <tr key={row.submission_id}>
          <td>{time(row.submitted_at)}</td><td className="mono">{row.suite_id}</td>
          <td>{row.passed_count} / {row.total_count}</td><td>{row.provisional_score} 分</td>
          <td><Badge tone={row.status === 'passed' ? 'good' : row.status === 'review_required' ? 'warn' : 'neutral'}>
            {statusLabel[row.status]}</Badge></td>
          <td><button disabled={busy} className="small" onClick={() => read(row)}>源码与差异</button></td>
        </tr>)}</tbody>
      </table></div>}
    {page.next_cursor && <button disabled={busy} onClick={() => read()}>加载更早的提交</button>}
    {entry && <Dialog wide title={'我的代码 · ' + time(entry.submitted_at)} onClose={() => setEntry(undefined)}>
      <p>测试版本 {entry.suite_id}　原测通过 {entry.passed_count} / {entry.total_count}　试算 {entry.provisional_score} 分</p>
      <CodeBlock code={entry.source} />
      <h3>{compareLatest ? '差异 · 此次提交 → 最近提交' : '差异 · 初始代码 → 此次提交'}</h3>
      {diff ? <CodeBlock code={diff} diff /> : <p className="muted">两份代码相同。</p>}
      <h3>公开测试结果</h3>
      <Results rows={entry.public_results} />
    </Dialog>}
  </section>
}

type EditorProps = StudentAction & {
  item: Item
  note: string
  page: CampusPage
  editable: boolean
  latest: CampusSubmission | null
  parentRound?: string | null
  reload: () => void
}

export default function StudentEditor({ item, note, page, latest, editable, parentRound, reload, drafts, write, busy }: EditorProps) {
  const path = 'v1/items/' + item.item_id
  const base = latest?.source ?? item.starter_code
  const sourceLabel = latest ? '源码 · 基于 ' + time(latest.submitted_at) + ' 提交' : '源码 · 基于初始代码'
  const [source, setSource, clearSource] = useDraft(drafts, path, sourceLabel, base)
  const [mode, setMode] = useDraft(drafts, path + '/mode', '试跑模式', '公开样例')
  const [custom, setCustom] = useDraft(drafts, path + '/custom', '自定义输入')
  const [trial, setTrial] = useState<TrialResult>()
  const [running, setRunning] = useState(false)
  const [error, setError] = useState<unknown>()
  const [confirm, setConfirm] = useState(false)
  const lines = useRef<HTMLPreElement>(null)
  const disabled = busy || running || !source.trim() || source.length > 3000
  const blocked = !editable || item.remaining_attempts <= 0 || !!item.parent_item_id && !parentRound
  function invalidate() { setTrial(undefined); setError(undefined) }
  async function run() {
    invalidate()
    setRunning(true)
    try {
      const body: PublicRun | CustomRun = mode === '公开样例' ? { mode: 'public', source } :
        { mode: 'custom', source, input: integers(custom) }
      setTrial(await api<TrialResult>(path + '/runs', body))
    } catch (e) { setError(e) } finally { setRunning(false) }
  }
  function submit() {
    setError(undefined)
    setSource(source)
    const body: Submit = {
      source, expected_suite_id: item.suite_id, expected_policy_rev: item.policy_rev,
      ...(item.parent_item_id ? { parent_round_id: parentRound } : {}),
    }
    write<CampusSubmission>(path + '/submissions', body, saved => {
      clearSource()
      toast('提交成功 · ' + statusLabel[saved.status] + ' · 试算 ' + saved.provisional_score + ' 分')
      reload()
    }, setError)
  }
  return <>
    <div className="stu-columns">
      <section className="panel stack">
        <div className="between">
          <div className="row"><Badge>{item.code}</Badge><h2>{item.title}</h2></div>
          {item.kind === 'variant' && <Badge>变式题</Badge>}
        </div>
        <p className="stu-text">{item.statement}</p>
        <div className="stu-line"><h3>输入规则</h3><p className="muted stu-text">{item.input_rule}</p></div>
        <h3>公开样例</h3>
        <div className="table-wrap"><table>
          <thead><tr><th>输入</th><th>期望输出</th></tr></thead>
          <tbody>{item.public_cases.map(x => <tr key={x.case_id}>
            <td className="mono stu-input">{JSON.stringify(x.input)}</td><td className="mono">{x.expected}</td>
          </tr>)}</tbody>
        </table></div>
        {note && <small>{note}</small>}
      </section>
      <section className="panel stack">
        <div className="between">
          <div className="row"><Icon name="code" /><h2>我的代码</h2></div>
          <small>{editable ? '还可提交 ' + item.remaining_attempts + ' 次' : '作业已截止'}</small>
        </div>
        <small>本题使用六行 Python 模板，可调整判断条件和累加表达式。</small>
        <div className="stu-code">
          <div className="between"><span>Python</span>
            <span>{source !== base ? '未提交的草稿' : latest ? '最近提交' : '初始代码'}　{source.length} / 3000</span>
          </div>
          <div className="stu-editor">
            <pre ref={lines} aria-hidden="true">{source.split('\n').map((_, i) => i + 1).join('\n')}</pre>
            <textarea aria-label="我的代码" spellCheck={false} autoCapitalize="off" autoCorrect="off" wrap="off"
              readOnly={running || busy} maxLength={3000} value={source}
              onScroll={e => { if (lines.current) lines.current.scrollTop = e.currentTarget.scrollTop }}
              onChange={e => { invalidate(); setSource(e.target.value) }} />
          </div>
        </div>
        <div className="between">
          <Segmented options={['公开样例', '自定义输入']} value={mode}
            onChange={m => { if (!busy && !running) { setMode(m); invalidate() } }} />
          <small>试跑不消耗提交次数</small>
        </div>
        {mode === '自定义输入' && <input aria-label="自定义输入" value={custom} disabled={running || busy}
          className="mono" placeholder="整数列表，例如 [59, 60, 61]" onChange={e => { invalidate(); setCustom(e.target.value) }} />}
        <div className="between">
          <small>{item.kind === 'variant' ? '变式题单独计次' : '测试版本 ' + item.suite_id}</small>
          <div className="row">
            <button disabled={disabled} onClick={run}>{running ? '试跑中…' : '试跑'}</button>
            <button className="primary" disabled={disabled || blocked} onClick={() => { setError(undefined); setConfirm(true) }}>
              正式提交 <Icon name="arrow" /></button>
          </div>
        </div>
        {!confirm && <ErrorNotice error={error} />}
        {trial && <Results rows={trial.results} />}
      </section>
    </div>
    <History initial={page} latest={latest} path={path} starter={item.starter_code} />
    {confirm && <Dialog title="正式提交" busy={busy} onClose={() => { setConfirm(false); setError(undefined) }}>
      <strong>{item.code} · {item.title}</strong>
      <p>当前还可提交 {item.remaining_attempts} 次。提交此代码将消耗 1 次机会，之前尚未回复的求助会失效。</p>
      <CodeBlock code={source} />
      <ErrorNotice error={error} />
      <div className="between">
        <button disabled={busy} onClick={() => { setConfirm(false); setError(undefined) }}>继续编辑</button>
        <button className="primary" disabled={disabled || blocked} onClick={submit}>{busy ? '提交中…' : '确认提交'}</button>
      </div>
    </Dialog>}
  </>
}
