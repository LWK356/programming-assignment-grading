import { useState } from 'react'
import { api } from './api'
import type {
  AttemptReceipt, AttemptRecord, Challenge, ExplainRequest, Explanation, Hint, Item, Learning,
  Locate, Peek, Prediction, Recall, Support, backend__student__schemas__Example as Example,
  backend__student__schemas__Question as Question,
} from './types'
import { Badge, Dialog, ErrorNotice, fmt, Icon, toast } from './ui'

export function integers(text: string, example = false): number[] {
  let values: unknown
  try { values = JSON.parse(text) } catch { /* Explain the required format below. */ }
  if (!Array.isArray(values) || !values.every(Number.isSafeInteger))
    throw new Error('请输入整数列表，例如 [59, 60, 61]。')
  if (values.some(n => n < -1000000 || n > 1000000))
    throw new Error('每个整数必须在 -1000000 到 1000000 之间。')
  if (example && (values.length < 1 || values.length > 8)) throw new Error('反例需要 1 到 8 个整数。')
  if (values.length > 100) throw new Error('自定义试跑最多支持 100 个整数。')
  return values
}

type Draft = { label: string; value: string; display?: string }
export type StudentAction = {
  busy: boolean
  write: <T>(path: string, body: object, accept: (value: T) => void, reject: (error: unknown) => void) => void
  drafts: Map<string, Draft>
}

// Update the in-memory copy synchronously, before any 409 can remount the editor.
export function useDraft(drafts: StudentAction['drafts'], key: string, label: string, fallback = '') {
  const [value, setValue] = useState(() => drafts.get(key)?.value)
  function change(next: string, display?: string) {
    drafts.set(key, { label, value: next, display })
    setValue(next)
  }
  function clear() {
    drafts.delete(key)
    setValue(undefined)
  }
  return [value ?? fallback, change, clear] as const
}

type AssistanceProps = StudentAction & {
  initial: Support
  submissionId: string
  item: Item
  editable: boolean
  passed: boolean
}

export function Assistance({ initial, submissionId, item, editable, passed, busy, write, drafts }: AssistanceProps) {
  const [data, setData] = useState(initial)
  const [asking, setAsking] = useState(false)
  const [error, setError] = useState<unknown>()
  const noteKey = 'help/' + submissionId
  const [note, setNote, clearNote] = useDraft(drafts, noteKey, '求助内容')
  const path = 'v1/submissions/' + submissionId
  const level = data.hints.length + 1
  const canAsk = editable && data.current && data.open
  const pending = data.requests.some(q => q.state === 'open')
  function hint() {
    setError(undefined)
    write<Hint>(path + '/hints', { level }, result => {
      setData({ ...data, hints: [...data.hints, result] })
    }, setError)
  }
  function ask() {
    setError(undefined)
    write<Question>(path + '/help-requests', { text: note.trim() }, result => {
      setData({ ...data, requests: [...data.requests, result] })
      clearNote()
      setAsking(false)
      toast('问题已发送给任课教师')
    }, setError)
  }
  return <section className="panel stack">
    <div className="between">
      <h2>提示与求助</h2>
      <div className="row">
        {canAsk && !passed && level <= item.hint_limit &&
          <button disabled={busy} onClick={hint}>查看第 {level} 层提示</button>}
        {canAsk && item.ask_enabled && !pending &&
          <button disabled={busy} onClick={() => { setError(undefined); setAsking(true) }}>向教师求助</button>}
      </div>
    </div>
    {!asking && error != null && <ErrorNotice error={error} />}
    {!data.hints.length && !data.requests.length && <p className="muted">
      {passed ? '原测已通过，如有疑问可联系任课教师。' : '规则提示只使用最近一次提交的公开测试结果。'}
    </p>}
    {data.hints.map(x => <div className="stu-line" key={x.level}>
      <strong>规则提示 {x.level}{x.line ? ' · 第 ' + x.line + ' 行' : ''}</strong>　{x.text}
    </div>)}
    {data.requests.map(x => <div className="stu-line" key={x.help_id}>
      <div className="row"><Badge tone={x.state === 'open' ? 'warn' : 'neutral'}>
        {({ open: '等待答复', replied: '已回复', superseded: '已失效' })[x.state]}</Badge>
        <small>{fmt(x.created_at)}</small></div>
      <p className="stu-text">{x.text}</p>
      {x.reply && <p className="stu-text"><strong>教师答复　</strong>{x.reply}</p>}
    </div>)}
    {asking && <Dialog title="向任课教师求助" busy={busy} onClose={() => { setAsking(false); setError(undefined) }}>
      <div className="stack">
        <p className="muted">教师会看到你最近一次正式提交的代码。再次提交代码后，尚未回复的问题会失效。</p>
        <label>遇到了什么问题？
          <textarea rows={4} maxLength={120} value={note} disabled={busy}
            onChange={e => setNote(e.target.value)} />
        </label>
        {error != null && <ErrorNotice error={error} />}
        <div className="between"><small>{note.length} / 120</small>
          <button className="primary" disabled={busy || !note.trim()} onClick={ask}>发送问题</button></div>
      </div>
    </Dialog>}
  </section>
}

