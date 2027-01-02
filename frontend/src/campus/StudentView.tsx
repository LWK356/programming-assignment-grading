import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { api, ApiError, url } from './api'
import type {
  Archive, Assignment, CampusInbox, CampusPage, CampusSubmission, ClassCards, Learning,
  Me, Mine, Progress, Receipt, Support,
} from './types'
import { Badge, EmptyState, ErrorNotice, fmt, Icon, Segmented } from './ui'
import { Assistance, LearningPanel, type StudentAction } from './StudentLearning'
import StudentEditor from './StudentEditor'
import './student.css'

// Each selection owns its response. A slow request from the previous selection cannot replace it.
function Read<T>({ path, children, fallback }: { path: string; children: (data: T) => ReactNode; fallback?: ReactNode }) {
  const [request, retry] = useState(0)
  const [result, setResult] = useState<{ path: string; data: T } | { path: string; error: unknown }>()
  useEffect(() => {
    let live = true
    api<T>(path).then(data => { if (live) setResult({ path, data }) },
      error => { if (live) setResult({ path, error }) })
    return () => { live = false }
  }, [path, request])
  if (result?.path !== path) return <>{fallback}<p className="muted" role="status">正在读取…</p></>
  if ('error' in result) return <>{fallback}<ErrorNotice error={result.error} onRetry={() => {
    setResult(undefined)
    retry(x => x + 1)
  }} /></>
  return children(result.data)
}

function Inbox({ initial, archive, invalidate }: { initial: CampusInbox; archive: Archive; invalidate: () => void }) {
  const [mail, setMail] = useState(initial)
  const [reading, setReading] = useState('')
  const [error, setError] = useState<unknown>()
  async function read(id: string) {
    setReading(id)
    setError(undefined)
    try {
      const result = await api<Receipt>('v1/me/inbox/' + id + '/read', {})
      setMail(prev => ({
        ...prev, unread: Math.max(0, prev.unread - 1),
        items: prev.items.map(x => x.decision_id === result.decision_id ? { ...x, read: result.read } : x),
      }))
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) invalidate()
      else setError(e)
    } finally { setReading('') }
  }
  return <section className="panel stack">
    <div className="between"><h2>收件箱与答疑</h2><Badge tone={mail.unread ? 'info' : 'neutral'}>{mail.unread} 条未读</Badge></div>
    {error != null && <ErrorNotice error={error} />}
    {!mail.enabled ? <EmptyState>收件箱暂未开放</EmptyState> : !mail.items.length ?
      <EmptyState>暂无消息</EmptyState> : mail.items.map(x => {
        const grade = archive.items.find(g => g.item_id === x.item_id)
        return <article key={x.decision_id} className="stu-line">
          <div className="between">
            <div className="row">
              {'question' in x ? <Badge>教师答疑</Badge> : <Badge tone="good">正式成绩 · {x.final_score} 分</Badge>}
              <strong>{grade ? grade.title + ' · ' + grade.code : '作业 #' + x.assignment_id.slice(-6).toUpperCase()}</strong>
              <small>{fmt(x.created_at)}</small>
            </div>
            {x.read ? <small>已读</small> : <button className="small" disabled={!!reading} onClick={() => read(x.decision_id)}>
              {reading === x.decision_id ? '正在标记…' : '标为已读'}</button>}
          </div>
          {'question' in x && <p className="muted stu-text">我问　{x.question}</p>}
          <p className="stu-text">{x.comment}</p>
        </article>
      })}
  </section>
}

