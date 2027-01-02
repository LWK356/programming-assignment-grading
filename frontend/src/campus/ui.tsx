import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import { ApiError } from './api'

const paths: Record<string, string> = {
  brand:'M3 7 12 3 21 7 12 11Z M3 12l9 4 9-4 M3 17l9 4 9-4',
  users:'M15 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2 M12.5 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M16 3a4 4 0 0 1 0 8 M18 14a5 5 0 0 1 4 5v2',
  class:'M2 6l10-4 10 4-10 4Z M5 8v7l7 3 7-3V8 M22 7v8',
  roles:'M12 2l8 3v6c0 5-4 9-8 11-4-2-8-6-8-11V5Z M8 12l3 3 5-6',
  model:'M2 12h5l3-8 4 16 3-8h5',
  logs:'M4 3h16v18H4Z M8 8h8 M8 12h8 M8 16h5',
  plus:'M12 5v14 M5 12h14',
  search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6',
  upload:'M12 16V3 M7 8l5-5 5 5 M3 15v5h18v-5',
  exit:'M10 4H4v16h6 M8 12h13 M16 7l5 5-5 5',
  key:'M10 14a6 6 0 1 1 4-4L4 20H2v-4l3-3 M16 7h.1',
  close:'M6 6l12 12 M18 6 6 18',
  right:'m9 6 6 6-6 6',left:'m15 6-6 6 6 6',
  arrow:'M3 12h17 M14 6l6 6-6 6',
  refresh:'M20 11a8 8 0 1 0-2 7 M20 4v7h-7',
  book:'M12 6Q8 2 2 4v15q6-2 10 2 4-4 10-2V4q-6-2-10 2v15',
  ink:'M3 21h5L21 8l-5-5L3 16Z M13 6l5 5',
  check:'M4 12l5 5 11-11',
  lock:'M5 10h14v11H5Z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3',
  warn:'M12 3 2 21h20L12 3Zm0 7v4m0 3h.01',
  code:'m6 7-5 5 5 5m12-10 5 5-5 5M14 4l-4 16',
  download:'M12 3v13m-5-5 5 5 5-5M3 16v5h18v-5',
  empty:'M3 13 7 5h10l4 8v6H3ZM3 13h6l1 2h4l1-2h6',
  help:'M3 4h18v13H9l-6 4ZM10 9a2 2 0 1 1 3 2l-1 1m0 2h.01',
}
export function Icon({name, size = 17}: {name: string; size?: number}) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
    <path d={paths[name] ?? paths.book}/>
  </svg>
}

export function Brand() {
  return <div className="brand">
    <svg width="26" height="26" viewBox="0 0 26 26" fill="none" aria-hidden="true">
      <rect x="1" y="1" width="24" height="24" rx="6" fill="#2556dc"/>
      <path d="M7.5 9.5 5 13l2.5 3.5M11.5 13.2 14.2 16l6.3-6.8" stroke="white"
        strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>EduGrade
  </div>
}

