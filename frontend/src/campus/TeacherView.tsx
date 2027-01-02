import { useEffect, useState, type ReactNode } from 'react'
import { api, ApiError, isUncertain, refreshMe, url } from './api'
import type { Expected, Group, Issued, Issue, Me, MyWork, Queue, Roster, Statement, Supplement, Reply, Review } from './types'
import { Badge, CodeBlock, Dialog, EmptyState, ErrorNotice, Icon, Segmented, StatCard, fmt, toast } from './ui'
import { ImportHelp, PendingWrite, TeacherGrading, type Choice, type Drafts } from './TeacherGrading'
import './teacher.css'

import Inspection from '../inspection/main'
import Insights from './Insights'

const tabs = ['课程与班级', '作业批改', '学生求助', '学情分析', '新题质检']
const short = (id: string) => '#' + id.slice(-6).toUpperCase()

export default function TeacherView({ me }: { me: Me }) {
  const [tab, setTab] = useState(tabs[0])
  const groups = me.teaching_classes
  const [classId, setClassId] = useState(groups[0]?.class_id ?? '')
  const [revision, setRevision] = useState(0)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<unknown>()
  const group = groups.find(x => x.class_id === classId) ?? groups[0]
  useEffect(() => { setClassId(group?.class_id ?? '') }, [group?.class_id])

  async function refresh() {
    setRefreshing(true)
    setError(undefined)
    try {
      await refreshMe()
      setRevision(v => v + 1)
    } catch (e) { setError(e) }
    finally { setRefreshing(false) }
  }
  return <div className="stack tch-workspace">
    <div className="between">
      <Segmented options={tabs} value={tab} onChange={setTab} />
      <div className="row">
        {group && tab !== tabs[4] && <select aria-label="任教班级" disabled={refreshing} value={group.class_id} onChange={e => setClassId(e.target.value)}>
          {groups.map(g => <option key={g.class_id} value={g.class_id}>{g.title} · {g.label} · {g.term}</option>)}
        </select>}
        {tab !== tabs[4] && <button disabled={refreshing} onClick={refresh}><Icon name="refresh" />刷新</button>}
      </div>
    </div>
    <ErrorNotice error={error} onRetry={refresh}/>
    {refreshing && <p role="status">正在更新任教班级…</p>}
    {tab === tabs[4] && <section className="inspection"><Inspection/></section>}
    {!group && tab !== tabs[4] && <EmptyState>暂无任教班级，请联系管理员分配。{tab === tabs[1] && <ImportHelp/>}</EmptyState>}
    {groups.map(g => <ClassWork key={g.class_id} group={g} tab={g === group ? tab : ''} revision={revision}
      goGrade={() => setTab(tabs[1])}/>)}
  </div>
}

// Keep in-memory work scoped to each authorized class. Removing a class disposes only its drafts.
function ClassWork({ group, tab, revision, goGrade }: {
  group: Group, tab: string, revision: number, goGrade: () => void
}) {
  const [choice, setChoice] = useState<Choice>({ assignment: '', book: '' })
  const [drafts, setDrafts] = useState<Drafts>({})
  const [replies, setReplies] = useState<Record<string, string>>({})
  if (!tab || tab === tabs[4]) return null
  if (tab === tabs[3]) return <Insights key={revision} group={group} onGrade={assignment => {
    setChoice({ assignment, book: '' })
    goGrade()
  }}/>
  if (tab === tabs[0]) return <Classroom refreshVersion={revision} group={group} onGrade={assignment => {
    setChoice({ assignment, book: '' })
    goGrade()
  }}/>
  if (tab === tabs[1]) return <TeacherGrading group={group} choice={choice} setChoice={setChoice}
    drafts={drafts} setDrafts={setDrafts} refreshVersion={revision}/>
  return <FollowUp refreshVersion={revision} group={group} replies={replies} write={(id, value) => setReplies(prev => ({ ...prev, [id]: value }))}/>
}

function total(n: number, visible: number) {
  return <>{n}{n !== visible && <small>可见 {visible}</small>}</>
}