const stages = { not_started: '未开始', attempted: '已尝试', passed: '已通过', unavailable: '暂无追问', disabled: '未开放' }
const reviews = { pending: '待教师确认', confirmed: '教师已确认', revoked: '确认已撤销', none: '未提交' }
const verdicts = {
  pass: '验证通过', wrong: '再想一想', unsure: '暂不确定', copied: '请换一组自己的输入',
  new_fails: '新代码仍有差异，请先订正原题', same: '旧代码也给出了正确结果', viewed: '已查看',
}
const actions = { predict: '预测', locate: '定位', peek: '查看结果', example: '自造反例', recall: '回看' }

function Evidence({ record }: { record: AttemptRecord }) {
  return <div className="stu-line">
    <div className="row">
      <strong>{actions[record.kind]}</strong>
      <Badge tone={record.verdict === 'pass' ? 'good' : record.verdict === 'viewed' ? 'neutral' : 'warn'}>
        {verdicts[record.verdict]}
      </Badge>
      {record.input && <span className="mono">{JSON.stringify(record.input)}</span>}
      {record.answer != null && <span>预测 {record.answer}</span>}
      {record.old_actual != null && <span>旧版 {record.old_actual}</span>}
      {record.observed && <span>新版 {record.observed.actual} · 期望 {record.observed.expected}</span>}
    </div>
    {record.recalled_text && <p className="stu-text">{record.recalled_text}</p>}
  </div>
}

type Answer = Omit<Prediction, 'round_rev'> | Omit<Locate, 'round_rev'> | Omit<Peek, 'round_rev'>
  | Omit<Example, 'round_rev'> | Omit<Recall, 'round_rev'>

function challengeKey(base: string, question: Challenge) {
  return base + '/' + question.kind + '/' + question.challenge_id
}

const positionLabel = (id: string) => id === 'n' ? '初始值' : '第 ' + (Number(id) + 1) + ' 项'

function Prompt({ question, submit, busy, drafts, base }: {
  question: Challenge; submit: (answer: Answer) => void; busy: boolean; drafts: StudentAction['drafts']; base: string
}) {
  const challenge_id = question.challenge_id
  const [choice, setChoice] = useDraft(drafts, challengeKey(base, question),
    actions[question.kind] + '选择 · 输入 ' + JSON.stringify(question.input))
  const positions = question.kind === 'locate' && choice ? choice.split(',') : []
  const peek = <button disabled={busy} onClick={() => submit({ kind: 'peek', challenge_id })}>查看结果</button>
  return <div className="stu-box stack">
    <h3>输入 <code>{JSON.stringify(question.input)}</code> 时，{question.kind === 'predict'
      ? '最近提交的代码会输出什么？' : '哪些位置对新旧结果的贡献不同？'}</h3>
    {question.kind === 'predict' ? <div className="row">
      <select className="stu-choice" aria-label="预测输出" value={choice} disabled={busy}
        onChange={e => setChoice(e.target.value, e.target.selectedOptions[0].text)}>
        <option value="">请选择输出</option>
        {question.options.map(x => <option key={x} value={x}>{x}</option>)}
        <option value="unsure">不确定</option>
      </select>
      <button className="primary" disabled={busy || !choice} onClick={() => submit({
        kind: 'predict', challenge_id, pick: choice === 'unsure' ? null : Number(choice),
      })}>提交预测</button>{peek}
    </div> : <>
      <div className="row">{question.positions?.map(id => <label key={id} className="stu-check">
        <input type="checkbox" disabled={busy} checked={positions.includes(id)} onChange={e => {
          const next = e.target.checked ? [...positions, id] : positions.filter(x => x !== id)
          setChoice(next.join(','), next.map(positionLabel).join('、'))
        }} />
        {positionLabel(id)}
      </label>)}</div>
      <div className="row"><button className="primary" disabled={busy || !positions.length}
        onClick={() => submit({ kind: 'locate', challenge_id, positions })}>提交定位</button>{peek}</div>
    </>}
  </div>
}

type LearningProps = StudentAction & {
  initial: Learning
  editable: boolean
  onVariant?: () => void
}

