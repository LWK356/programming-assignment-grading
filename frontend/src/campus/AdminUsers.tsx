import { useState } from 'react'
import { api, url } from './api'
import { Badge, Dialog, EmptyState, Icon, Pager, fmt, toast } from './ui'
import { Editor, Records, readText, useRead } from './AdminUI'
import { checkedAccount, checkedName, studentNumber } from './validation'
import type {
  Archive, ChangeStatus, Created, Groups, Identity, Import, Leave, Lookup, Me, Rename, Renumber,
  Reset, RoleChange, StudentEdit, UserCreate, UserPage,
} from './types'

const roles = { student: '学生', teacher: '教师', admin: '管理员' }
const fields = { department: '学院', major: '专业', grade: '年级', administrative_class: '行政班' }
const fieldNames = Object.keys(fields) as (keyof typeof fields)[]
const transferred = (user: Identity) => user.profile?.enrollment_status === 'transferred_out'

function State({user}: {user: Identity}) {
  return transferred(user) ? <Badge>已转出</Badge> :
    user.status === 'active' ? <Badge tone="good">正常</Badge> : <Badge tone="warn">已停用</Badge>
}

function Password({optional = false}: {optional?: boolean}) {
  return <label>{optional ? '初始密码（选填）' : '新密码'}
    <input type="password" name="password" required={!optional} minLength={10} maxLength={128}
      autoComplete="new-password" placeholder="10 至 128 个字符"/>
  </label>
}

function passwordValue(form: FormData, account: string) {
  const value = String(form.get('password') ?? '')
  if (value && (!value.trim() || value === account)) throw new Error('密码不能全为空格或与账号相同。')
  return value
}

type ModalProps = {onClose: () => void; done: (message: string) => void; refresh: () => void}

function AddUser({supervisor, onClose, done, refresh}: ModalProps & {supervisor: boolean}) {
  const [role, setRole] = useState<Identity['role'] | ''>('student')
  // A revoked choice must not silently turn an administrator into a student.
  if (role === 'admin' && !supervisor) setRole('')
  return <Editor title="新增用户" onClose={onClose} submit="创建用户" onConflict={refresh} onSave={async form => {
    if (!role || (role === 'admin' && !supervisor)) throw new Error('权限已变化，请重新选择角色。')
    const value = readText(form, 'account')
    const account = role === 'student' ? studentNumber(value) : checkedAccount(value)
    const password = passwordValue(form, account)
    await api<Identity>('admin/users', {
      account, role, display_name: checkedName(readText(form, 'display_name'), '显示名'),
      ...(password ? {initial_password: password} : {}),
    } satisfies UserCreate)
    done('已创建用户，可在教学班级中添加成员')
  }}>
    <label>角色<select required value={role} onChange={e => setRole(e.target.value as Identity['role'])}>
      {!role && <option value="" disabled>权限已变化，请重新选择角色</option>}
      <option value="student">学生</option><option value="teacher">教师</option>
      {supervisor && <option value="admin">普通管理员</option>}
    </select></label>
    <label>显示名<input name="display_name" required/></label>
    <label>{role === 'student' ? '学号' : '登录账号'}
      <input type="text" name="account" required
        placeholder={role === 'student' ? '5 至 32 位数字，保留开头的 0' : '3 至 32 位字母、数字、下划线或短横线'}/>
    </label>
    <Password optional/>
    <small className="muted">未设密码的账号暂时无法登录，稍后可在用户详情中设置。</small>
  </Editor>
}

function ImportStudents({done, onClose, refresh}: ModalProps) {
  return <Editor title="批量录入学生" submit="确认整批录入" onClose={onClose} onConflict={refresh} onSave={async form => {
    const items: UserCreate[] = []
    for (const [index, line] of String(form.get('rows')).split(/\r?\n/).entries()) {
      if (!line.trim()) continue
      const parts = line.split(/[,，\t]/)
      const row = `第 ${index + 1} 行`
      if (parts.length !== 2) throw new Error(row + '有误，请检查学号和姓名格式。')
      items.push({account: studentNumber(parts[0], row + '学号'), display_name: checkedName(parts[1], row + '姓名'), role: 'student'})
    }
    if (!items.length || items.length > 100) throw new Error('每批限 1 至 100 名学生。')
    const result = await api<Created>('admin/users/import', {items} satisfies Import)
    done(`已录入 ${result.items.length} 名学生，请分别设置密码`)
  }}>
    <label>每行填写学号、姓名，用逗号或制表符分隔
      <textarea name="rows" required rows={8} className="mono" placeholder={'00001,叶同学\n00002,李同学'}/>
    </label>
    <small className="muted">一次最多 100 人，请勿填写表头或密码。若有重复学号，整批取消。</small>
  </Editor>
}

