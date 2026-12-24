import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react'
import type { Evidence, Status } from './types'

const paths = {
  upload: 'M12 16V3m-5 5 5-5 5 5M4 14v5a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5',
  document: 'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8ZM14 2v6h6M8 12h8m-8 4h6',
  people: 'M14 20v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M8 3a4 4 0 1 0 .01 8A4 4 0 0 0 8 3m8 1a3.5 3.5 0 0 1 0 7m2 3q4 1 4 6',
  close:'m6 6 12 12M6 18 18 6', plus:'M12 5v14M5 12h14',
  back:'M20 12H4l7-7M4 12l7 7', next:'M4 12h16l-7-7m7 7-7 7', down:'m6 9 6 6 6-6',
  right:'m9 6 6 6-6 6', check:'m4 12 5 5L20 6',
  refresh:'M20 10a8 8 0 1 0-1 7M20 4v6h-6',
  bubble:'M3 6q0-3 3-3h12q3 0 3 3v9q0 3-3 3H9l-6 4ZM9 9q0-3 3-3t3 2.5Q15 10 12 11v1m0 3h.01',
  lab:'M8 3h8M10 3v6L4 19q-.8 2 2 2h12q2.8 0 2-2L14 9V3M8 14h8',
  spark:'M10 4q1 8 8 9-7 1-8 9-1-8-8-9 7-1 8-9ZM18 2v6m-3-3h6',
  shield:'m12 2 8 3v6q0 7-8 11-8-4-8-11V5ZM8 11l3 3 5-5',
  rule:'M10 6h11M10 12h11M10 18h11M3 5l1 1 2-2M3 11l1 1 2-2M3 17l1 1 2-2',
  search:'M10 3a7 7 0 1 0 .01 14A7 7 0 0 0 10 3m5 12 6 6',
  code:'m6 7-5 5 5 5m12-10 5 5-5 5M14 4l-4 16',
  trash:'M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 10v7m4-7v7',
  help:'M12 2a10 10 0 1 0 .01 20A10 10 0 0 0 12 2M9 9a3 3 0 1 1 5 2l-2 1.5V14m0 3h.01',
  flag:'M5 22V3q4-2 8 0t7 0v11q-3 2-7 0t-8 0',
  list:'M4 4h16v16H4zM4 9h16M9 9v11',
  warn:'M12 3 2 21h20L12 3Zm0 7v4m0 3h.01',
}
export function Icon({ name, size = 18 }: { name: keyof typeof paths; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={paths[name]} /></svg>
}
export function Brand() {
  return <div className="brand">
    <svg width="36" height="34" viewBox="0 0 40 36" fill="none" aria-hidden="true">
      <path fill="#3069fa" d="M1 3Q11 2 19 9V34Q12 28 1 28Z"/>
      <path fill="#1848d9" d="M39 3Q29 2 21 9V34Q28 28 39 28Z"/>
      <path fill="#719eff" d="M21 9Q29 2 39 3L21 23Z"/>
      <path d="m25 18 3 3 7-9" stroke="white" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round"/>
    </svg>EduGrade<span>教师工作台</span>
  </div>
}
export function Dialog({ title, children, close }: {
  title: string; children: ReactNode; close: () => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useLayoutEffect(() => {
    const node = ref.current!
    node.showModal()
    node.querySelector<HTMLElement>('input:not(:disabled), select, textarea')?.focus()
    return () => node.close()
  }, [])
  return <dialog ref={ref} aria-label={title} onCancel={e => { e.preventDefault(); close() }}>
    <div className="row between dialog-heading"><h2>{title}</h2>
      <button className="icon" onClick={close} aria-label="关闭"><Icon name="close"/></button>
    </div>
    <div className="pad stack">{children}</div>
  </dialog>
}

export const statuses: Record<Status, string> = {
  flag: '原测通过，待复核', old: '原测未过', clear: '暂未发现问题', skip: '未检查',
}
export function Badge({ value }: { value: Status }) {
  return <span className={'badge ' + value}>{statuses[value]}</span>
}
export function FileButton({ children, accept, multiple, onRead, className = 'link' }: {
  children: ReactNode; accept: string; multiple?: boolean; onRead: (files: File[]) => void; className?: string
}) {
  const input = useRef<HTMLInputElement>(null)
  return <>
    <input hidden type="file" accept={accept} multiple={multiple} ref={input} onChange={event => {
      const files = Array.from(event.target.files ?? [])
      event.target.value = ''
      if (files.length) onRead(files)
    }}/>
    <button className={className} onClick={() => input.current?.click()}><Icon name="upload" size={16}/>{children}</button>
  </>
}

function PythonLine({ line }: { line: string }) {
  const tokens = line.split(/(#[^\n]*|\b(?:if|else|for|in|while|def|return|and|or|not|is|None|True|False|elif|break|continue|\d+)\b|\b\w+(?=\())/g)
  return tokens.map((text, i) => {
    if (i % 2 === 0) return text
    const kind = text.startsWith('#') ? 'comment' : /^\d/.test(text) ? 'number'
      : tokens[i + 1]?.startsWith('(') ? 'func' : 'kw'
    return <span key={i} className={kind}>{text}</span>
  })
}
export function Code({ source, label, diff = false }: { source: string; label: string; diff?: boolean }) {
  const [wrap, setWrap] = useState(true)
  return <div className="code-view">
    <div className="between row code-head"><span><Icon name="code" size={16}/>{label}</span>
      <button className="plain" onClick={() => setWrap(!wrap)}>{wrap ? '取消换行' : '自动换行'}</button>
    </div>
    <pre tabIndex={0} aria-label={label} className={wrap ? 'wrap' : ''}><code>
      {source.split(/\r?\n/).map((line, i) => <span key={i} className={'line ' +
        (diff && i > 1 ? line.startsWith('-') ? 'minus' : line.startsWith('+') ? 'added' : '' : '')}>
        <span className="ln" aria-hidden="true">{i + 1}</span><span>{diff ? line : <PythonLine line={line}/>}</span>
      </span>)}
    </code></pre>
  </div>
}
export function Proof({ item }: { item: Evidence }) {
  return <dl className="proof">
    <div><dt>输入参数</dt><dd>{item.args ? JSON.stringify(item.args) : '静态检查'}</dd></div>
    <div><dt>期望输出</dt><dd>{item.want}</dd></div>
    <div><dt>实际输出</dt><dd>{item.got}</dd></div>
  </dl>
}

export function ErrorNotice({ error, children }: { error: string; children?: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => { if (error) ref.current?.focus() }, [error])
  return error ? <div className="notice error" tabIndex={-1} ref={ref} role="alert">{error}{children}</div> : null
}

export function Waiting({ text }: { text: string }) {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    const start = Date.now()
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - start) / 1000)), 1000)
    return () => clearInterval(timer)
  }, [])
  return <div className="waiting"><div className="row"><span className="spinner"/><span role="status">{text}</span>
    <span>已等待 {seconds} 秒</span></div></div>
}
