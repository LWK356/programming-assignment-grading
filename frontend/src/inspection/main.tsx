import { Component, type ReactNode, useEffect, useRef, useState } from 'react'
import type { Attempt, Candidate, FixRequest, Mode, Model, Plan, Scan, Session, TestCase, Work } from './types'
import { api, simulated } from './api'
import { assignment, type Draft } from './input'
import { demo } from './sample'
import { Import } from './Import'
import { Configure } from './Configure'
import { ReportView, changes } from './Report'
import { Review } from './Review'
import { Dialog, Icon, Waiting } from './ui'
import './teacher.css'

// Preserve the assignment and drafts above the rendering boundary.
class WorkspaceBoundary extends Component<{ children: ReactNode; back: () => void }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() {
    return this.state.failed ? <section className="notice error" role="alert">
      这部分内容无法显示。可先重试，或返回作业核对输入。
      <button onClick={() => this.setState({ failed: false })}>重试显示</button>
      <button onClick={() => { this.props.back(); this.setState({ failed: false }) }}>返回作业</button>
    </section> : this.props.children
  }
}

function sameTask(a: Draft, b: Draft) {
  return a.function === b.function && a.title === b.title && a.prompt === b.prompt
    && a.rubric === b.rubric && a.reference === b.reference && (a.compare ?? 'exact') === (b.compare ?? 'exact')
    && JSON.stringify(a.tests) === JSON.stringify(b.tests)
}

