import { useRef, useState } from 'react'
import { isUncertain, login, refreshMe, signOut } from './api'
import { checkedAccount } from './validation'
import { Brand, Dialog, ErrorNotice, Icon } from './ui'

function Exercise() {
  return <div className="preview-scene" aria-label="边界检查示例">
    <div className="sample-grid" />
    <div className="sample-code">
      <div className="sample-bar"><span><Icon name="code"/>count_pass.py</span><span>Python</span></div>
      <pre><span><i>1</i><b>def</b> <em>count_pass</em>(scores):</span>
        <span><i>2</i>    n = <u>0</u></span>
        <span><i>3</i>    <b>for</b> s <b>in</b> scores:</span>
        <span className="sample-focus"><i>4</i>        <b>if</b> s % <u>100</u> &gt;= <u>60</u>:</span>
        <span><i>5</i>            n += <u>1</u></span>
        <span><i>6</i>    <b>return</b> n</span></pre>
    </div>
    <div className="sample-proof">
      <div><Icon name="check"/><strong>原测通过</strong><span>5 / 5</span></div>
      <div><Icon name="warn"/><strong>边界补测</strong><span>发现差异</span></div>
    </div>
  </div>
}

const people = [
  ['学生', '小王', '202311012116', 'class'],
  ['教师', '陈老师', 'T10001', 'ink'],
  ['管理员', '教务', 'admin01', 'roles'],
]
export default function Login({message}: {message: string}) {
  const [error, setError] = useState<unknown>()
  const [busy, setBusy] = useState(false)
  const [account, setAccount] = useState('')
  const password = useRef<HTMLInputElement>(null)
  return <>
    <header className="mast"><div className="shell between">
      <Brand/><span className="edition"><Icon name="class"/>本地演示 · 虚构课堂</span>
    </div></header>
    <main className="login-layout">
      <section className="login-intro">
        <div className="hero-label"><span/> PYTHON  ·  程序设计</div>
        <h1>编程作业工作台</h1>
        <p>学生提交代码，教师核对运行结果，教务管理课程与班级。</p><Exercise/>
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
          <h2>统一登录</h2>
          <p className="muted">使用学号、教师工号或管理员账号登录。</p>
        </div>
        <label>登录账号
          <input name="account" value={account} onChange={e => setAccount(e.target.value)} type="text" autoComplete="username" autoCapitalize="none" spellCheck={false}
            required placeholder="学号、工号或管理员账号" readOnly={busy}/>
        </label>
        <label>登录密码
          <input name="password" ref={password} type="password" autoComplete="current-password"
            maxLength={128} required placeholder="请输入密码" readOnly={busy}/>
        </label>
        {error ? <ErrorNotice error={error}/> : message && <p className="notice" role="status">{message}</p>}
        <button className="primary" disabled={busy}>{busy ? '正在登录…' : '登录工作台'}<Icon name="arrow"/></button>
        <div className="quick"><div className="between"><strong>演示账号</strong><small>选择身份自动填入</small></div>
          <div className="quick-grid">{people.map(([label, name, id, icon]) =>
            <button key={id} type="button" aria-label={'填入' + label + '账号'} disabled={busy} aria-pressed={account === id}
              onClick={() => {
                setAccount(id)
                setError(null)
                if (password.current) password.current.value = 'EduGrade2027'
              }}>
              <Icon name={icon} size={19}/><span>{label}</span><small>{name}</small>
            </button>)}</div>
        </div>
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