export function Dialog({title, children, onClose, wide, busy}: {
  title: string; children: ReactNode; onClose: () => void; wide?: boolean; busy?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useLayoutEffect(() => {
    const node = ref.current!
    node.showModal()
    node.querySelector<HTMLElement>('input:not(:disabled):not([type="hidden"]), select:not(:disabled), textarea:not(:disabled)')?.focus()
    return () => node.close()
  }, [])
  return <dialog ref={ref} aria-label={title} aria-busy={busy} className={wide ? 'wide' : ''}
    onCancel={e => { e.preventDefault(); if (!busy) onClose() }}>
    <div className="dialog-head between">
      <h2>{title}</h2>
      <button type="button" className="ghost icon" disabled={busy} onClick={onClose} aria-label="关闭"><Icon name="close"/></button>
    </div>
    <div className="dialog-body stack">{children}</div>
  </dialog>
}

export function toast(message: string) {
  window.dispatchEvent(new CustomEvent('campus-toast', { detail: message }))
}
export function Toast() {
  const [message, setMessage] = useState('')
  useEffect(() => {
    let timeout: number
    function show(event: Event) {
      clearTimeout(timeout)
      setMessage((event as CustomEvent<string>).detail)
      timeout = window.setTimeout(() => setMessage(''), 3500)
    }
    window.addEventListener('campus-toast', show)
    return () => { window.removeEventListener('campus-toast', show); clearTimeout(timeout) }
  }, [])
  return <div role="status" className="toast" hidden={!message}>{message}</div>
}

export function ErrorNotice({error, onRetry}: {error: unknown; onRetry?: () => void}) {
  const info = error instanceof ApiError ? error : null
  if (!error || info?.stale) return null
  return <div className="error-notice" role="alert">
    <Icon name="warn"/>
    <div>{error instanceof Error ? error.message : String(error)}
      {info && <small>{[info.code, info.field && '字段 ' + info.field, info.request_id && '请求 ' + info.request_id].filter(Boolean).join(' · ')}</small>}
    </div>
    {onRetry && <button type="button" className="small" onClick={onRetry}>重新加载</button>}
  </div>
}

export function Badge({children, tone = 'neutral'}: {
  children: ReactNode; tone?: 'neutral' | 'good' | 'warn' | 'bad' | 'info'
}) {
  return <span className={'badge ' + tone}>{children}</span>
}

export function CodeBlock({code, diff}: {code: string; diff?: boolean}) {
  return <pre className="code-block" tabIndex={0} aria-label={diff ? '代码差异' : '源码'}>
    <code>{code.replace(/\r\n?/g, '\n').split('\n').map((line, i) => {
      const tone = !diff ? '' : /^(@@|--- |\+\+\+ )/.test(line) ? 'meta'
        : line.startsWith('+') ? 'added' : line.startsWith('-') ? 'removed' : ''
      return <span key={i} className={tone} data-line={diff ? '' : i + 1}>{line}{'\n'}</span>
    })}</code>
  </pre>
}

export function StatCard({label, value, hint}: {label: string; value: ReactNode; hint?: ReactNode}) {
  return <div className="stat-card panel"><span>{label}</span><strong>{value}</strong>{hint && <small>{hint}</small>}</div>
}

export function Pager({page, total, pageSize, onChange}: {
  page: number; total: number; pageSize: number; onChange: (n: number) => void
}) {
  const count = Math.max(1, Math.ceil(total / pageSize))
  return <div className="between pager">
    <small>共 {total} 条</small>
    <div className="row">
      <button type="button" className="icon" aria-label="上一页" disabled={page <= 1} onClick={() => onChange(page - 1)}><Icon name="left"/></button>
      <span>{page} / {count}</span>
      <button type="button" className="icon" aria-label="下一页" disabled={page >= count} onClick={() => onChange(page + 1)}><Icon name="right"/></button>
    </div>
  </div>
}

export function EmptyState({children}: {children: ReactNode}) {
  return <div className="empty-state"><Icon name="empty" size={23}/><div>{children}</div></div>
}

export function Segmented<T extends string>({options, value, onChange}: {
  options: readonly T[]; value: T; onChange: (s: T) => void
}) {
  return <div className="segmented" role="group" style={{ gridTemplateColumns: 'repeat(' + options.length + ', minmax(0, 1fr))' }}>
    <span aria-hidden="true" className="segment-slide" style={{
      width: 100 / options.length + '%', transform: 'translateX(' + Math.max(options.indexOf(value), 0) * 100 + '%)',
    }}/>
    {options.map(option => <button type="button" key={option} aria-pressed={option === value}
      onClick={() => onChange(option)}>{option}</button>)}
  </div>
}

export const fmt = (t?: string | null) => t ? t.replace('T', ' ').slice(0, 16) : '—'
