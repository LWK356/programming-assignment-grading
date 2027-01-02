import { useEffect, useRef, useState, type Dispatch, type SetStateAction } from 'react'
import { api, ApiError, isUncertain } from './api'
import type {
  Catalogue, CatalogueRow, Expected, Export, Grade, Group, Plan, PlanResponse, Publish, Release, Save,
  Saved, Status, Suggest, Suggestion, VisibleBook, Withdraw,
} from './types'
import { Badge, CodeBlock, Dialog, EmptyState, ErrorNotice, Icon, StatCard, fmt, toast } from './ui'
import {
  Candidate, Evidence, hasPassed, identity, probeLabel, RepairDialog, ScanDialog, scanLabel, warning,
  type Passed, type Run, type Trial,
} from './TeacherEvidence'

type Mark = { score: string, comment: string, base: string }
// trial 是最近一次试改，candidate 是最近一份通过复验的模型候选。手动复验不会冲掉后者。
export type Drafts = Record<string, { mark?: Mark, code?: string, probes?: string, trial?: Trial, candidate?: Passed }>
export type Choice = { assignment: string, book: string, selected?: string }
type Props = {
  group: Group
  refreshVersion: number
  choice: Choice
  setChoice: (choice: Choice) => void
  drafts: Drafts
  setDrafts: Dispatch<SetStateAction<Drafts>>
}
const short = (id: string) => '#' + id.slice(-6).toUpperCase()
const resultLabel = { passed: '通过', needs_fix: '待修改', review_required: '待复核' }
const resultTone = { passed: 'good', needs_fix: 'bad', review_required: 'warn' } as const
const commentFits = (comment: string) => Array.from(comment).length <= 1200

export function ImportHelp() {
  return <small>补测只提醒，教师确认发布后学生才能查看正式成绩。</small>
}

export function PendingWrite({ subject, check }: { subject: string, check: () => void }) {
  return <div className="tch-warning stack" role="alert">
    <strong>操作结果待确认</strong>
    <p>请先重新查询并核对{subject}，再决定是否重试。</p>
    <div><button type="button" className="small" onClick={check}><Icon name="refresh"/>重新查询</button></div>
  </div>
}

function download(data: Export, id: string) {
  const link = document.createElement('a')
  link.href = URL.createObjectURL(new Blob(['\uFEFF', data.csv], { type: 'text/csv;charset=utf-8' }))
  link.download = 'EduGrade-' + id + '.csv'
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 1000)
}

export function TeacherGrading({ group, choice, setChoice, drafts, setDrafts, refreshVersion }: Props) {
  const [books, setBooks] = useState<CatalogueRow[]>()
  const [revision, setRevision] = useState(0)
  const [error, setError] = useState<unknown>()
  const reload = () => { setBooks(undefined); setRevision(v => v + 1) }

  useEffect(() => {
    let active = true
    setError(undefined)
    api<Catalogue>('book/list', {}).then(data => {
      if (!active) return
      const rows = data.books.filter(x => x.class_id === group.class_id)
      setBooks(rows)
    }).catch(e => { if (active) setError(e) })
    return () => { active = false }
  }, [revision, group.class_id, refreshVersion])

  const assignments = Array.from(new Map(books?.map(x => [x.assignment_id, x])).values())
  const aid = choice.assignment || assignments[0]?.assignment_id
  const options = books?.filter(x => x.assignment_id === aid)
  const picked = choice.book ? options?.find(x => x.id === choice.book) : options?.[0]
  // Pin the book, including the initial default, before a later scan splits the group.
  useEffect(() => {
    if (picked && !choice.book) setChoice({ assignment: picked.assignment_id, book: picked.id })
  }, [picked, choice.book, setChoice])

  return <div className="stack">
    <div className="between">
      <h1 className="page-title">作业批改与质检</h1>
      <ImportHelp/>
    </div>
    {error ? <ErrorNotice error={error} onRetry={reload}/> : !books ? <p role="status">正在查找成绩册…</p>
      : !books.length ? <EmptyState>本班还没有可批改的原稿，学生正式提交后可在这里查看。</EmptyState>
      : <>
        <div className="tch-pair">
          <label>作业布置<select value={aid} onChange={e => setChoice({ assignment: e.target.value, book: '' })}>
            {!options?.length && <option value={aid}>原作业已不可用，请重新选择</option>}
            {assignments.map(x => <option key={x.assignment_id} value={x.assignment_id}>
              {x.assignment_title} · {short(x.assignment_id)} · {fmt(x.opens_at)} 开放
            </option>)}
          </select></label>
          <label>成绩册<select value={picked?.id ?? ''} onChange={e => setChoice({ assignment: aid, book: e.target.value })}>
            {!picked && <option value="">请重新选择成绩册</option>}
            {options?.map(x => <option key={x.id} value={x.id}>{x.title} · {x.n} 份 · {short(x.id)}</option>)}
          </select></label>
        </div>
        {picked && <Book key={picked.id} item={picked} group={group} reload={reload} drafts={drafts} setDrafts={setDrafts}
          selected={choice.selected ?? ''} select={selected => setChoice({ assignment: aid, book: picked.id, selected })}
          updateRev={rev => setBooks(list => list?.map(x => x.id === picked.id ? { ...x, rev } : x))}/>}
      </>}
  </div>
}

