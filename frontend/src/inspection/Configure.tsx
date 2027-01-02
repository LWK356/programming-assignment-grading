import { useMemo, useState } from 'react'
import type { Plan, Scan, Work } from './types'
import { simulated } from './api'
import { parse, validate, validateCases, validateDomain } from './input'
import { ErrorNotice, Icon } from './ui'

type Props = {
  work: Work; plan: Plan; back: () => void; run: (input: Scan) => void; error: string; busy: boolean
}
const bounds = { min: '最小值', max: '最大值', minLen: '最短长度', maxLen: '最长长度' }
export function Configure({ work, plan, back, run, error, busy }: Props) {
  const { task } = work
  const [tools, setTools] = useState(() => Object.keys(plan.options).filter(k => k !== 'state' && (k === 'output' || Object.hasOwn(plan.selected, k))))
  const [domain, setDomain] = useState(plan.domain)
  const [raw, setRaw] = useState<string | null>(null)
  const [probes, setProbes] = useState(() => plan.probes.map(p => JSON.stringify(p)))
  const [scope, setScope] = useState(false)
  const [trust, setTrust] = useState(false)
  const model = plan.mode === 'model'
  function update() { setScope(false) }
  const checked = useMemo(() => {
    try {
      const approved = raw === null ? domain : parse(raw, '参数范围')
      validateDomain(approved, task.tests)
      const candidates = probes.map((p, i) => {
        const args = parse(p, '补测输入 ' + (i + 1))
        validate(Array.isArray(args), '候选补测 ' + (i+1) + ' 必须是参数数组。')
        return args
      })
      validate(candidates.length <= 8, '候选补测最多 8 组。')
      validateCases(task, approved, candidates)
      return { approved, candidates }
    } catch (e) { return { error: (e as Error).message } }
  }, [domain, raw, probes, task])
  function submit() {
    if (!scope || !trust || busy || !checked.approved) return
    run({ ...work, task: { ...task, domain: checked.approved }, probes: checked.candidates, tools, confirmed: true, exclude: [] })
  }
  return <>
    <ErrorNotice error={checked.error ? '' : error}/>
    <div className="work-grid">
      <section className="sheet">
        <div className="sheet-heading"><h2><Icon name="rule"/>检查工具</h2><span className="tag">{simulated ? '旧版 Mock · 模拟建议' : model ? '模型建议 · 未核实' : 'CPU 规则建议'}</span></div>
        <div className="pad stack">
          <div className="stack tight">
            <h3>{task.title || task.function}</h3>
            <p>{task.prompt}</p>
            {task.rubric && <p className="muted">{task.rubric}</p>}
            {plan.summary && <p className="notice">{plan.summary}</p>}
          </div>
          <div className="tool-list">
            {Object.entries(plan.options).filter(([key]) => key !== 'state').map(([key, label]) => <label key={key} className="pick">
              <input type="checkbox" checked={tools.includes(key)} disabled={key === 'output'} onChange={e => {
                setTools(e.target.checked ? [...tools, key] : tools.filter(x => x !== key)); update()
              }}/>
              <span><strong>{label}</strong> <code>{key}</code>
                <small>{key === 'output' ? '必选，核对有明确期望值的输出' : plan.selected[key] ? '题面依据 “' + plan.selected[key] + '”' : '仅在题目有明确要求时启用'}</small>
              </span>
            </label>)}
          </div>
          <div><h3>需要教师判断</h3>
            {plan.manual.length ? plan.manual.map((text, i) => <p key={i}>{text}</p>) : <p className="hint">本次分析没有列出待确认事项。</p>}
          </div>
          {!simulated && model && plan.metric && <p className="hint">耗时 {plan.metric.ms} 毫秒，输入 {plan.metric.prompt ?? '未知'}，生成 {plan.metric.tokens ?? '未知'}，缓存 {plan.metric.cached ?? '未知'}。</p>}
        </div>
      </section>
      <section className="sheet">
        <div className="sheet-heading"><h2><Icon name="lab"/>补测输入范围</h2>
          <span className="hint">{plan.inferred ? '由原测推断，需核对' : '来自题包'}</span></div>
        <div className="pad stack">
          {raw === null ? domain.map((d, i) => <div key={i} className="stack tight">
            <h3>参数 {i + 1}　<code>{d.type}</code></h3>
            <div className="pair">
              {Object.entries(bounds).filter(([k]) => k in d).map(([k, label]) => <label key={k}>{label}
                <input type="number" value={String(d[k] ?? '')} onChange={e => {
                  setDomain(domain.map((x,j) => j !== i ? x : { ...x, [k]: e.target.value === '' ? null : e.target.valueAsNumber })); update()
                }}/>
              </label>)}
            </div>
            {Object.keys(d).some(k => k !== 'type' && !(k in bounds)) && <code>{JSON.stringify(d)}</code>}
          </div>) : <label>完整参数范围 JSON<textarea className="mono" rows={6} value={raw} onChange={e => { setRaw(e.target.value); update() }}/></label>}
          <div><button className="link" disabled={raw !== null && !checked.approved} onClick={() => {
            if (raw === null) setRaw(JSON.stringify(domain, null, 2))
            else if (checked.approved) {
              setDomain(checked.approved); setRaw(null)
            }
          }}>{raw === null ? '编辑完整范围 JSON' : '应用范围'}</button></div>
          {checked.error && <p className="notice error" role="alert">{checked.error}</p>}
          {plan.relations.length > 0 && <p className="notice caution">推断的参数关系需要核对 <code>{JSON.stringify(plan.relations)}</code></p>}
          <div className="top-line stack tight">
            <div className="row between"><h3>候选补测 <small>{probes.length} / 8</small></h3>
              <button className="link" disabled={probes.length >= 8} onClick={() => { setProbes([...probes, '']); update() }}><Icon name="plus"/>添加输入</button></div>
            <p className="hint">只填参数数组，例如 [14]。可留空，系统仍会自动补测。</p>
            {probes.map((p, i) => <div className="row no-wrap" key={i}>
              <input aria-label={'候选补测 ' + (i+1)} className="mono" value={p} onChange={e => { setProbes(probes.map((v,j) => j === i ? e.target.value : v)); update() }}/>
              <button className="icon" aria-label="删除补测" onClick={() => { setProbes(probes.filter((_,j) => i !== j)); update() }}><Icon name="trash"/></button>
            </div>)}
          </div>
          <p className="hint">比较方式 {plan.compare ?? 'exact'}{plan.after ? '，检查调用后状态' : ''}。{task.reference ? '按教师参考答案核对补测。' : '无参考答案，未知输出只展示分歧。'}</p>
        </div>
      </section>
    </div>
    <div className="actions config-actions">
      <div className="stack tight">
        <label className="pick"><input type="checkbox" disabled={!checked.approved} checked={scope} onChange={e => setScope(e.target.checked)}/>我已核对检查工具、输入范围和候选补测</label>
        <label className="pick"><input type="checkbox" checked={trust} onChange={e => setTrust(e.target.checked)}/>我已确认代码来源可信，并在受控的本机环境中运行</label>
      </div>
      <button onClick={back}>修改作业</button>
      <button className="primary" disabled={busy || !checked.approved || !scope || !trust} onClick={submit}>开始全班质检<Icon name="next"/></button>
    </div>
  </>
}