function Classroom({ group, onGrade, refreshVersion }: { group: Group, onGrade: (id: string) => void, refreshVersion: number }) {
  const path = 'teacher/classes/' + group.class_id
  const [data, setData] = useState<[Roster, MyWork]>()
  const [error, setError] = useState<unknown>()
  const [revision, setRevision] = useState(0)
  const [modal, setModal] = useState<'new' | Issued>()
  const [pendingTitle, setPendingTitle] = useState('')
  const refresh = () => setRevision(x => x + 1)
  function checkAssignments() {
    setModal(undefined)
    setData(undefined)
    setPendingTitle('')
    refresh()
  }

  useEffect(() => {
    let active = true
    setError(undefined)
    Promise.all([api<Roster>(path + '/members'), api<MyWork>(path + '/assignments')])
      .then(out => { if (active) setData(out) })
      .catch(e => { if (active) setError(e) })
    return () => { active = false }
  }, [path, revision, refreshVersion])

  if (error) return <ErrorNotice error={error} onRetry={refresh}/>
  if (!data) return <p role="status">正在读取班级数据…</p>
  const [members, assignments] = data
  const items = assignments.items
  const students = members.items.filter(m => m.kind === 'student' && !m.ended_at)
  const sum = (k: 'completed' | 'expected' | 'submissions') => items.reduce((n, item) => n + item[k], 0)
  const pending = pendingTitle && <PendingWrite subject={'作业「' + pendingTitle + '」的派发记录'} check={checkAssignments}/>
  return <div className="stack">
    <div className="between"><div><h1 className="page-title">{group.label}</h1><small>{group.title} · {group.term} · {group.class_code}</small></div>
      <button className="primary" disabled={!!pendingTitle} onClick={() => setModal('new')}><Icon name="plus" />开放新练习</button>
    </div>
    {!modal && pending}
    <div className="stats">
      <StatCard label="当前在读" value={students.length} />
      <StatCard label="班级作业" value={items.length} />
      <StatCard label="交齐人次 / 应交人次" value={sum('completed') + ' / ' + sum('expected')} />
      <StatCard label="原稿总数" value={sum('submissions')} />
    </div>
    <section className="panel stack">
      <h2>班内作业</h2>
      {items.length ? <div className="table-wrap"><table className="tch-assignments"><thead><tr>
        {['作业名称','原题','应交','已交','交齐','原稿数','截止时间','操作'].map(t => <th key={t}>{t}</th>)}
      </tr></thead><tbody>{items.map(x => <tr key={x.assignment_id}>
        <td><strong>{x.title}</strong><small className="mono">{short(x.assignment_id)}</small></td>
        <td data-label="原题">{x.required_items}</td><td data-label="应交">{total(x.expected, x.visible_expected)}</td>
        <td data-label="已交"><div className="ratio">{total(x.submitted, x.visible_submitted)}
          <progress max={x.expected || 1} value={x.submitted} aria-label="已交占比"/></div></td><td data-label="交齐">{total(x.completed, x.visible_completed)}</td>
        <td data-label="原稿数">{x.submissions}</td><td data-label="截止时间">{fmt(x.due_at)}</td>
        <td><div className="row"><button className="small" onClick={() => setModal(x)}>应交名单</button>
          <button className="small primary" disabled={!x.submissions} onClick={() => onGrade(x.assignment_id)}>去批改</button></div></td>
      </tr>)}</tbody></table></div> : <EmptyState>本班还没有作业。</EmptyState>}
      <small>提交任一原题计为已交，提交全部原题计为交齐。转出本校后仍保留派发统计，可见人数可能减少。</small>
    </section>
    <section className="panel stack">
      <h2>在读名册</h2>
      {students.length ? <div className="table-wrap"><table><thead><tr><th>姓名</th><th>学号</th><th>入班日期</th></tr></thead>
        <tbody>{students.map(m => <tr key={m.membership_id}><td>{m.display_name}</td><td className="mono">{m.account}</td><td>{m.started_at.slice(0,10)}</td></tr>)}</tbody>
      </table></div> : <EmptyState>本班暂无在读学生。</EmptyState>}
    </section>
    {modal === 'new' ? <Practice group={group} onClose={() => setModal(undefined)} done={() => { setModal(undefined); refresh() }}
      pending={pending} onUncertain={setPendingTitle} />
    : modal && <RosterDialog item={modal} group={group} onClose={() => setModal(undefined)} done={refresh} />}
  </div>
}