export default function Inspection() {
  const [model, setModel] = useState<Model | null>(null)
  const [mode, setMode] = useState<Mode>('cpu')
  const [help, showHelp] = useState(false)
  const [draft, setDraft] = useState(demo)
  const [config, setConfig] = useState<{ work: Work; plan: Plan }>()
  const [session, setSession] = useState<Session>()
  const [person, setPerson] = useState('')
  const [attempts, setAttempts] = useState(new Map<string, Attempt>())
  // 单独保留，再做手动验证或重新计算也不会丢，免得为了找回它再请求一次。
  const [candidates, setCandidates] = useState(new Map<string, Candidate>())
  // Local to this tab. A scan invalidates verdicts, never the teacher's unsubmitted edits.
  const [edits, setEdits] = useState(new Map<string, string>())
  function updateWork(next: Draft) {
    setEdits(prev => {
      if (!prev.size) return prev
      if (!sameTask(draft, next)) return new Map()
      return new Map([...prev].filter(([id]) =>
        Object.hasOwn(next.students, id) && next.students[id] === draft.students[id]))
    })
    setDraft(next); setError('')
  }
  const [expired, setExpired] = useState(false)
  const [pending, setPending] = useState('')
  const [error, setError] = useState('')
  const busy = useRef(false)
  const latest = useRef({ token: '', id: '' })
  // Page-local across edits, expiry, roster replacement and model reconnects.
  // v8.2 keeps only five snapshots. Bound longer sessions without persisting IDs.
  const accepted = useRef(new Set<string>())
  const lastButton = useRef<HTMLElement | null>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const page = session ? 2 : config ? 1 : 0
  const student = session?.report.rows.find(r => r.id === person)
  const online = model?.cloud === true || model?.ok === true
  const checking = pending === '正在检查本机服务'
  const returnFocus = useRef(false)
  useEffect(() => {
    if (returnFocus.current && !person && lastButton.current?.isConnected) {
      returnFocus.current = false
      lastButton.current.focus()
    } else {
      heading.current?.focus({ preventScroll: true })
      window.scrollTo(0, 0)
    }
  }, [page, person, session])

  async function act(text: string, action: () => Promise<void>, prefix = '') {
    if (busy.current) return
    busy.current = true
    setPending(text); setError('')
    const start = Date.now()
    try { await action() }
    catch (e) {
      const message = e instanceof Error ? e.message : '操作未完成'
      if (message.includes('报告已过期')) { setExpired(true); setAttempts(new Map()) }
      setError(prefix + message + '（用时 ' + ((Date.now() - start)/1000).toFixed(1) + ' 秒）')
    } finally {
      busy.current = false
      setPending('')
    }
  }
  const connect = () => act('正在检查本机服务', async () => {
    try {
      const info = await api.tasks()
      setModel(info)
      if (!info.ok && !info.cloud) setMode('cpu')
    } catch (e) { setModel(null); setMode('cpu'); throw e }
  })
  useEffect(() => { void connect() }, [])

  function edit(test?: TestCase) {
    if (session && !confirm(test ? '将这条教师期望加入补测？返回导入页后请重新分析并确认，旧报告和搁置清单将失效。'
      : '返回导入页？保留作业和提交，清除本次报告、搁置及试改结果。')) return
    if (session) setDraft({ ...draft, domain:session.request.task.domain,
      confirmed: test ? [...(draft.confirmed ?? []), test] : draft.confirmed })
    setSession(undefined); setConfig(undefined); setPerson(''); setAttempts(new Map()); setCandidates(new Map())
    latest.current = { token: '', id: '' }
    setExpired(false); setError('')
  }
  function analyze() {
    void act('正在分析题目', async () => {
      const work = assignment(draft)
      const plan = await api.plan(work.task, mode)
      setConfig({ work, plan })
    })
  }
  function scan(request: Scan, reasons: string[] = []) {
    if (!config) return
    const previous = session
    void act(previous ? '正在重新计算全班结果' : '正在质检全班提交', async () => {
      const report = await api.scan(request)
      if (previous && previous.report.token !== latest.current.token) return
      const history = accepted.current
      if (!simulated && history.has(report.token)) {
        throw Error('后端没有更新报告编号，本次结果与历史报告冲突。请重新质检或联系管理员。')
      }
      const change = previous && changes(previous.report, report)
      if (!simulated) {
        history.add(report.token)
        if (history.size > 1024) {
          const oldest = history.values().next()
          if (!oldest.done) history.delete(oldest.value)
        }
      }
      latest.current = { token: report.token, id: '' }
      setSession({ mode: config.plan.mode, request, report, reasons, change })
      setAttempts(new Map()); setPerson(''); setExpired(false)
    }, previous ? '本次调整未生效，已保留上次报告。' : '')
  }
  function select(id: string) {
    latest.current.id = id
    setError(''); setPerson(id)
    if (id) {
      lastButton.current = document.activeElement as HTMLElement
      if (expired) setError('报告已过期，请重新质检。')
    } else returnFocus.current = true
  }
  function repair(data: FixRequest) {
    if (!session || busy.current || expired || data.token !== latest.current.token || data.id !== latest.current.id) return
    setAttempts(prev => {
      const next = new Map(prev)
      next.delete(data.id)
      return next
    })
    void act('正在修复并验证', async () => {
      const result = await api.repair(data, session.request.students[data.id], !!model?.cloud)
      if (latest.current.token !== data.token || latest.current.id !== data.id) return
      setAttempts(prev => new Map(prev).set(data.id, {
        mode: data.mode, result, submitted: data.mode === 'manual' ? data.code : undefined,
      }))
      if (data.mode === 'model' && result.ok) {
        setCandidates(prev => new Map(prev).set(data.id, { token: data.token, code: result.code }))
      }
    })
  }

  return <>
    <div inert={!!pending && (!checking || !!config)}>
      <header><div className="frame mast">
        <span>新题质检仅处理本次导入的材料，不写入班级成绩。切换页面前请导出所需报告。</span>
        <div className="row connection">
          <span className={'signal ' + (online && !simulated ? 'connected' : '')}>
            {checking ? '检查本机服务中…' : !model ? '服务未连接' : simulated ? '旧版 Mock · 模拟服务' : model.cloud ? '硅基流动 · 云端已配置' : online ? '模型列表已连接' : '模型未连接'}
          </span>
          <button className="icon" aria-label="刷新模型状态" disabled={!!pending} onClick={connect}><Icon name="refresh" size={17}/></button>
          <button className="plain guide" onClick={() => showHelp(true)}><Icon name="help"/>使用指南</button>
        </div>
      </div></header>
      <section className="frame">
        <div className="page-title">
          <h1 tabIndex={-1} ref={heading}>{student ? '单份复核' : ['新题质检','检测配置','质检报告'][page]}</h1>
          <ol className="steps">{['作业导入','检测配置','质检报告'].map((name, i) =>
            <li key={name} className={i <= page ? 'active' : ''} aria-current={i === page ? 'step' : undefined}>
              <span>{i < page ? <Icon name="check" size={16}/> : i + 1}</span>{name}
            </li>)}</ol>
        </div>
        {simulated && <p className="notice caution">旧版 Mock 返回固定示例，仅供模拟，不执行导入的代码，不能用于六人验收。</p>}
        <WorkspaceBoundary back={() => edit()}>
          {!config && <Import draft={draft} setDraft={updateWork}
            mode={mode} setMode={m => { setMode(m); setError('') }} model={online} analyze={analyze} busy={!!pending} error={error}/>}
          {config && !session && <Configure {...config} back={() => edit()} run={scan} busy={!!pending} error={error}/>}
          {session && <>
            <div hidden={!!student}><ReportView session={session} expired={expired && !student} error={student ? '' : error} attempts={attempts} edit={edit} review={select}
              rescan={(exclude, reasons) => scan({ ...session.request, exclude }, reasons)}/></div>
            {student && <Review row={student} draft={edits.get(person)}
              edit={code => setEdits(prev => {
                const next = new Map(prev)
                if (code === session.request.students[person]) next.delete(person)
                else next.set(person, code)
                return next
              })} session={session} attempt={attempts.get(person)} candidate={candidates.get(person)} model={online} back={() => select('')}
              submit={repair} busy={!!pending} error={error} expired={expired} refresh={() => scan(session.request,session.reasons)}/>}
          </>}
        </WorkspaceBoundary>
        {model && !simulated && <footer>{model.cloud ? model.name + ' · 仅限合成或已获授权的脱敏资料，确认后外发，可能计费。' : online ? model.name + ' 已列出，实际分析以请求结果为准' : model.why}</footer>}
      </section>
    </div>
    {pending && (!checking || !!config) && <Waiting text={pending}/>}
    {help && <Dialog title="使用指南" close={() => showHelp(false)}>
      <h3>1　准备一批可信代码</h3>
      <p>导入 JSON 题包，或手填题面，选择匿名编号命名的 .py 文件。首次体验可直接载入图书逾期示例。页面刷新后需要重新导入。</p>
      <h3>2　核对检查范围</h3>
      <p>CPU 规则可离线使用。模型模式可由后端连接本机 SGLang 或硅基流动。云端调用前需确认外发范围。核对工具、原始要求与输入范围，再确认来源，启动全班质检。</p>
      <h3>3　先核对补测，再看学生</h3>
      <p>搁置一组输入会重算全班，可随时恢复。单份复核中先读反例，手改或生成候选再验证。试改不会更改原稿。</p>
      <p className="notice">导出会隐藏源码、题面、留出用例、报告凭据及自由文本。仅用于本地练习，请勿使用真实姓名或未经审核的代码。</p>
    </Dialog>}
  </>
}

