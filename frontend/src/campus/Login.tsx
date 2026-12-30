import { useRef, useState } from 'react'
import { isUncertain, login, refreshMe, signOut } from './api'
import { checkedAccount } from './validation'
import { Brand, Dialog, ErrorNotice, Icon } from './ui'

// A static drawing of a program and its checks. Never uses work from a student's session.
function Exercise() {
  return <svg className="exercise" viewBox="0 0 420 230" fill="none" aria-hidden="true">
    <defs>
      <pattern id="grid" width="16" height="16" patternUnits="userSpaceOnUse">
        <circle cx="1" cy="1" r=".85" fill="#d4d4d8"/>
      </pattern>
    </defs>
    <rect width="420" height="230" fill="url(#grid)"/>
    <path stroke="#d4d4d8" strokeDasharray="4 5" d="M0 33h420M0 193h420M49 0v230M369 0v230"/>
    <path stroke="#a1a1aa" d="M44 33h10m-5-5v10m315 155h10m-5-5v10"/>
    <rect x="65" y="33" width="246" height="160" rx="10" fill="white" stroke="#d4d4d8"/>
    <rect x="73" y="41" width="230" height="144" rx="6" fill="#0f1012"/>
    <g fill="#71717a">{[88,98,108].map(x => <circle key={x} cx={x} cy="54" r="2.5"/>)}</g>
    <path stroke="#303035" d="M73 67h230M108 82v85"/>
    <g fill="#a1a1aa" fontFamily="Consolas, monospace" fontSize="12">
      {[1,2,3,4].map(n => <text x="89" y={72 + n * 22} key={n}>{n}</text>)}
      <g fill="#f4f4f5">
        <text x="122" y="94">def solve(a):</text>
        <text x="140" y="116">return sum(</text>
        <text x="152" y="138">x &gt;= 60</text>
        <text x="152" y="160">for x in a)</text>
      </g>
    </g>
    <rect x="229" y="121" width="140" height="48" rx="8" fill="white" stroke="#d4d4d8"/>
    <g stroke="#18181b" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
      <circle cx="251" cy="145" r="9"/><path d="m247 145 3 3 5-6"/>
    </g>
    <text x="268" y="149" fill="#18181b" fontSize="12">公开样例通过</text>
  </svg>
}

export default function Login({message}: {message: string}) {
  const [error, setError] = useState<unknown>()
  const [busy, setBusy] = useState(false)
  const password = useRef<HTMLInputElement>(null)
  return <>
    <header className="mast"><div className="shell between">
      <Brand/><span className="edition"><Icon name="class"/>校园版</span>
    </div></header>
    <main className="login-layout">
      <section className="login-intro">
        <Exercise/>
        <h1>编程作业工作台</h1>
        <p>在同一处完成练习、批改与教学管理。</p>
      </section>
      <form className="login-form panel" onSubmit={async e => {
        e.preventDefault()
        if (busy) return
        const form = new FormData(e.currentTarget)
        setBusy(true)
        setError(null)
        try {
          await login({ account: checkedAccount(String(form.get('account') ?? '')), password: String(form.get('password')) })
        } catch (failure) {
          setError(failure)
          if (password.current) {
            password.current.value = ''
            password.current.focus()
          }
        } finally { setBusy(false) }
      }}>
        <div>
          <h2>账号登录</h2>
          <p className="muted">登录后自动进入对应身份的工作台。</p>
        </div>
        <label>登录账号
          <input name="account" type="text" autoComplete="username" autoCapitalize="none" spellCheck={false}
            required placeholder="学号、工号或管理员账号" readOnly={busy}/>
        </label>
        <label>登录密码
          <input name="password" ref={password} type="password" autoComplete="current-password"
            maxLength={128} required placeholder="请输入密码" readOnly={busy}/>
        </label>
        {error ? <ErrorNotice error={error}/> : message && <p className="notice" role="status">{message}</p>}
        <button className="primary" disabled={busy}>{busy ? '正在登录…' : '登录工作台'}<Icon name="arrow"/></button>
        <small className="login-help"><Icon name="lock" size={15}/>忘记密码请联系学校管理员</small>
      </form>
    </main>
  </>
}

export function ChangePasswordDialog({onClose, pending, setPending}: {
  onClose: () => void; pending: boolean; setPending: (pending: boolean) => void
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<unknown>()
  const [checked, setChecked] = useState(false)
  async function recheck() {
    setBusy(true)
    setError(null)
    try {
      await refreshMe()
      setPending(false)
      setChecked(true)
    } catch (failure) { setError(failure) }
    finally { setBusy(false) }
  }
  return <Dialog title="修改密码" onClose={onClose} busy={busy}>
    {pending ? <>
      <p className="notice" role="alert">操作结果待确认。请先重新查询登录状态，再决定是否重试。若会话已结束，请用新密码尝试登录。</p>
      <ErrorNotice error={error}/>
      <div className="row end"><button disabled={busy} onClick={recheck}><Icon name="refresh"/>重新查询</button></div>
    </> : <form className="stack" onSubmit={async e => {
      e.preventDefault()
      if (busy || pending) return
      const data = new FormData(e.currentTarget)
      if (data.get('next') !== data.get('again')) {
        setError(new Error('两次输入的新密码不一致。'))
        return
      }
      setBusy(true)
      setError(null)
      setChecked(false)
      try { await signOut({old_password: String(data.get('old')), new_password: String(data.get('next'))}) }
      catch (failure) {
        if (isUncertain(failure)) setPending(true)
        else setError(failure)
      }
      finally { setBusy(false) }
    }}>
      <label>原密码<input name="old" autoComplete="current-password" type="password" maxLength={128} required/></label>
      <label>新密码<input name="next" autoComplete="new-password" type="password" minLength={10} maxLength={128} placeholder="10 至 128 个字符" required/></label>
      <label>确认新密码<input name="again" autoComplete="new-password" type="password" minLength={10} maxLength={128} required/></label>
      <small>修改后，所有设备都需要重新登录。请先保存正在编辑的内容。</small>
      {checked && <p className="notice" role="status">已查询，当前会话仍有效。请核对后再决定是否重新修改。</p>}
      <ErrorNotice error={error}/>
      <div className="row end">
        <button type="button" disabled={busy} onClick={onClose}>取消</button>
        <button className="primary" disabled={busy}>{busy ? '正在修改…' : '确认修改'}</button>
      </div>
    </form>}
  </Dialog>
}