function Practice({ group, onClose, done, pending, onUncertain }: {
  group: Group, onClose: () => void, done: () => void, pending: ReactNode, onUncertain: (title: string) => void
}) {
  const [form, setForm] = useState<Issue>({ title: '', template: 'A3', days: 30, max_attempts: 10, confirm: true })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  return <Dialog title="开放新练习" onClose={onClose} busy={busy}>
    <form className="stack" onSubmit={async e => {
      e.preventDefault()
      if (busy || pending || !form.title.trim()) return
      setBusy(true)
      setError(undefined)
      try {
        await api<Issued>('teacher/classes/' + group.class_id + '/assignments', { ...form, title: form.title.trim() })
        done()
        toast('练习已开放')
      } catch (e) {
        if (isUncertain(e)) onUncertain(form.title.trim())
        else setError(e)
      } finally { setBusy(false) }
    }}>
      <p>向 {group.label} 当前在读学生派发，后续入班的学生需单独补派。</p>
      <label>作业名称<input required maxLength={50} value={form.title} onChange={e => setForm({ ...form, title: e.target.value })} placeholder="例如，条件与循环" /></label>
      <label>练习内容<select value={form.template} onChange={e => setForm({ ...form, template: e.target.value === 'A4' ? 'A4' : 'A3' })}>
        <option value="A3">Q01 统计及格人数</option><option value="A4">Q02 / Q03 累加与取模</option>
      </select></label>
      <div className="tch-pair">
        <label>开放天数<input type="number" min={1} max={365} required value={form.days ?? ''} onChange={e => setForm({ ...form, days: Number(e.target.value) || undefined })} /></label>
        <label>每题提交上限<input type="number" min={1} max={100} required value={form.max_attempts ?? ''} onChange={e => setForm({ ...form, max_attempts: Number(e.target.value) || undefined })} /></label>
      </div>
      <ErrorNotice error={error}/>
      {pending}
      <button className="primary" disabled={busy || !!pending || !form.title.trim()}>确认开放</button>
    </form>
  </Dialog>
}

function RosterDialog({ group, item, onClose, done }: { group: Group, item: Issued, onClose: () => void, done: () => void }) {
  const path = 'teacher/assignments/' + item.assignment_id
  const [data, setData] = useState<[Expected, Roster]>()
  const [revision, setRevision] = useState(0)
  const [selected, setSelected] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  const reload = () => { setSelected(''); setData(undefined); setRevision(x => x + 1) }
  useEffect(() => {
    let active = true
    setError(undefined)
    Promise.all([api<Expected>(path + '/roster'), api<Roster>('teacher/classes/' + group.class_id + '/members')])
      .then(next => { if (active) setData(next) })
      .catch(e => { if (active) setError(e) })
    return () => { active = false }
  }, [revision, path, group.class_id])
  const late = data?.[1].items.filter(m => m.kind === 'student' && !m.ended_at && !data[0].items.some(p => p.user_id === m.user_id))
  const student = late?.find(m => m.user_id === selected)
  return <Dialog title="应交名单" wide busy={busy} onClose={onClose}>
    <div className="stack">
      <p>{group.label} · {item.title} · {short(item.assignment_id)}</p>
      {data && isUncertain(error) ? <PendingWrite subject="应交名单中的补派记录" check={reload}/>
        : error ? <ErrorNotice error={error} onRetry={reload}/> : !data ? <p role="status">正在读取名单…</p> : <>
        <div className="table-wrap"><table><thead><tr><th>学生</th><th>评阅编号</th><th>已交原题</th><th>原稿数</th></tr></thead>
          <tbody>{data[0].items.map(x => <tr key={x.user_id}>
            <td>{x.display_name}{!x.enrolled && '（已调离）'}<small>{x.account}</small></td>
            <td className="mono">{x.review_code}</td><td>{x.submitted_items} / {item.required_items}</td><td>{x.originals}</td>
          </tr>)}</tbody></table></div>
        {!data[0].items.length && <EmptyState>暂无可查看的应交学生。</EmptyState>}
        <h3>新入班学生</h3>
        {late?.length ? <div className="between"><select aria-label="待补派学生" value={selected} onChange={e => setSelected(e.target.value)}>
          <option value="">选择待补派学生</option>{late.map(m => <option key={m.user_id} value={m.user_id}>{m.display_name} · {m.account}</option>)}
        </select>
        <button className="primary" disabled={!student || busy} onClick={async () => {
          if (!student || busy) return
          setBusy(true)
          try {
            await api<Issued>(path + '/supplement', { user_id: student.user_id, confirm: true } satisfies Supplement)
            toast('补派成功')
            done()
            reload()
          } catch (e) { setError(e) }
          finally { setBusy(false) }
        }}>确认补派{student ? '给 ' + student.display_name : ''}</button></div> : <small>没有需要补派的学生。</small>}
      </>}
    </div>
  </Dialog>
}

const states = { pending: '待确认', confirmed: '已确认', revoked: '已撤销' }
type FollowProps = { group: Group, refreshVersion: number, replies: Record<string, string>, write: (id: string, value: string) => void }