type BookProps = Pick<Props, 'group' | 'drafts' | 'setDrafts'> & {
  item: CatalogueRow
  reload: () => void
  selected: string
  select: (id: string) => void
  updateRev: (rev: number) => void
}
type BookData = { book: VisibleBook, roster: Expected }
type Modal = 'grade' | 'publish' | 'withdraw' | 'release' | 'repair' | 'scan'

function Book({ item, group, drafts, setDrafts, reload, selected, select, updateRev }: BookProps) {
  const [data, setData] = useState<BookData>()
  const [status, setStatus] = useState<Status>()
  const [statusError, setStatusError] = useState<unknown>()
  const [statusRetry, setStatusRetry] = useState(0)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<unknown>()
  const [busy, setBusy] = useState(false)
  const active = useRef(false)
  const trials = useRef<HTMLDivElement>(null)
  const [modal, setModal] = useState<Modal>()
  const [plan, setPlan] = useState<PlanResponse>()
  const [token, setToken] = useState('')
  const [suggestion, setSuggestion] = useState<Suggestion>()
  const [ids, setIds] = useState<string[]>([])
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('')

  useEffect(() => {
    active.current = true
    return () => { active.current = false }
  }, [])

  useEffect(() => {
    let live = true
    setStatusError(undefined)
    api<Status>('teacher/status').then(out => {
      if (live) setStatus(out)
    }).catch(e => { if (live) setStatusError(e) })
    return () => { live = false }
  }, [statusRetry])

  useEffect(() => {
    if (data?.book.rev === item.rev) return
    let live = true
    Promise.all([
      api<VisibleBook>('book/get', identity(item)),
      api<Expected>('teacher/assignments/' + item.assignment_id + '/roster'),
    ]).then(([book, roster]) => {
      if (!live) return
      setData({ book, roster })
      setToken('')
      setModal(undefined)
      setSuggestion(undefined)
      setError(undefined)
      setPending(false)
    }).catch(e => { if (live) setError(e) })
    return () => { live = false }
  }, [item, data?.book.rev])

  const conflict = error instanceof ApiError && error.status === 409
  const run: Run = async (request, accept) => {
    if (busy || conflict || pending) return
    setBusy(true)
    setError(undefined)
    try {
      const out = await request()
      if (active.current) accept(out)
    } catch (e) {
      if (!active.current) return
      if ((modal === 'publish' || modal === 'release' || modal === 'withdraw') && isUncertain(e)) setPending(true)
      else setError(e)
    } finally {
      if (active.current) {
        setBusy(false)
        if (status?.model.configured) setStatusRetry(v=>v+1)
      }
    }
  }
  const notice = pending ? <PendingWrite subject="最新成绩册中的发布与撤回记录" check={reload}/> : error ? <div className="stack">
    <ErrorNotice error={error} onRetry={conflict || !data || data.book.rev !== item.rev ? reload : undefined}/>
    {conflict && <p className="tch-warning">版本或报告已变化，已保留本地输入。请重新加载，核对后再操作。</p>}
  </div> : null
  const retryStatus = () => setStatusRetry(v => v + 1)
  if (statusError instanceof ApiError && [401, 403].includes(statusError.status)) {
    return <ErrorNotice error={statusError} onRetry={reload}/>
  }
  if (!data || data.book.rev !== item.rev || (error instanceof ApiError && [403, 404].includes(error.status))) {
    return notice || <p role="status">正在读取原稿与名册…</p>
  }

  const { book: b, roster } = data
  const model = status?.model?.configured
  const context = [group.label, item.assignment_title, short(item.assignment_id), item.title, item.suite_id].join(' · ')
  const people = new Map(roster.items.map(x => [x.review_code, x]))
  const findings = new Map(b.report?.rows.map(x => [x.id, x]))
  const rows = Object.entries(b.reviews).reverse().map(([sid, r]) => {
    const person = people.get(r.review_code)
    const finding = findings.get(sid)
    const who = person?.display_name + (person?.enrolled ? '' : '（已调离）') + ' · 第 ' + r.attempt_no + ' 稿'
    const key = b.id + '/' + r.submission_id
    return { sid, r, person, finding, who, key, dirty: !!drafts[key]?.mark, note: warning(b, sid, finding) }
  })
  rows.sort((a,b) => Number(b.r.status === 'review_required') - Number(a.r.status === 'review_required')
    || b.r.submitted_at.localeCompare(a.r.submitted_at) || b.r.attempt_no - a.r.attempt_no)
  if (rows.some(x => !x.person)) return <ErrorNotice error={new Error('应交名单已变化，请重新加载。')} onRetry={reload}/>
  if (!rows.length) return <EmptyState>本组暂无可查看的原稿。</EmptyState>
  const visible = rows.filter(x => (x.who + ' ' + x.r.review_code).toLowerCase().includes(query.trim().toLowerCase())
    && (!filter || (filter === 'open' ? !b.published[x.sid] : filter === 'alert' ? !!x.note : x.r.status === filter)))
  const current = visible.find(x => x.key === selected) ?? visible.find(x => x.r.status === 'review_required') ?? visible[0]
  const { sid, r, who, key, finding, note } = current ?? rows[0]
  const saved = b.marks[sid], sent = b.published[sid], auto = b.auto[sid]
  const effective = r.current_grade?.attempt_no === r.attempt_no
  const base = JSON.stringify([saved, sent, r.current_grade])
  const local = drafts[key]?.mark
  const { trial, candidate } = drafts[key] ?? {}
  const manual = trial?.mode === 'manual' && hasPassed(trial) ? trial : undefined
  const changed = local && local.base !== base
  const mark = local ?? { score: String(saved?.score ?? sent?.score ?? auto.score ?? ''), comment: saved?.comment ?? sent?.comment ?? '', base }
  const score = Number(mark.score)
  const valid = /^\d+(?:\.\d{1,2})?$/.test(mark.score) && score <= 100
  const commentValid = commentFits(mark.comment)
  const ready = rows.filter(x => !x.dirty && b.marks[x.sid]?.comment.trim() && commentFits(b.marks[x.sid].comment))
  const locked = busy || conflict || pending
  const canRepair = !!token && (finding?.status === 'old' || finding?.status === 'flag')

  function edit(id: string, patch: Drafts[string]) {
    if (id === key && selected !== key) select(key)
    setDrafts(prev => ({ ...prev, [id]: { ...prev[id], ...patch } }))
  }
  function open(name?: Modal) {
    if (!conflict) setError(undefined)
    setModal(name)
  }
  function accept(book: VisibleBook, message: string, session = '') {
    setData({ book, roster })
    updateRev(book.rev)
    setToken(session)
    setSuggestion(undefined)
    open()
    toast(message)
  }
  function save(confirm: boolean) {
    if (!valid || !commentValid || changed || (confirm && !mark.comment.trim())) return
    const body = { ...identity(b), sid, score, comment: mark.comment, confirm } satisfies Publish | Save
    void run(() => api<Saved>(confirm ? 'book/publish' : 'book/save', body), out => {
      edit(key, { mark: undefined })
      accept(out.book, confirm ? '成绩已发布' : '草稿已保存，学生不可见')
    })
  }
  function planScan(mode: Plan['mode']) {
    void run(() => api<PlanResponse>('book/plan', { ...identity(b), mode } satisfies Plan), candidate => {
      setPlan(candidate)
      open('scan')
    })
  }
  function suggest(mode: Suggest['mode']) {
    setSuggestion(undefined)
    void run(() => api<Suggestion>('book/suggest', { ...identity(b), sid, mode } satisfies Suggest), setSuggestion)
  }
  const common = { book: b, busy, notice, run, onClose: () => open() }
  const counts = b.report?.counts
  return <div className="stack">
    <div className="stats">
      <StatCard label="当前组原稿" value={rows.length} hint={new Set(rows.map(x => x.r.review_code)).size + ' 名学生'}/>
      <StatCard label="原测全部通过" value={rows.filter(x => b.auto[x.sid].passed === b.auto[x.sid].total).length}/>
      <StatCard label="满分补测待复核" value={rows.filter(x => x.r.status === 'review_required').length}/>
      <StatCard label="本轮新增差异" value={counts?.flag ?? '—'} hint={counts ? '未完成 ' + counts.skip + ' 份' : '尚未质检'}/>
      <StatCard label="已发布原稿" value={rows.filter(x => b.published[x.sid]).length}/>
    </div>
    <section className="panel between tch-toolbar">
      <div><div className="row"><Badge>{model === undefined ? '读取服务状态' : model ? (status?.model.provider === 'cloud' ? '硅基流动 · 云端' : 'SGLang 已配置') : '本机规则 · 模型未启用'}</Badge><strong>修订 {b.rev}</strong></div>
        <small>{b.report ? '第 ' + b.run + ' 次质检 · 已固定本组' : fmt(item.opens_at) + ' 开放'}</small></div>
      <div className="row">
        <button disabled={locked} onClick={() => open('grade')}>原测复核</button>
        <button disabled={locked} onClick={() => planScan('cpu')}><Icon name="check"/>质检规划</button>
        {model !== false && <button disabled={locked || !model} onClick={() => planScan('model')}>模型规划</button>}
        <button disabled={locked} onClick={() => { setIds([]); open('release') }}>批量发布</button>
        <button disabled={locked} onClick={() => run(() => api<Export>('book/csv', identity(b)), out => download(out, b.id))}>
          <Icon name="download"/>匿名 CSV
        </button>
      </div>
    </section>
    {status?.model.configured && <div className="tch-note between">
      <div className="row"><strong>{status.model.name}</strong>
        <Badge tone={status.model.ok?'good':status.model.attempts?'warn':'neutral'}>
          {status.model.ok?'最近一次请求格式有效':status.model.attempts?'最近一次请求异常':'尚未验证'}
        </Badge>
        <span>请求 {status.model.attempts}{status.model.request_limit != null ? " / "+status.model.request_limit : ""} 次 · 结构有效 {status.model.valid_responses} 次</span>
      </div>
      <small>{status.model.provider==='cloud' && '云端操作需确认，可能计费。'}{status.model.why || '候选仍需运行复验或教师核对。'}</small>
    </div>}
    {statusError != null && <div className="tch-warning between" role="alert">
      <span>暂时无法读取模型状态，仍可手动批改或使用规则建议。</span>
      <button className="small" onClick={retryStatus}>重新查询模型状态</button>
    </div>}
    {!modal && notice}
    {!modal && busy && <small role="status">正在处理，请稍候…</small>}
    <div className="tch-columns">
      <section className="panel stack tch-list">
        <div className="between"><h2>原稿队列</h2><small>{visible.length} / {rows.length}</small></div>
        <input type="search" aria-label="查找原稿" placeholder="姓名或评阅编号" disabled={busy} value={query}
          onChange={e => { setQuery(e.target.value); setSuggestion(undefined) }}/>
        <select aria-label="筛选原稿" value={filter} disabled={busy} onChange={e => { setFilter(e.target.value); setSuggestion(undefined) }}>
          <option value="">全部原稿</option><option value="alert">需人工核对</option><option value="open">未发布</option>
          {Object.entries(resultLabel).map(([k,v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <div className="tch-queue">
          {visible.map(x => <button key={x.key} className="tch-pick" aria-pressed={current?.key === x.key} disabled={busy}
            onClick={() => { select(x.key); setSuggestion(undefined) }}>
            <span className="between"><strong>{x.who}</strong><Badge tone={resultTone[x.r.status]}>{resultLabel[x.r.status]}</Badge></span>
            <small>{probeLabel[x.r.probe_status]} · 试算 {b.auto[x.sid].score ?? '—'} 分</small>
            <small>{x.r.current_grade ? '生效第 ' + x.r.current_grade.attempt_no + ' 稿 · ' + x.r.current_grade.score + ' 分' : '暂无生效成绩'}</small>
            <small>{x.r.review_code} · {x.dirty ? '未保存' : b.published[x.sid] ? '已发布' : b.marks[x.sid] ? '已存稿' : '未发布'}</small>
            {x.finding && <small>质检 · {scanLabel[x.finding.status]}</small>}
            {drafts[x.key]?.candidate && <small>有模型候选</small>}
          </button>)}
        </div>
      </section>
      {!current ? <EmptyState>没有匹配的原稿。</EmptyState> : <>
        <section className="panel stack">
          <div className="between"><h2>{who}</h2><Badge tone={resultTone[r.status]}>{resultLabel[r.status]}</Badge></div>
          <small>{fmt(r.submitted_at)} · {r.suite_id} · {r.review_code}</small>
          <details><summary>查看题干与评分规则</summary><p className="tch-text">{b.task.prompt}</p><small>{b.task.rubric}</small></details>
          <div className="between"><h3>学生原稿</h3><button className="small" onClick={() => {
            const a = document.createElement('a')
            a.href = URL.createObjectURL(new Blob([b.students[sid]], {type:'text/plain;charset=utf-8'}))
            a.download = r.review_code + '-' + r.attempt_no + '.py'
            a.click()
            setTimeout(() => URL.revokeObjectURL(a.href),1000)
          }}><Icon name="download" size={15}/>下载源码</button></div>
          <CodeBlock code={b.students[sid]}/>
          <Evidence book={b} sid={sid} finding={finding}/>
          <div className="row">
            <button disabled={!canRepair || locked} onClick={() => open('repair')}><Icon name="ink"/>单稿试改</button>
            <small>{!token ? '在本页完成质检后可试改，成绩册更新后需重新质检。' : canRepair ? '试改不会覆盖原稿。' : '本稿没有可复验的差异。'}</small>
          </div>
          {(candidate || manual) && <div className="stack" ref={trials}>
            {candidate && <Candidate trial={candidate} current={b.run}/>}
            {manual && <Candidate trial={manual} current={b.run}/>}
          </div>}
        </section>
        <section className="panel stack">
          <div className="between"><h2>教师批改</h2>
            <Badge tone={effective ? 'good' : 'neutral'}>{sent ? (effective ? '已发布 ' : '历史发布 ') + sent.score + ' 分'
              : b.versions?.[sid] ? '本稿已撤回' : '本稿未发布'}</Badge>
          </div>
          <div className="tch-note">{r.current_grade ? '当前生效 · 第 ' + r.current_grade.attempt_no + ' 稿 · ' + r.current_grade.score + ' 分' : '当前没有正式成绩'}</div>
          {changed && <div className="stack tch-warning">
            <strong>服务器已更新，请核对下方保留的本地输入。</strong>
            <p className="tch-text">最新记录 · {(saved ?? sent)?.score ?? '—'} 分 · {(saved ?? sent)?.comment || '暂无评语'}</p>
            <div className="row">
              <button onClick={() => edit(key, { mark: { ...mark, base } })}>保留本地输入</button>
              <button onClick={() => edit(key, { mark: undefined })}>采用服务器记录</button>
            </div>
          </div>}
          <label>教师分 · 0 到 100
            <input value={mark.score} type="number" min={0} max={100} step={0.01} disabled={locked || !!changed}
              onChange={e => edit(key, { mark: { ...mark, score: e.target.value } })} />
          </label>
          {!valid && <small>请填写有效分数，最多两位小数。</small>}
          <label>给学生的评语<textarea rows={6} value={mark.comment} disabled={locked || !!changed} maxLength={1200}
            placeholder="指出具体问题，给出下一步练习建议" onChange={e => edit(key, { mark: { ...mark, comment: e.target.value } })}/></label>
          {!commentValid && <small role="alert">评语超过 1200 字，请精简后再保存或发布。</small>}
          <div className="row"><button disabled={locked || !!changed} onClick={() => suggest('rule')}>规则建议</button>
            {model !== false && <button disabled={!model || locked || !!changed} onClick={() => suggest('model')}>模型建议</button>}</div>
          {suggestion && <div className="stack tch-note">
            <strong>{suggestion.mode === 'rule' ? '规则建议' : '模型建议'} · 待核对</strong>
            {suggestion.mode === 'model' && suggestion.metric && <small>{suggestion.model} · {suggestion.metric.ms} 毫秒</small>}
            <p className="tch-text">{suggestion.text}</p>
            <div className="row"><button disabled={locked} onClick={() => {
              edit(key, { mark: { ...mark, comment: suggestion.text } })
              setSuggestion(undefined)
            }}>{mark.comment ? '替换当前评语' : '采用建议'}</button><button onClick={() => setSuggestion(undefined)}>放弃</button></div>
          </div>}
          <small>{local ? '有未保存的修改' : saved ? '草稿保存于 ' + fmt(saved.at) : '保存草稿后，仅教师可见。'}</small>
          <div className="row">
            <button disabled={locked || !!changed || !valid || !commentValid} onClick={() => save(false)}>保存草稿</button>
            <button disabled={locked || !!changed || !valid || !commentValid || !mark.comment.trim()} className="primary" onClick={() => open('publish')}>发布成绩</button>
            {sent && <button disabled={locked} className="danger" onClick={() => open('withdraw')}>撤回</button>}
          </div>
        </section>
      </>}
    </div>

    {modal === 'grade' && <Dialog title="原测复核" busy={busy} onClose={() => open()}>
      <strong>{context}</strong>
      <p>请确认学生代码来源可信、在受控隔离环境执行。将按提交时的测试版本复验本组全部原稿，只核对原测记录，不会改分。</p>
      {notice}
      <button className="primary" disabled={locked} onClick={() => run(() => api<Saved>('book/grade', {
        ...identity(b), trusted: true,
      } satisfies Grade), out => accept(out.book, '原测结果与保存记录一致', b.rev === out.book.rev ? token : ''))}>确认复验</button>
    </Dialog>}
    {modal === 'scan' && plan && <ScanDialog {...common} plan={plan} context={context}
      value={drafts[b.id]?.probes ?? plan.probes.map(p => JSON.stringify(p[0])).join('\n')}
      onChange={probes => edit(b.id, { probes })}
      done={out => {
        edit(b.id, { probes: undefined })
        accept(out.book, '已保存质检报告', out.report.token)
      }}/>}
    {modal === 'repair' && <RepairDialog {...common} context={context + ' · ' + who} sid={sid} model={model} token={token}
      value={drafts[key]?.code ?? b.students[sid]} onChange={code => edit(key, { code })}
      trial={trial} candidate={candidate} onClose={() => {
        open()
        // 候选在按钮下方，证据多时会落到屏幕外，关闭弹窗后带到可见处。
        requestAnimationFrame(() => trials.current?.scrollIntoView({ block: 'nearest' }))
      }}
      onTrial={next => edit(key, { trial: next, ...(next?.mode === 'model' && hasPassed(next) ? { candidate: next } : {}) })}/>}
    {modal === 'publish' && <Dialog title="确认发布" busy={busy} onClose={() => open()}>
      <strong>{context}</strong>
      <p>{who} · {r.review_code} · 教师分 {score} 分</p>
      {note && <p className="tch-warning">{note}</p>}
      <p className="tch-text">{mark.comment}</p>
      <small>{r.current_grade && r.current_grade.attempt_no > r.attempt_no
        ? '已有更高稿次生效，本次发布只作为历史记录。' : '本次发布后，学生可以查看本题成绩与评语，请勿在评语中写入稿次。'}</small>
      {notice}
      <button className="primary" disabled={locked || !commentValid} onClick={() => save(true)}>确认发布</button>
    </Dialog>}
    {modal === 'withdraw' && <Dialog title="撤回本稿成绩" busy={busy} onClose={() => open()}>
      <strong>{context}</strong>
      <p>{who} · {r.review_code} · 已发布 {sent.score} 分</p>
      <p className="tch-text">{sent.comment}</p>
      <small>{effective ? '撤回后恢复仍在发布的最高稿次。没有其他已发布记录时，本题不再显示正式成绩。' : '这条记录并非当前成绩，撤回后学生看到的成绩不变。'}</small>
      {notice}
      <button className="danger" disabled={locked} onClick={() => run(() => api<Saved>('book/withdraw', {
        ...identity(b), sid, confirm: true,
      } satisfies Withdraw), out => accept(out.book, '本稿成绩已撤回'))}>确认撤回</button>
    </Dialog>}
    {modal === 'release' && <Dialog title="批量发布" busy={busy} onClose={() => open()} wide>
      <strong>{context}</strong>
      <p>只发布勾选的已保存草稿。有本地改动、缺少评语或评语超过 1200 字的原稿已排除。每题以仍在发布的最高稿次为准。</p>
      {!ready.length && <EmptyState>当前没有可发布的草稿，请先填写评语并保存。</EmptyState>}
      {ready.map(x => <label className="tch-check tch-note" key={x.key}>
        <input type="checkbox" checked={ids.includes(x.sid)} disabled={locked || (!ids.includes(x.sid) && ids.length >= 200)}
          onChange={e => setIds(e.target.checked ? [...ids, x.sid] : ids.filter(id => id !== x.sid))}/>
        <span><strong>{x.who} · {b.marks[x.sid].score} 分</strong>
          <small>{x.r.review_code} · {x.r.suite_id}{b.published[x.sid] && ' · 将更新已发布成绩'}</small>
          {x.note && <small className="tch-warning">{x.note}</small>}
          <span className="tch-text">{b.marks[x.sid].comment}</span>
        </span>
      </label>)}
      {notice}
      <button className="primary" disabled={locked || !ids.length}
        onClick={() => run(() => api<Saved>('book/release', { ...identity(b), ids, confirm: true } satisfies Release),
          out => accept(out.book, '已发布 ' + ids.length + ' 份成绩'))}>确认发布所选 · {ids.length} 份</button>
    </Dialog>}
  </div>
}