function Summary({user}: {user: Identity}) {
  const info = fieldNames.map(k => user.profile?.[k]).filter(Boolean)
  return <div className="adm-summary">
    <div className="row"><strong>{user.display_name}</strong><span className="mono">{user.account}</span>
      <Badge>{roles[user.role]}</Badge><State user={user}/></div>
    {user.profile && <div>{info.join(' · ') || '学籍资料待补充'}</div>}
    <small className="muted">{user.password_set ? '已设密码' : '待设密码'} · 编号 {user.user_id} · 修订 {user.rev}</small>
  </div>
}

function UserDetails({id, me, done, onClose, refresh}: ModalProps & {id: string; me: Me}) {
  const [version, setVersion] = useState(0)
  const path = 'admin/users/' + id
  const {data, pending} = useRead<Identity>(path, version)
  const [edit, setEdit] = useState<{action: string; original: Identity; archive?: Archive}>()
  const [profileEdits, setProfileEdits] = useState<Partial<Record<keyof typeof fields, string>>>({})
  const u = data ?? edit?.original
  if (!u) return <Dialog title="用户详情" onClose={onClose}>{pending}</Dialog>
  const studentPath = 'admin/students/' + id
  const can = (permission: string) => me.permissions.includes(permission)
  if (edit && (
    (edit.action === '查阅历史档案' && !can('archive.read')) ||
    (edit.action === '转出本校' && !can('students.transfer_out')) ||
    ((edit.action === '变更角色' || edit.original.role === 'admin') && !can('roles.manage'))
  )) {
    setEdit(undefined)
    return null
  }
  const self = me.user_id === id
  const allowed = !self && (u.role !== 'admin' || can('roles.manage'))
  const target = u.role === 'teacher' ? 'admin' : 'teacher'
  const active = u.status === 'active'
  const rev = u.rev
  const actions = transferred(u)
    ? (can('archive.read') ? ['查阅历史档案'] : [])
    : allowed ? [
      '改显示名', u.password_set ? '重置密码' : '设置密码',
      ...(u.role === 'student' ? ['改学号', '学籍资料', ...(can('students.transfer_out') ? ['转出本校'] : [])]
        : can('roles.manage') ? ['变更角色'] : []),
      active ? '停用账号' : '启用账号',
    ] : []
  const archive = edit?.archive
  if (archive) return <Dialog title={'历史档案 · ' + u.display_name} onClose={onClose}>
    <div className="stack">
      {!archive.items.length && <EmptyState>没有当前有效的发布记录</EmptyState>}
      {archive.items.map(x => <div key={x.assignment_id + '/' + x.item_id} className="adm-summary">
        <div className="between"><strong>{x.class_label} · {x.code}</strong><Badge>{x.score} 分</Badge></div>
        <div className="muted">{x.title} · {fmt(x.at)}</div>
        <p className="adm-comment">{x.comment || '暂无评语'}</p>
      </div>)}
    </div>
  </Dialog>
  if (!edit) return <Dialog title="用户详情" onClose={onClose}>
    <div className="stack">
      <Summary user={u}/>
      {actions.length ? <div className="adm-actions">{actions.map(action =>
        <button key={action} className={['停用账号', '转出本校'].includes(action) ? 'danger' : ''}
          onClick={() => {setProfileEdits({}); setEdit({action, original: u})}}>{action}</button>)}</div>
        : <p className="muted">{self ? '请在页面顶部修改本人密码。' :
          transferred(u) ? '该生已转出本校，账号已关闭。' : '此账号由主管维护。'}</p>}
    </div>
  </Dialog>

  const {action, original} = edit
  const conflicted = !actions.includes(action) || original.role !== u.role || u.account !== original.account
  const reloadUser = () => {setVersion(v => v + 1); refresh()}
  return <Editor title={action} onClose={onClose} back={data ? () => setEdit(undefined) : undefined}
    submit={action === '查阅历史档案' ? '确认查阅' : action === '转出本校' ? '确认转出' : '确认保存'}
    disabled={!data || conflicted} onConflict={reloadUser}
    onRecheck={['重置密码', '设置密码', '转出本校'].includes(action) ? reloadUser : undefined}
    onSave={async form => {
      switch (action) {
        case '改显示名':
          await api<Identity>(path, {rev, display_name: checkedName(readText(form, 'display_name'), '显示名')} satisfies Rename, 'PATCH')
          break
        case '重置密码':
        case '设置密码': {
          const new_password = passwordValue(form, u.account)
          if (!new_password || new_password !== form.get('repeat')) throw new Error('两次输入的密码不一致。')
          await api<Identity>(path + '/reset-password', {rev, new_password} satisfies Reset)
          break
        }
        case '改学号':
          await api<Identity>(studentPath + '/renumber', {rev, new_account: studentNumber(readText(form, 'new_account'))} satisfies Renumber)
          break
        case '学籍资料': {
          const profile: StudentEdit['profile'] = {}
          for (const key of fieldNames) {
            const value = profileEdits[key]?.trim()
            if (value === undefined || value === (u.profile?.[key] ?? '')) continue
            if (!/^[^\p{C}]{0,60}$/u.test(value)) throw new Error(fields[key] + '最多 60 个字符，不能包含控制字符或隐藏格式字符。')
            profile[key] = value
          }
          if (!Object.keys(profile).length) throw new Error('请至少修改一项资料。')
          await api<Identity>(studentPath + '/academic-profile', {rev, profile} satisfies StudentEdit, 'PATCH')
          break
        }
        case '转出本校':
          if (readText(form, 'number') !== u.account) throw new Error('学号与当前学生不匹配。')
          await api<Identity>(studentPath + '/transfer-out', {rev, reason: 'school_transfer', confirm: true} satisfies Leave)
          break
        case '查阅历史档案': {
          const reason = form.get('reason')
          if (reason !== 'verified_request' && reason !== 'academic_review') throw new Error('请选择查阅事由。')
          const result = await api<Archive>('admin/archive-lookups', {user_id: id, reason, confirm: true} satisfies Lookup)
          setEdit(current => current === edit ? {...edit, archive: result} : current)
          return
        }
        case '变更角色':
          await api<Identity>(path + '/role', {rev, role: target} satisfies RoleChange, 'PATCH')
          break
        case '启用账号':
        case '停用账号':
          await api<Identity>(path + '/status', {rev, status: active ? 'disabled' : 'active'} satisfies ChangeStatus, 'PATCH')
          break
        default: return
      }
      done(action + '成功')
    }}>
    <Summary user={u}/>
    {!data && pending}
    {conflicted && <p role="alert">账号、角色或状态已变化，请返回详情重新选择操作。</p>}
    {action === '改显示名' && <label>显示名<input name="display_name" required defaultValue={original.display_name}/></label>}
    {(action === '重置密码' || action === '设置密码') && <>
      <Password/><label>再次输入<input name="repeat" type="password" autoComplete="new-password" required maxLength={128}/></label>
      <small className="muted">设置后该账号的所有登录会话都会结束。</small>
    </>}
    {action === '改学号' && <>
      <label>新学号<input name="new_account" type="text" placeholder="5 至 32 位数字" required/></label>
      <p>原成绩和评价保留，旧学号不再分配。学生需要用新学号重新登录。</p>
    </>}
    {action === '学籍资料' && <>
      <div className="adm-actions">{fieldNames.map(k => <label key={k}>{fields[k]}
        <input name={k} value={profileEdits[k] ?? u.profile?.[k] ?? ''}
          onChange={e => setProfileEdits({...profileEdits, [k]: e.target.value})}/>
        {version > 0 && <small className="muted">当前值 {u.profile?.[k] || '空'}</small>}
      </label>)}</div>
      <p>清空字段会移除对应资料，修改行政班不会影响教学班或作业。</p>
    </>}
    {action === '转出本校' && <>
      <p>转出将停用账号、结束全部在读关系和会话，保留历史记录。本版本无法恢复。</p>
      <label>再次输入当前学号确认<input type="text" name="number" required/></label>
    </>}
    {action === '查阅历史档案' && <>
      <label>查阅事由<select name="reason" required defaultValue="">
        <option value="">请选择事由</option><option value="verified_request">已核验的本人申请</option>
        <option value="academic_review">教务复核</option>
      </select></label>
      <p>请先完成核验。本次查阅将记录在操作日志中，仅展示当前有效的成绩和评价。</p>
    </>}
    {action === '变更角色' && <p>变更为{roles[target]}后需要重新登录。请先确认已结束所有任课关系。</p>}
    {action === '停用账号' && <p>停用后会退出所有会话，保留班级关系及历史记录。</p>}
    {action === '启用账号' && <p>该用户将恢复登录权限。</p>}
  </Editor>
}