function FollowUp({ group, refreshVersion, replies, write }: FollowProps) {
  const [data, setData] = useState<Queue>()
  const [error, setError] = useState<unknown>()
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0)
  const [review, setReview] = useState<Statement>()
  const [failure, setFailure] = useState<unknown>()
  const blocked = failure instanceof ApiError && [403, 404, 409].includes(failure.status)
  const reload = () => { setData(undefined); setReview(undefined); setFailure(undefined); setRevision(v => v + 1) }
  useEffect(() => {
    let active = true
    setError(undefined)
    setFailure(undefined)
    setReview(undefined)
    setData(undefined)
    api<Queue>(url('teacher/follow-up', { class_id: group.class_id }))
      .then(next => { if (active) setData(next) })
      .catch(e => { if (active) setError(e) })
    return () => { active = false }
  }, [group.class_id, revision, refreshVersion])

  async function send(path: string, body: Reply | Review) {
    if (busy || blocked) return
    setBusy(true)
    setFailure(undefined)
    try {
      await api(path, body)
      if ('help_id' in body) write(body.help_id, '')
      toast('已处理')
      reload()
    } catch (e) { setFailure(e) }
    finally { setBusy(false) }
  }
  if (error) return <ErrorNotice error={error} onRetry={reload}/>
  if (!data) return <p role="status">正在读取学生求助…</p>
  const action = review?.state === 'confirmed' ? '撤销确认' : '确认自述'
  return <div className="stack">
    <div><h1 className="page-title">学生求助</h1><small>{group.label} · 包含在本班提出、调班后仍待回复的问题。</small></div>
    {!review && <ErrorNotice error={failure} onRetry={reload}/>}
    {blocked && !review && <small>请重新加载后核对最新记录，待答复的输入会保留在当前页面。</small>}
    <h2>待回答求助 · {data.questions.length}</h2>
    {!data.questions.length && <EmptyState>暂无待回答的求助。</EmptyState>}
    {data.questions.map(x => <article key={x.help_id} className="panel stack">
      <div className="between"><h3>{x.title} · {x.sid} · 第 {x.attempt_no} 稿</h3><small>{x.suite_id} · {fmt(x.created_at)}</small></div>
      <div className="tch-pair"><CodeBlock code={x.source}/><div className="stack">
        <p className="tch-text">{x.text}</p>
        <label>回复学生<textarea rows={3} value={replies[x.help_id] ?? ''} disabled={busy} onChange={e => write(x.help_id, e.target.value)} maxLength={500}/></label>
        <div className="row"><button className="primary" disabled={busy || blocked || !replies[x.help_id]?.trim()} onClick={() => send('teacher/reply', {
          submission_id: x.submission_id, help_id: x.help_id, confirm: true, text: replies[x.help_id].trim(),
        })}>发送回复</button></div>
      </div></div>
    </article>)}
    <h2>最新自述 · {data.explanations.length}</h2>
    {!data.explanations.length && <EmptyState>暂无学生自述。</EmptyState>}
    {data.explanations.map(x => <article className="panel stack" key={x.explanation_id}>
      <div className="between"><h3>{x.title} · {x.sid} · 第 {x.attempt_no} 稿</h3><Badge tone={x.state === 'confirmed' ? 'good' : 'neutral'}>{states[x.state]}</Badge></div>
      <small>{fmt(x.created_at)} · {x.suite_id}</small>
      <p className="tch-text">{x.text}</p>
      <div className="tch-pair"><div className="stack"><h3>{x.from_starter ? '初始代码' : '此前原稿'}</h3><CodeBlock code={x.old_source}/></div>
        <div className="stack"><h3>修改后</h3><CodeBlock code={x.source}/></div></div>
      <div className="row"><button disabled={busy || blocked} onClick={() => { setFailure(undefined); setReview(x) }}>{x.state === 'confirmed' ? '撤销确认' : '确认自述'}</button></div>
    </article>)}
    {review && <Dialog title={action} busy={busy} onClose={() => { setReview(undefined); if (!blocked) setFailure(undefined) }}>
      <div className="stack"><strong>{review.title} · {review.sid} · 第 {review.attempt_no} 稿</strong>
        <p className="tch-text">{review.text}</p>
        <small>只改变自述的人工确认状态，自动验证和成绩均不受影响。</small>
        {failure ? <ErrorNotice error={failure} onRetry={reload}/> : <button className={review.state === 'confirmed' ? 'danger' : 'primary'} disabled={busy}
          onClick={() => send('teacher/review-explanation', { submission_id: review.submission_id, explanation_id: review.explanation_id,
            review_rev: review.review_rev, action: review.state === 'confirmed' ? 'revoke' : 'confirm', confirm: true })}>{action}</button>}
      </div>
    </Dialog>}
  </div>
}
