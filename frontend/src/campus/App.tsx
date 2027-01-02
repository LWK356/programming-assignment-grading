import { Component, useEffect, useState, useSyncExternalStore, type ReactNode } from 'react'
import { restore, signOut, snapshot, subscribe, validate } from './api'
import { Brand, ErrorNotice, Icon, Toast } from './ui'
import Login, { ChangePasswordDialog } from './Login'
import type { Me } from './types'
import AdminView from './AdminView'
import TeacherView from './TeacherView'
import StudentView from './StudentView'

const views = { student: StudentView, admin: AdminView, teacher: TeacherView }
const desks = { student: '学生工作台', admin: '教务管理', teacher: '教师工作台' }

function Workspace({me}: {me: Me}) {
  const [changing, setChanging] = useState(false)
  const [passwordPending, setPasswordPending] = useState(false)
  const [exiting, setExiting] = useState(false)
  const [error, setError] = useState<unknown>()
  const View = views[me.role]
  useEffect(() => {
    const onShow = (e: PageTransitionEvent) => { if (e.persisted) void validate() }
    document.addEventListener('visibilitychange', validate)
    window.addEventListener('pageshow', onShow)
    const interval = window.setInterval(validate, 30_000)
    return () => {
      document.removeEventListener('visibilitychange', validate)
      window.removeEventListener('pageshow', onShow)
      clearInterval(interval)
    }
  }, [])
  return <>
    <header className="mast">
      <div className="shell between">
        <div className="row"><Brand/><span className="desk">{desks[me.role]}</span></div>
        <div className="row profile">
          <div className="person"><b>{me.display_name}</b><small>{me.account}</small></div>
          <button className="ghost" aria-label="修改密码" title="修改密码" disabled={exiting} onClick={() => setChanging(true)}>
            <Icon name="key"/><span>修改密码</span>
          </button>
          <button className="ghost" aria-label="退出登录" title="退出登录" disabled={exiting} onClick={async () => {
            setExiting(true)
            try { await signOut() }
            catch (failure) { setError(failure); setExiting(false) }
          }}><Icon name="exit"/><span>退出登录</span></button>
        </div>
      </div>
    </header>
    <main className="shell workspace stack">
      <ErrorNotice error={error}/>
      <View me={me}/>
    </main>
    {changing && <ChangePasswordDialog onClose={() => setChanging(false)}
      pending={passwordPending} setPending={setPasswordPending}/>}
    <Toast/>
  </>
}

export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() {
    if (!this.state.failed) return this.props.children
    return <main className="shell workspace"><section className="panel stack" role="alert">
      <h1>工作台暂时无法显示</h1>
      <p>请检查校园服务版本后重新加载。重新加载会丢失尚未保存的内容。</p>
      <div><button onClick={() => location.reload()}><Icon name="refresh"/>重新加载</button></div>
    </section></main>
  }
}

export default function App() {
  const { me, epoch, message, restoring } = useSyncExternalStore(subscribe, snapshot)
  useEffect(() => { void restore() }, [])
  const role = me?.role
  useEffect(() => { document.title = (role ? desks[role] : '校园登录') + ' · EduGrade' }, [role])
  if (restoring) return <main className="shell workspace" role="status">正在恢复登录…</main>
  return <ErrorBoundary key={epoch}>{me ? <Workspace me={me}/> : <Login message={message}/>}</ErrorBoundary>
}