function Feedback() {
  // A withdrawn decision invalidates both representations. Never render a mix of generations.
  const [request, setRequest] = useState(0)
  const [unavailable, setUnavailable] = useState(false)
  const [data, setData] = useState<{ archive: Archive; mail: CampusInbox }>()
  const [error, setError] = useState<unknown>()
  function refresh() {
    setData(undefined)
    setError(undefined)
    setRequest(n => n + 1)
  }
  useEffect(() => {
    let live = true
    Promise.all([api<Archive>('v1/me/archive'), api<CampusInbox>('v1/me/inbox')]).then(
      ([archive, mail]) => { if (live) setData({ archive, mail }) },
      failure => { if (live) setError(failure) },
    )
    return () => { live = false }
  }, [request])
  const notice = unavailable && <p role="alert" className="notice">该内容已不可用，请以最新的收件箱和成绩档案为准。</p>
  if (!data) return <>{notice}{error != null ? <ErrorNotice error={error} onRetry={refresh} /> :
    <p className="muted" role="status">正在读取…</p>}</>
  const { archive, mail } = data
  return <>
    {notice}
    <section className="panel stack">
      <div className="between"><h2>我的正式成绩</h2><small>含转班前作业，每题只显示当前有效的成绩与评语。</small></div>
      {!archive.items.length ? <EmptyState>暂无已发布成绩</EmptyState> :
        <div className="table-wrap"><table className="stu-table stu-archive">
          <thead><tr><th>课程班级</th><th>作业</th><th>题号</th><th>成绩</th><th>教师评语</th><th>发布时间</th></tr></thead>
          <tbody>{archive.items.map(x => <tr key={x.item_id}>
            <td>{x.class_label}</td><td>{x.title}<small> #{x.assignment_id.slice(-6).toUpperCase()}</small></td>
            <td className="mono">{x.code}</td><td><strong>{x.score} 分</strong></td>
            <td className="stu-text">{x.comment || '—'}</td><td>{fmt(x.at)}</td>
          </tr>)}</tbody>
        </table></div>}
    </section>
    <Inbox initial={mail} archive={archive} invalidate={() => { setUnavailable(true); refresh() }} />
  </>
}

type ItemMemory = {
  classId: string
  title: string
  drafts: StudentAction['drafts']
  copies: StudentAction['drafts'][]
  retries: Map<string, { body: string; key: string }>
}

function DraftCopies({ memory }: { memory: ItemMemory }) {
  return <details className="panel">
    <summary>冲突前的输入（只读） · {memory.title}</summary>
    {memory.copies.map((copy, i) => <div key={i} className="stu-line">
      {memory.copies.length > 1 && <small>第 {i + 1} 份副本</small>}
      {[...copy].map(([key, draft]) => <div key={key}>
        <strong>{draft.label}</strong>
        <p className="stu-text mono">{draft.display || draft.value || '（空）'}</p>
      </div>)}
    </div>)}
  </details>
}

type WorkProps = {
  actionFor: (item: Assignment['items'][number]) => StudentAction
  work: Assignment
  selectors: ReactNode
  classId: string
  remember: (classId: string, assignmentId: string, itemId: string) => void
  itemId: string
  selectItem: (id: string) => void
  reload: () => void
}

function Work({ work, selectors, classId, remember, itemId, selectItem, reload, actionFor }: WorkProps) {
  const item = work.items.find(x => x.item_id === itemId) ?? work.items[0]
  // Keep the selected instance after a refresh even if a newly assigned task becomes the first option.
  useEffect(() => {
    remember(classId, work.assignment_id, item?.item_id ?? '')
  }, [classId, work.assignment_id, item?.item_id, remember])
  if (!item) return <><div className="stu-filters">{selectors}</div><EmptyState>此作业暂无题目。</EmptyState></>
  const action = actionFor(item)
  const originals = work.items.filter(x => x.kind === 'original')
  const done = originals.filter(x => x.remaining_attempts < work.max_attempts).length
  const editable = work.state === 'open'
  const path = 'v1/items/' + item.item_id
  function editor(page: CampusPage, progress: Progress, latest: CampusSubmission | null) {
    const roundId = progress.items.find(x => x.item_id === (item.parent_item_id ?? item.item_id))?.round_id
    const original = item.kind === 'original'
    return <>
      <StudentEditor {...action} item={item} note={work.note} editable={editable} page={page} latest={latest}
        parentRound={item.parent_item_id ? roundId : null} reload={reload} />
      {original && latest && (item.hint_limit > 0 || item.ask_enabled) &&
        <Read<Support> path={'v1/submissions/' + latest.submission_id + '/support'}>{support =>
          <Assistance {...action} initial={support} submissionId={latest.submission_id} item={item}
            passed={latest.status === 'passed'} editable={editable} />}
        </Read>}
      {original && latest && roundId &&
        <Read<Learning> path={'v1/learning-rounds/' + roundId}>{info => {
          const variant = work.items.find(x => x.item_id === info.variant_item_id)
          return info.new_submission_id === latest.submission_id && <LearningPanel {...action}
            initial={info} editable={editable} onVariant={variant ? () => selectItem(variant.item_id) : undefined} />
        }}</Read>}
    </>
  }
  return <>
    <div className="between">
      <h1 className="page-title">我的作业</h1>
      <div className="row">
        <Badge tone={done === originals.length ? 'good' : 'neutral'}>已交 {done}/{originals.length} 题</Badge>
        <small>{done === originals.length ? '已交齐' : '尚未交齐'} · 只计原题</small>
        <small>{editable ? '截止于 ' + fmt(work.due_at) : '已截止'}</small>
        {item.parent_item_id && <button disabled={action.busy} onClick={() => selectItem(item.parent_item_id!)}>返回原题</button>}
      </div>
    </div>
    <section className="panel stu-filters">
      {selectors}
      <label>题目
        <select value={item.item_id} disabled={action.busy} onChange={e => selectItem(e.target.value)}>
          {work.items.map(x => <option key={x.item_id} value={x.item_id}>
            {x.code} · {x.title}{x.kind === 'variant' ? '（变式）' : ''}
          </option>)}
        </select>
      </label>
    </section>
    <Read<Progress> path={'v1/assignments/' + work.assignment_id + '/progress'}>{progress =>
      <Read<CampusPage> key={item.item_id} path={path + '/submissions?limit=100'}>{page =>
        page.items.length ? <Read<CampusSubmission> path={'v1/submissions/' + page.items[0].submission_id}>
          {latest => editor(page, progress, latest)}</Read> : editor(page, progress, null)
      }</Read>
    }</Read>
  </>
}