export function LearningPanel({ initial, editable, onVariant, busy, write, drafts }: LearningProps) {
  const [info, setInfo] = useState(initial)
  const [error, setError] = useState<unknown>()
  const [explaining, setExplaining] = useState(false)
  const base = 'v1/learning-rounds/' + info.round_id
  const textKey = base + '/explanations'
  const last = info.explanations.at(-1)
  const [note, setNote, clearNote] = useDraft(drafts, textKey, '修改自述', last?.text)
  const [example, setExample, clearExample] = useDraft(drafts, base, '自造反例')
  const [refreshing, setRefreshing] = useState(false)
  const [refreshError, setRefreshError] = useState<unknown>()
  const progress = info.progress
  const attempts = info.attempts.slice().reverse()
  const canTry = editable && !attempts.some(x => x.verdict === 'new_fails') && attempts.length < 200

  function attempt(answer: Answer) {
    setError(undefined)
    write<AttemptReceipt>(base + '/attempts', { ...answer, round_rev: info.rev }, result => {
      setInfo({ ...info, rev: result.round_rev, progress: result.progress, challenge: result.next_challenge,
        attempts: [...info.attempts, result.attempt] })
      if (answer.kind === 'example' && result.attempt.verdict === 'pass') clearExample()
      if ('challenge_id' in answer && info.challenge && result.next_challenge?.challenge_id !== answer.challenge_id)
        drafts.delete(challengeKey(base, info.challenge))
    }, setError)
  }
  function verify() {
    try { attempt({ kind: 'example', input: integers(example, true) }) }
    catch (err) { setError(err) }
  }
  async function refreshRound() {
    setRefreshing(true)
    setRefreshError(undefined)
    try {
      setInfo(await api<Learning>(base))
    } catch (failure) { setRefreshError(failure) }
    finally { setRefreshing(false) }
  }
  function explain() {
    setError(undefined)
    setNote(note)
    const body: ExplainRequest = { round_rev: info.rev, text: note.trim() }
    write<Explanation>(textKey, body, () => {
      setExplaining(false)
      clearNote()
      toast('自述已提交，等待教师确认')
      void refreshRound()
    }, setError)
  }
  if (info.archived) return null
  if (refreshing || refreshError != null) return <section className="panel stack">
    <h2>学习轮次</h2>
    <p role="status">{refreshing ? '正在读取最新学习轮次…' : '自述已提交，请重新读取学习轮次后继续。'}</p>
    <ErrorNotice error={refreshError} onRetry={refreshRound} />
  </section>
  return <section className="panel stack">
    <div className="between">
      <div className="row"><Icon name="book" /><h2>学习轮次</h2></div>
      <small>对照{info.old_submission_id ? '此前未通过的代码' : '题目初始代码'}</small>
    </div>
    <div className="row">
      <Badge tone={progress.fix === 'passed' ? 'good' : 'warn'}>订正原题 · {stages[progress.fix]}</Badge>
      <Badge tone={progress.predict_example === 'passed' ? 'good' : 'neutral'}>预测与举例 · {stages[progress.predict_example]}</Badge>
      <Badge tone={progress.variant === 'passed' ? 'good' : 'neutral'}>变式题 · {stages[progress.variant]}</Badge>
      {onVariant && <button disabled={busy} onClick={onVariant}>前往变式题 <Icon name="right" /></button>}
    </div>
    {attempts[0] && <Evidence record={attempts[0]} />}
    {attempts.length > 1 && <details>
      <summary>更早的作答记录（{attempts.length - 1}）</summary>
      {attempts.slice(1).map(record => <Evidence key={record.attempt_id} record={record} />)}
    </details>}
    {canTry && info.challenge && <Prompt key={challengeKey(base, info.challenge)} question={info.challenge}
      busy={busy} submit={attempt} drafts={drafts} base={base} />}
    {canTry && !info.challenge && progress.predict_example === 'unavailable' && <p className="muted">本轮暂无新的追问。</p>}
    {canTry && !info.challenge && !['unavailable', 'disabled', 'passed'].includes(progress.predict_example) &&
      <div className="stu-box stack">
        <h3>自造反例</h3>
        <p>请构造一组旧代码出错、新代码正确的输入。使用 1 到 8 个整数，避开已展示的例子。</p>
        <div className="row">
          <input className="stu-choice mono" aria-label="自造反例" placeholder="整数列表" value={example}
            disabled={busy} onChange={e => setExample(e.target.value)} />
          <button className="primary" disabled={busy || !example.trim()} onClick={verify}>验证反例</button>
        </div>
      </div>}
    {!explaining && error != null && <ErrorNotice error={error} />}
    <div className="stu-line">
      <div className="between">
        <div className="row"><h3>修改自述</h3><Badge>{reviews[progress.explanation_state]}</Badge></div>
        <div className="row">
          {canTry && last && <button disabled={busy} onClick={() => attempt({ kind: 'recall', source_round_id: info.round_id })}>
            回看自述</button>}
          {editable && <button disabled={busy} onClick={() => { setError(undefined); setExplaining(true) }}>
            <Icon name="ink" />{last ? '修改自述' : '写下修改原因'}</button>}
        </div>
      </div>
      {last && <p className="stu-text">{last.text}</p>}
    </div>
    {explaining && <Dialog title="修改自述" onClose={() => { setExplaining(false); setError(undefined) }} busy={busy}>
      <div className="stack">
        <label>你改了什么，为什么这样改？
          <textarea rows={4} maxLength={120} disabled={busy} value={note}
            onChange={e => setNote(e.target.value)} />
        </label>
        <p className="muted">提交后由任课教师确认，历史自述会保留。</p>
        {error != null && <ErrorNotice error={error} />}
        <div className="between"><small>{note.length} / 120</small>
          <button className="primary" disabled={busy || !note.trim()} onClick={explain}>提交自述</button></div>
      </div>
    </Dialog>}
  </section>
}
