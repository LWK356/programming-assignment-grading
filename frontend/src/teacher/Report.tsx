import { useEffect, useState } from 'react'
import type { Attempt, Report, Session, Status, TestCase } from './types'
import { Badge, Dialog, ErrorNotice, Icon } from './ui'
import { impact, isOfficial, sanitized } from './export'
import { parse } from './input'
import { simulated } from './api'

type Props = {
  session: Session; expired: boolean; attempts: Map<string, Attempt>; error: string
  review: (id: string) => void; edit: (test?: TestCase) => void
  rescan: (exclude: unknown[][], reasons: string[]) => void
}
export function changes(before: Report, after: Report) {
  const previous = new Map(before.rows.map(row => [row.id, row.status]))
  const changed = after.rows.filter(row => previous.get(row.id) !== row.status)
  const removed = (a: Report, b: Report) => {
    const keep = new Set(b.excluded.map(args => JSON.stringify(args)))
    return a.excluded.map(args => JSON.stringify(args)).filter(key => !keep.has(key))
  }
  const held = removed(after,before), restored = removed(before,after)
  const action = held.length ? '已搁置输入 ' + held.join('、')
    : restored.length ? '已恢复输入 ' + restored.join('、') : '已按原范围重新质检'
  const affected = changed.length ? changed.map(row => row.id).join('、') + ' 的状态发生变化' : '各提交状态未变'
  return action + '，待复核 ' + before.counts.flag + ' → ' + after.counts.flag + ' 份。' + affected + '，学生原始代码未改变。'
}

function contested(report: Report) {
  const groups = new Map<string, { args: unknown[]; ids: Set<string> }>()
  for (const row of report.rows) for (const h of row.hits) {
    if (h.source !== '补测' || !h.args?.length) continue
    const key = JSON.stringify(h.args)
    if (!groups.has(key)) groups.set(key, { args: h.args, ids: new Set() })
    groups.get(key)!.ids.add(row.id)
  }
  return [...groups.values()].sort((a,b) => b.ids.size - a.ids.size)
}

function download(data: object) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }))
  const a = document.createElement('a')
  a.href = url
  a.download = 'EduGrade-review-' + Date.now() + '.json'
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 3000)
}