export default function StudentView({ me }: { me: Me }) {
  const [tab, setTab] = useState('我的作业')
  const [group, setGroup] = useState('')
  const [assignment, setAssignment] = useState('')
  const [itemId, setItem] = useState('')
  const [version, setVersion] = useState(0)
  const [busy, setBusy] = useState(false)
  const [conflict, setConflict] = useState<{ classId: string; error: ApiError }>()
  const [memories] = useState(() => new Map<string, ItemMemory>())
  const [courses, setCourses] = useState<{ version: number; data?: Mine; error?: unknown }>()
  const denied = useRef(-1)
  const previousGroups = useRef(me.teaching_classes)
  const discard = useCallback((removed: (classId: string) => boolean) => {
    for (const [key, memory] of memories) {
      if (removed(memory.classId)) memories.delete(key)
    }
    setConflict(old => old && removed(old.classId) ? undefined : old)
  }, [memories])

  // /auth/me can confirm a removal before /courses responds, even if that request later fails.
  useLayoutEffect(() => {
    const current = new Set(me.teaching_classes.map(g => g.class_id))
    const lost = new Set(previousGroups.current.map(g => g.class_id).filter(id => !current.has(id)))
    previousGroups.current = me.teaching_classes
    if (!lost.size) return
    discard(id => lost.has(id))
    setCourses(old => old?.data ? {
      ...old, data: { items: old.data.items.filter(g => !lost.has(g.class_id)) },
    } : old)
  }, [me.teaching_classes, discard])

  // Reconcile memberships even on the feedback tab. Background checks leave the current editor mounted.
  useEffect(() => {
    if (denied.current === version) return // A 403 may itself trigger another identity check.
    let live = true
    api<Mine>('v1/courses').then(data => {
      if (!live) return
      const allowed = new Set(data.items.map(x => x.class_id))
      discard(id => !allowed.has(id))
      setCourses({ version, data })
    }, error => {
      if (!live) return
      if (error instanceof ApiError && error.status === 403) {
        denied.current = version
        discard(() => true)
        setCourses({ version, error })
      } else {
        setCourses(old => old?.version === version && old.data ? old : { version, error })
      }
    })
    return () => { live = false }
  }, [me, version, discard])
  const writing = useRef(false)
  const remember = useCallback((classId: string, assignmentId: string, selectedId: string) => {
    setGroup(classId)
    setAssignment(assignmentId)
    setItem(selectedId)
  }, [])
  function reload() { setVersion(v => v + 1) }
  function selectItem(id: string) { setItem(id); setConflict(undefined) }

  function actionFor(classId: string, work: Assignment, item: Assignment['items'][number]): StudentAction {
    const id = classId + '/' + work.assignment_id + '/' + item.item_id
    if (!memories.has(id)) memories.set(id, {
      classId, title: work.title + ' · ' + item.code,
      drafts: new Map(), copies: [], retries: new Map(),
    })
    const memory = memories.get(id)!
    return { busy, drafts: memory.drafts, write: (...args) => write(id, memory, ...args) }
  }
  async function write<T>(id: string, memory: ItemMemory, path: string, body: object,
    accept: (result: T) => void, reject: (error: unknown) => void) {
    if (writing.current || memories.get(id) !== memory) return
    const { retries, drafts, copies } = memory
    writing.current = true
    setBusy(true)
    setConflict(undefined)
    try {
      // Only a retry of an uncertain request, with identical content in this session, can reuse its key.
      const previous = retries.get(path)
      const content = JSON.stringify(body)
      const key = previous?.body === content ? previous.key : crypto.randomUUID()
      retries.set(path, { body: content, key })
      const result = await api<T>(path, body, 'POST', key)
      if (memories.get(id) !== memory) return
      retries.delete(path)
      accept(result)
    } catch (e) {
      if (memories.get(id) !== memory) return
      if (e instanceof ApiError && !e.retryable) retries.delete(path)
      if (e instanceof ApiError && e.status === 409) {
        // Copies stay readable even when the assignment, submission, round or challenge disappears.
        const duplicate = copies.some(copy => copy.size === drafts.size &&
          [...drafts].every(([key, draft]) => copy.get(key)?.value === draft.value && copy.get(key)?.label === draft.label))
        if (drafts.size && !duplicate) copies.push(new Map(drafts))
        setConflict({ classId: memory.classId, error: e })
        reload()
      } else reject(e)
    } finally { writing.current = false; setBusy(false) }
  }
  return <div className="stack stu-view">
    <div className="between">
      <Segmented options={['我的作业', '成绩与反馈']} value={tab}
        onChange={value => {
          if (busy || value === tab) return
          setTab(value)
          setConflict(undefined)
          if (value === '我的作业') reload()
        }} />
      <button disabled={busy} onClick={() => { setConflict(undefined); reload() }}><Icon name="refresh" />刷新</button>
    </div>
    {tab === '成绩与反馈' && <h1 className="page-title">{tab}</h1>}
    {conflict && <div className="stack" role="alert">
      <ErrorNotice error={conflict.error} />
      <p>已请求刷新作业，当前账号的草稿已保留。请核对最新题目和提交记录后再操作。</p>
    </div>}
    <div key={me.user_id + '/' + version} className="stack">
      {tab === '成绩与反馈' ? <Feedback /> : assignments()}
    </div>
  </div>

  function assignments() {
    if (courses?.version !== version) return <p className="muted" role="status">正在读取…</p>
    if (!courses.data) return <ErrorNotice error={courses.error} onRetry={reload} />
    const groups = courses.data
    const course = groups.items.find(x => x.class_id === group) ?? groups.items[0]
    if (!course) return <EmptyState>暂无在读班级。转班前的记录可在「成绩与反馈」中查看。</EmptyState>
    const path = url('v1/courses/' + course.course_id + '/assignments', { class_id: course.class_id })
    const chooseClass = <label>课程与班级
      <select value={course.class_id} disabled={busy}
        onChange={e => { setGroup(e.target.value); setAssignment(''); selectItem('') }}>
        {groups.items.map(x => <option key={x.class_id} value={x.class_id}>{x.class_label} · {x.term}</option>)}
      </select>
    </label>
    return <>
      {[...memories].map(([key, memory]) => memory.classId === course.class_id && memory.copies.length > 0 &&
        <DraftCopies key={key} memory={memory} />)}
      <Read<ClassCards> path={path} fallback={chooseClass}>{cards => {
        const card = cards.items.find(x => x.assignment_id === assignment) ?? cards.items[0]
        if (!card) return <>{chooseClass}<EmptyState>本班暂无已派发给你的作业。</EmptyState></>
        const selectors = <>
          {chooseClass}
          <label>作业
            <select value={card.assignment_id} disabled={busy}
              onChange={e => { setAssignment(e.target.value); selectItem('') }}>
              {cards.items.map(x => <option key={x.assignment_id} value={x.assignment_id}>
                {x.title} · #{x.assignment_id.slice(-6).toUpperCase()}{x.state === 'closed' ? '（已截止）' : ''}
              </option>)}
            </select>
          </label>
        </>
        return <Read<Assignment> path={'v1/assignments/' + card.assignment_id}
          fallback={<div className="panel stu-filters">{selectors}</div>}>{work =>
          <Work work={work} selectors={selectors} classId={course.class_id} remember={remember} itemId={itemId}
            selectItem={selectItem} reload={reload} actionFor={item => actionFor(course.class_id, work, item)} />
        }</Read>
      }}</Read>
    </>
  }
}