const defaultFilters = {q: '', class_id: '', status: '', enrollment_status: '', role: '', page: 1}

export default function AdminUsers({me}: {me: Me}) {
  const [modal, setModal] = useState<'create' | 'import' | {id: string}>()
  const [filters, setFilters] = useState(defaultFilters)
  const [version, setVersion] = useState(0)
  const {data, pending} = useRead<UserPage>(url('admin/users', {...filters, page_size: 10}), version)
  const groups = useRead<Groups>('admin/classes', version)
  const refresh = () => setVersion(x => x + 1)
  const onClose = () => setModal(undefined)
  function done(message: string) {
    if (typeof modal === 'string') setFilters(defaultFilters)
    refresh()
    onClose()
    toast(message)
  }
  const supervisor = me.permissions.includes('roles.manage')
  return <>
    <div className="between">
      <div className="row"><h1 className="page-title">用户管理</h1><Badge>{supervisor ? '主管' : '普通管理员'}</Badge></div>
      <div className="row">
        <button onClick={() => setModal('import')}><Icon name="upload"/>批量录入学生</button>
        <button className="primary" onClick={() => setModal('create')}><Icon name="plus"/>新增用户</button>
      </div>
    </div>
    <section className="panel stack">
      <form className="adm-filters" key={JSON.stringify(filters)} onSubmit={event => {
        event.preventDefault()
        const input = new FormData(event.currentTarget)
        setFilters({q: readText(input,'q'), role: readText(input,'role'), status: readText(input,'status'),
          class_id: readText(input,'class_id'), enrollment_status: readText(input,'enrollment_status'), page: 1})
        refresh()
      }}>
        <input type="search" aria-label="搜索用户" name="q" placeholder="姓名、账号或专业" defaultValue={filters.q} maxLength={64}/>
        <select name="role" aria-label="角色" defaultValue={filters.role}><option value="">全部角色</option>
          {Object.entries(roles).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select>
        <select name="class_id" aria-label="教学班" key={String(!!groups.data)} defaultValue={filters.class_id}>
          <option value="">全部教学班</option>
          {groups.data?.items.map(g => <option key={g.class_id} value={g.class_id}>{g.label} · {g.term}</option>)}
        </select>
        <select name="status" aria-label="状态" defaultValue={filters.status}>
          <option value="">全部状态</option><option value="active">正常</option><option value="disabled">已停用</option>
        </select>
        <select name="enrollment_status" aria-label="学籍" defaultValue={filters.enrollment_status}>
          <option value="">全部学籍</option><option value="active">在校</option><option value="transferred_out">已转出</option>
        </select>
        <button type="submit"><Icon name="search"/>查询</button>
      </form>
      {!groups.data && groups.pending}
      {data ? <>
        <Records headers={['用户', '登录账号', '角色', '专业 / 行政班', '状态', '密码', '操作']} empty="没有符合筛选条件的用户"
          rows={data.items.map(u => ({id: u.user_id, cells: [
            <strong>{u.display_name}</strong>, <span className="mono">{u.account}</span>, roles[u.role],
            [u.profile?.major, u.profile?.administrative_class].filter(Boolean).join(' · ') || '—', <State user={u}/>,
            u.password_set ? '已设置' : '待设置',
            <button className="small" onClick={() => setModal({id: u.user_id})}>详情</button>,
          ]}))}/>
        <Pager page={data.page} pageSize={data.page_size} total={data.total} onChange={page => setFilters({...filters, page})}/>
      </> : pending}
    </section>
    {modal === 'create' && <AddUser supervisor={supervisor} onClose={onClose} done={done} refresh={refresh}/>}
    {modal === 'import' && <ImportStudents onClose={onClose} done={done} refresh={refresh}/>}
    {typeof modal === 'object' && <UserDetails id={modal.id} me={me} onClose={onClose} done={done} refresh={refresh}/>}
  </>
}
