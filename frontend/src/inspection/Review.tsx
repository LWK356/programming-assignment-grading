import { useEffect, useRef } from 'react'
import type { Attempt, Candidate, FixRequest, Row, Session } from './types'
import { Badge, Code, ErrorNotice, Icon, Proof } from './ui'
import { simulated } from './api'

type Props = {
  draft?: string; edit: (code: string) => void
  row: Row; session: Session; attempt?: Attempt; candidate?: Candidate; back: () => void
  submit: (data: FixRequest) => void; model: boolean; busy: boolean
  error: string; expired: boolean; refresh: () => void
}
export function Review({ draft, edit, row, session, attempt, candidate, back, submit, model, busy, error, expired, refresh }: Props) {
  const { request, report } = session
  const source = simulated ? '' : request.students[row.id]
  const code = draft ?? source
  const eligible = row.status === 'flag' || row.status === 'old'
  const ready = eligible && report.holdout > 0 && !expired
  const fix = attempt?.result
  const editable = ready || draft !== undefined || (expired && eligible)
  const editor = useRef<HTMLTextAreaElement>(null)
  const verification = useRef<HTMLElement>(null)
  const lastShown = useRef(attempt)
  useEffect(() => {
    if (!busy && !error && attempt && lastShown.current !== attempt) {
      lastShown.current = attempt
      verification.current?.focus({ preventScroll: true })
      verification.current?.scrollIntoView({ block: 'start' })
    }
  }, [attempt, busy, error])
  const valid = code.trim() && [...code].length <= 10000
  // 候选由教师点击后才写入，已有手改时先确认，避免盖掉。
  function fill(next: string) {
    if (draft !== undefined && !confirm('手动试改框里有手改内容，用模型候选替换？')) return
    edit(next)
    editor.current?.focus()
  }
  return <div className="stack">
    <div className="row between">
      <div className="row"><button onClick={back}><Icon name="back"/>返回报告</button><h2>提交 {row.id}</h2><Badge value={row.status}/></div>
      <span className="hint">候选仅供复核，原始提交状态和成绩保持不变</span>
    </div>
    <ErrorNotice error={error || (expired ? '报告已过期，请重新质检。' : '')}>{expired && <button onClick={refresh}>重新质检</button>}</ErrorNotice>
    {fix && !error && <section className="sheet" id="verification" ref={verification} tabIndex={-1}>
      <div className="sheet-heading"><h2>{attempt.mode === 'manual' ? '手改验证' : 'AI 修复验证'}</h2>
        <span className={'badge ' + (fix.ok ? 'clear' : 'old')}>{fix.ok ? '通过本轮验证' : '未通过验证'}</span>
      </div>
      <div className="pad stack">
        {attempt.mode === 'manual' && code !== attempt.submitted && <p className="notice caution">手改内容已变化。本次结论仅针对上次提交，请重新验证。</p>}
        {attempt.mode === 'model' && fix.ok && draft !== undefined && code !== fix.code &&
          <p className="notice caution">手动试改框与模型候选不同。本次结论仅针对模型候选，请重新验证。</p>}
        {!fix.ok && attempt.submitted === source && <p className="notice caution">这次验证的就是学生原稿，还没有改动，所以结果和质检一样。</p>}
        <p className={'notice ' + (fix.ok ? 'positive' : 'caution')}>{fix.message}{fix.ok && <strong className="verdict-note">仅候选通过验证，未覆盖原稿或更改成绩。</strong>}</p>
        {fix.ok && <>
          {fix.diff ? <Code label="最终差异 Diff" source={fix.diff} diff/> : <p>候选与原稿没有文本差异。</p>}
          <details className="compare">
            <summary>{source ? '对照完整函数 · 学生原稿与通过验证的候选' : '查看完整候选函数'}</summary>
            <div className="pair">
              {source && <Code label="学生原稿" source={source}/>}
              <Code label="通过验证的候选" source={fix.code}/>
            </div>
          </details>
          {attempt.mode === 'model' && fix.say?.shown === true && fix.say.match >= 0.9 &&
            <p>与运行结果核对过的说明　{fix.say.text}（吻合度 {Math.round(fix.say.match * 100)}%）</p>}
          {fix.reason && <p><strong>{attempt.mode === 'model' ? '模型解释（未核实）' : '修订来源'}</strong>　{fix.reason}</p>}
        </>}
        <h3>尝试记录 <small>共 {fix.trace.length} 轮</small></h3>
        {fix.trace.map(t => <details className="round" key={t.turn} open={!fix.ok && t.turn === fix.trace.at(-1)?.turn}>
          <summary>第 {t.turn} 轮　{t.n} 份候选，{t.valid} 份可执行评估</summary>
          {typeof t.issue === 'string' ? <p>{t.issue || '没有返回详细原因'}</p> :
            t.issue?.length ? t.issue.map((item, i) => <Proof key={i} item={item}/>) :
            <p className="hint">本轮没有返回可见反例，以最终验证结论为准。</p>}
        </details>)}
      </div>
    </section>}
    <div className="work-grid review-grid">
      <section className="sheet">
        <div className="sheet-heading"><h2><Icon name="search"/>复核证据</h2>
          {row.failures !== undefined && <span className="hint">{row.failures} 次差异，展示 {row.hits.length} 例</span>}
        </div>
        <div className="pad stack">
          {!simulated && <div className="stack tight"><h3>{request.task.title || request.task.function}</h3>
            <p>{request.task.prompt}</p>
            {request.task.rubric && <p className="hint">{request.task.rubric}</p>}
          </div>}
          {row.note && <p className="notice caution">{row.note}</p>}
          {!row.hits.length && <p>{row.status === 'skip' ? '本份未完成检查，请核对代码是否符合运行要求。' : '当前检查没有返回可复现的差异，仍可能有未覆盖的情况。'}</p>}
          {row.hits.map((hit,i) => <div key={i} className="stack tight">
            <h3><span className="tag">{hit.source}</span> {report.tools?.[hit.tool] ?? hit.tool}</h3>
            <Proof item={hit}/>
          </div>)}
        </div>
      </section>
      <section className="sheet">
        <div className="sheet-heading"><h2><Icon name="code"/>单份复核</h2><span className="hint">独立留出 {report.holdout} 组</span></div>
        <div className="pad stack">
          {source && (!fix?.ok || error) && <Code label={'原稿 / ' + row.id + '.py'} source={source}/>}
          {!source && <p>模拟报告不关联本次导入的源码。</p>}
          {candidate && <div className="stack tight">
            <Code label={'AI 候选 · ' + (candidate.token === report.token && !expired ? '已通过本轮验证' : '报告已更新，请重新验证')} source={candidate.code}/>
            {editable && <div className="row">
              <button disabled={busy || code === candidate.code} onClick={() => fill(candidate.code)}>{code === candidate.code ? '已填入手动试改框' : '填入手动试改框'}</button>
              <span className="hint">可继续修改再验证，学生原稿和成绩不变。</span>
            </div>}
          </div>}
          {!ready && !expired && <p className="notice">{!eligible ? '仅可试改有差异的提交。' : '没有独立留出输入，请提供参考答案或教师留出测试后重新质检。'}</p>}
          {editable && <>
              <label>手动试改 <small>只填写已核实来源的完整函数</small>
                <textarea ref={editor} className="mono" rows={Math.min(10,Math.max(4,code.split('\n').length + 1))}
                  spellCheck={false} value={code} onChange={e => edit(e.target.value)}/>
              </label>
              <div className="row between">
                <small>{draft === undefined ? '尚未改动' : '草稿仅在本页保留，可复制。刷新或更换作业会清除。'}</small>
                {draft !== undefined && <button className="link" onClick={() => {
                  if (confirm('丢弃这份手改草稿，恢复学生原稿？')) edit(source)
                }}>恢复学生原稿</button>}
              </div>
              {!valid && <p className="error-text">请填写 1–10000 字的完整函数。</p>}
              <div className="row">
                <button className="primary" disabled={busy || !ready || !valid} onClick={() => submit({ id: row.id, token: report.token, mode: 'manual', code })}>验证手动修改</button>
                <button disabled={busy || !ready || !model} onClick={() => submit({ id: row.id, token: report.token, mode: 'model' })}><Icon name="spark"/>AI 修复并验证</button>
              </div>
              {!model && ready && <p className="hint">模型未启用，仍可手动修改并验证。</p>}
              {model && ready && !candidate && <p className="hint">「AI 修复并验证」通过后，AI 候选会显示在原稿下方，可一键填入编辑框。</p>}
            </>}
        </div>
      </section>
    </div>
  </div>
}