export function ReportView({ session, expired, attempts, error, review, edit, rescan }: Props) {
  const { report: r, request, reasons, change } = session
  const c = r.counts
  const [filter, setFilter] = useState<Status | 'all'>('all')
  const [query, search] = useState('')
  const [hold, setHold] = useState<unknown[] | null>(null)
  const [reason, explain] = useState('')
  const [penalty, setPenalty] = useState(0)
  const [expected, answer] = useState<Record<number,string>>({})
  const [problem, warn] = useState('')
  useEffect(() => { answer({}); warn('') }, [r])
  const preview = impact(r.rows, penalty)
  const { exclude } = request
  const groups = contested(r)
  const noRef = r.reference === false || !request.task.reference
  const order = ['flag', 'old', 'skip', 'clear']
  const rows = r.rows.filter(row => (filter === 'all' || row.status === filter)
    && row.id.toLowerCase().includes(query.trim().toLowerCase())).sort((a,b) => order.indexOf(a.status) - order.indexOf(b.status))
  const filters = [
    ['all', '全部', r.rows.length], ['flag', '待复核', c.flag], ['clear', '暂未发现问题', c.clear],
    ['old', '原测未过', c.old], ['skip', '未检查', c.skip],
  ] as const
  return <div className="stack">
    <ErrorNotice error={error || (expired ? '报告已过期。以下为上次结果，重新质检后可继续验证手改草稿。' : '')}>
      {expired && <button onClick={() => rescan(exclude, reasons)}>重新质检</button>}
    </ErrorNotice>
    {!error && !expired && change && <div className="notice range-change" role="status">{change}</div>}
    <section className="sheet">
      <div className="sheet-heading">
        <h2>{request.task.title || request.task.function}</h2>
        <div className="row">
          <span className="hint">{simulated ? '旧版 Mock · 模拟数据' : '本机后端 · ' + (session.mode === 'model' ? '模型规划' : 'CPU 规则规划')}</span>
          <button className="plain" onClick={() => edit()}>修改作业</button>
        </div>
      </div>
      <div className="pad stack">
        <div className="summary">
          <div><strong>{c.flag}</strong><h3>份原测通过后仍待复核</h3></div>
          <span>共 {r.rows.length} 份提交，已完成 {c.clear + c.flag + c.old} 份，原测通过 {c.clear + c.flag} 份。</span>
        </div>
        <div className="metrics">{[
          ['原测',r.original], ['自动补测',r.extra], ['可见输入',r.total], ['已知期望',r.known], ['独立留出',r.holdout], ['参考解异常舍弃',r.dropped],
        ].map(([k,v]) => <span key={k}>{k} <b>{v ?? '未知'}</b></span>)}</div>
        <nav className="report-jump" aria-label="跳到报告操作">
          <a href="#checks">{noRef ? '输出分歧与补测' : '复核补测'}{exclude.length ? '（已搁置 ' + exclude.length + '）' : ''}</a>
          <a href="#impact">成绩预览与导出</a>
        </nav>
        {!c.flag && <p className="hint">本轮没有发现原测通过后仍需复核的提交，有限测试无法覆盖所有情况。</p>}
        {!r.extra && <p className="notice caution">本轮没有自动补测，请核对输入范围、参考答案或多解要求。</p>}
      </div>
    </section>
    <div className="report-grid">
      <section className="sheet table-sheet">
        <div className="sheet-heading"><h2><Icon name="people"/>全班提交</h2>
          <label className="search"><Icon name="search" size={16}/><input type="search" placeholder="搜索提交编号" aria-label="搜索提交编号" value={query} onChange={e => search(e.target.value)}/></label>
        </div>
        <div className="tabs filters">{filters.map(([id,name,n]) => <button key={id} aria-pressed={filter === id} onClick={() => setFilter(id)}>{name} {n}</button>)}</div>
        <table>
          <thead><tr><th>编号</th><th>质检状态</th><th>代表证据</th><th>复核</th></tr></thead>
          <tbody>{rows.map(row => {
            const h = row.hits[0]
            const fix = attempts.get(row.id)
            return <tr key={row.id}>
              <td><button className="link mono" onClick={() => review(row.id)}>{row.id}</button></td>
              <td><Badge value={row.status}/>{fix && <small>{fix.result.ok ? '候选已验证' : '候选未通过'}</small>}</td>
              <td>{h ? <><div className="evidence-label">{h.source} · {r.tools?.[h.tool] ?? h.tool}</div>
                <code className="evidence">{h.args ? JSON.stringify(h.args) : '静态'}　期望 {h.want}　实际 <b>{h.got}</b></code></> : <small>{row.note || '暂无差异证据'}</small>}</td>
              <td><button className="link" aria-label={'复核 ' + row.id} onClick={() => review(row.id)}>查看<Icon name="right" size={15}/></button></td>
            </tr>
          })}</tbody>
        </table>
        {!rows.length && <div className="pad muted">没有符合条件的提交。<button className="link" onClick={() => { setFilter('all'); search('') }}>清除筛选</button></div>}
      </section>
      <aside className="stack" id="checks" tabIndex={-1} aria-label="复核补测与成绩预览">
        {noRef && <section className="sheet">
          <div className="sheet-heading"><h2><Icon name="bubble"/>输出分歧 {r.disagreements}</h2></div>
          <div className="pad stack"><p className="hint">未提供参考答案。票数不决定对错，最多展示 3 个代表输入。</p>
            {r.questions.map((q,i) => <div className="stack tight top-line" key={i}>
              <strong>输入 <code>{JSON.stringify(q.args)}</code></strong>
              {q.distribution.map(([out,n],j) => <div key={j} className="row between"><code>{out}</code><span>{n} 份</span></div>)}
              <input aria-label={'教师期望输出 ' + (i+1)} placeholder="填写正确输出（JSON）" className="mono" value={expected[i] ?? ''} onChange={e => answer({ ...expected, [i]: e.target.value })}/>
              <button disabled={!expected[i]?.trim()} onClick={() => {
                try { edit({ args: q.args, expected: parse(expected[i], '教师期望输出') }) }
                catch (e) { warn((e as Error).message) }
              }}>加入教师补测并重新配置</button>
            </div>)}
            <ErrorNotice error={problem}/>
          </div>
        </section>}
        <section className="sheet">
          <div className="sheet-heading"><h2><Icon name="lab"/>复核补测</h2>
            {!!exclude.length && <button className="link" onClick={() => rescan([], [])}>全部恢复</button>}
          </div>
          <div className="pad stack">
            <p className="hint">仅搁置这一组输入，全班重新计算。下列编号来自代表证据，影响以重算为准。</p>
            {exclude.map((args, i) => <div className="row between held" key={i}>
              <div><strong>已搁置 <code>{JSON.stringify(args)}</code></strong><small>{reasons[i]}</small></div>
              <button onClick={() => rescan(exclude.filter((_, j) => j !== i), reasons.filter((_, j) => j !== i))}>恢复</button>
            </div>)}
            {!groups.length && <p>暂无可搁置的自动补测证据。</p>}
            <div className="group-list">{groups.map(({ args, ids }) => <div className="row between" key={JSON.stringify(args)}>
              <div><strong>输入 <code>{JSON.stringify(args)}</code></strong><small>{[...ids].join('、')}</small></div>
              <button aria-label={'搁置 ' + JSON.stringify(args)} disabled={simulated || exclude.length >= 96}
                onClick={() => { setHold(args); explain('') }}>搁置</button>
            </div>)}</div>
          </div>
        </section>
        <section className="sheet" id="impact" tabIndex={-1}>
          <div className="sheet-heading"><h2><Icon name="list"/>成绩影响预览</h2></div>
          <div className="pad stack">
            <div className="switch policy">{[0,5,10].map(p => <button key={p} aria-pressed={penalty === p} onClick={() => setPenalty(p)}>{!p ? '只提醒' : '模拟扣' + p + '分'}</button>)}</div>
            <div role="status"><h3>影响 {preview.changed} 份{preview.changed > 0 && '　100 → ' + preview.simulatedScore + ' 分'}</h3>
              {preview.changed > 0 && <p className="mono">{preview.affectedIds.join('、')}</p>}</div>
            <p className="hint">假设原测通过均为 100 分，仅对待复核提交各计算一次。原测未过和未检查均不参与。</p>
            <strong className="safety"><Icon name="shield"/>仅预览，未写正式成绩</strong>
            <div className="top-line stack tight">
              <p className="hint" id="redaction">{isOfficial(session) ? '统一示例保留 S01–S06 和天数。' : '全部编号匿名化，输入改为组号，隐藏数字和文本输出。'}不含源码、题面、留出用例或模型原文。</p>
              <button aria-describedby="redaction" onClick={() => download(sanitized(session, attempts, penalty, new Date().toISOString()))}><Icon name="document" size={16}/>导出脱敏 JSON</button>
            </div>
          </div>
        </section>
      </aside>
    </div>
    {hold && <Dialog title="搁置这组补测？" close={() => setHold(null)}>
      <p>仅排除输入 <code>{JSON.stringify(hold)}</code>，重新质检全部 {r.rows.length} 份提交。不会修改原测或建立长期规则。重算成功后将清除上一轮试改结果。</p>
      <label>搁置理由<select value={reason} onChange={e => explain(e.target.value)}>
        <option value="">请选择理由</option>{['题意不明确','可能超出输入范围','需要人工核对'].map(x => <option key={x}>{x}</option>)}
      </select></label>
      <div className="row end"><button onClick={() => setHold(null)}>取消</button>
        <button className="primary" disabled={!reason} onClick={() => { setHold(null); rescan([...exclude, hold], [...reasons,reason]) }}>搁置并重算全班</button></div>
    </Dialog>}
  </div>
}
