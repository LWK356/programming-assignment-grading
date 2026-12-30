import { useEffect, useState, type ReactNode } from 'react'
import { api, ApiError, isUncertain } from './api'
import { Dialog, EmptyState, ErrorNotice } from './ui'

// Tie each read to its filters and record ID, including the first render after switching rows.
export function useRead<T>(path: string, version = 0) {
  const [retry, setRetry] = useState(0)
  const [result, setResult] = useState<{key: string; data?: T; error?: unknown}>()
  const key = JSON.stringify([path, version, retry])
  useEffect(() => {
    let active = true
    if (path) api<T>(path).then(
      data => { if (active) setResult({key, data}) },
      error => { if (active) setResult({key, error}) },
    )
    return () => { active = false }
  }, [path, key])
  const current = result?.key === key ? result : undefined
  const pending = current?.error
    ? <ErrorNotice error={current.error} onRetry={() => setRetry(x => x + 1)} />
    : <p className="muted" role="status">正在读取…</p>
  return { data: current?.data, pending }
}

export function Records({headers, rows, empty}: {
  headers: string[]; rows: {id: string; cells: ReactNode[]}[]; empty: string
}) {
  if (!rows.length) return <EmptyState>{empty}</EmptyState>
  return <div className="table-wrap adm-records">
    <table>
      <thead><tr>{headers.map(h => <th key={h} scope="col">{h}</th>)}</tr></thead>
      <tbody>{rows.map(({id, cells}) => <tr key={id}>{cells.map((cell, i) =>
        <td key={headers[i]} data-label={headers[i]}><div>{cell}</div></td>)}</tr>)}</tbody>
    </table>
  </div>
}

export function readText(data: FormData, name: string) {
  return String(data.get(name) ?? '').trim()
}

export function Editor({title, onClose, onSave, onConflict, children, submit, disabled, back, onRecheck}: {
  title: string; onClose: () => void; onSave: (form: FormData) => Promise<void>
  onConflict?: () => void; children: ReactNode; submit: string; disabled?: boolean; back?: () => void
  onRecheck?: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  const [requestedCheck, setRequestedCheck] = useState(false)
  const conflict = error instanceof ApiError && error.status === 409
  const courseConflict = conflict && error.code === 'COURSE_TERM_CONFLICT'
  const uncertain = onRecheck && isUncertain(error)
  const blocked = courseConflict || uncertain
  const inaccessible = error instanceof ApiError && [403, 404].includes(error.status)
  function leave(next: () => void) {
    if (uncertain) onRecheck()
    next()
  }
  return <Dialog title={title} onClose={() => leave(onClose)} busy={busy}>
    {inaccessible ? <ErrorNotice error={error}/> :
      <form autoComplete="off" onSubmit={async event => {
        event.preventDefault()
        if (busy || disabled || blocked) return
        const input = new FormData(event.currentTarget)
        setBusy(true)
        setRequestedCheck(false)
        setError(undefined)
        try {
          await onSave(input)
        } catch (e) {
          setError(e)
          if (e instanceof ApiError && e.status === 409) onConflict?.()
        } finally {
          setBusy(false)
        }
      }}>
        <fieldset disabled={busy} className="stack adm-fields">
          {children}
          {error != null && !uncertain && <ErrorNotice error={error}/>}
          {courseConflict && <p role="alert">该学生已在同课同期的其他班级。请关闭窗口，在原班名单中选择「调班」。系统不会替你退班。</p>}
          {uncertain && <div className="stack notice" role="alert">
            <p>操作结果待确认。请先重新查询用户状态并核对操作日志，确认未生效后再手动重试。</p>
            {error instanceof ApiError && <small>{error.code}{error.request_id && ' · 请求 ' + error.request_id}</small>}
            <button type="button" onClick={() => {
              // UserDetails blocks writes until a fresh revision has been read.
              onRecheck()
              setError(undefined)
              setRequestedCheck(true)
            }}>重新查询</button>
          </div>}
          {requestedCheck && <p className="muted" role="status">请核对最新状态、修订号和操作日志，确认未生效后再手动重试。</p>}
          {conflict && onConflict && !blocked && <p className="muted">记录有冲突，已请求最新数据。请核对当前资料和输入内容后再确认。</p>}
          <div className="adm-submit row">
            <button type="button" onClick={() => leave(back ?? onClose)}>{back ? '返回详情' : '取消'}</button>
            <button type="submit" className="primary" disabled={disabled || blocked}>{busy ? '处理中…' : submit}</button>
          </div>
        </fieldset>
      </form>}
  </Dialog>
}
