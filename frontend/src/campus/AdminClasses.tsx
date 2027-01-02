import { useState } from 'react'
import { api, url } from './api'
import { Badge, EmptyState, Icon, Pager, toast } from './ui'
import { Editor, Records, readText, useRead } from './AdminUI'
import { checkedName } from './validation'
import type { ClassInfo, Confirm, Courses, EditClass, Groups, MemberAdd, Members, Membership, Move, Moved, NewClass, UserPage } from './types'

type Action = {kind: 'new'} | {kind: 'rename' | 'archive' | 'add'; group: ClassInfo}
  | {kind: 'move' | 'end'; group: ClassInfo; member: Membership}
type ChangeProps = {onClose: () => void; done: (groupId: string, message: string) => void; refresh: () => void}

function AddMember({group, members, onClose, done, refresh, version}: ChangeProps & {
  group: ClassInfo; members?: Members; version: number
}) {
  const [kind, setKind] = useState<Membership['kind']>('student')
  const [q, setQuery] = useState('')
  const [filter, setFilter] = useState({q: '', page: 1})
  const search = () => setFilter({q: q.trim(), page: 1})
  const path = url('admin/users', {role: kind, ...filter, available_for: group.class_id, page_size: 20})
  const {data, pending} = useRead<UserPage>(path, version)
  const options = data?.items.filter(u => !members?.items.some(m => m.user_id === u.user_id)) ?? []
  return <Editor title={'添加成员 · ' + group.label} onClose={onClose} submit="添加成员" onConflict={refresh}
    disabled={!members || !options.length || filter.q !== q.trim()} onSave={async form => {
      const user_id = readText(form, 'user_id')
      if (!options.some(u => u.user_id === user_id)) throw new Error('请先选择成员。')
      await api<Membership>('admin/classes/' + group.class_id + '/members', {user_id, kind} satisfies MemberAdd)
      done(group.class_id, '已添加成员')
    }}>
    <label>成员类型<select value={kind} onChange={e => {
      setKind(e.target.value === 'teacher' ? 'teacher' : 'student')
      setQuery('')
      setFilter({q: '', page: 1})
    }}>
      <option value="student">在读学生</option><option value="teacher">任课教师</option>
    </select></label>
    <div className="adm-search">
      <input type="search" aria-label="筛选账号" placeholder="姓名或账号" maxLength={64} value={q}
        onKeyDown={e => {if (e.key === 'Enter') {e.preventDefault(); search()}}} onChange={e => setQuery(e.target.value)}/>
      <button type="button" onClick={search}>查找</button>
    </div>
    {!data ? pending : <>
      <label>选择用户<select name="user_id" key={path} defaultValue="" required>
        <option value="">{options.length ? '请选择成员' : '当前没有可添加的成员'}</option>
        {options.map(u => <option key={u.user_id} value={u.user_id}>{u.display_name} · {u.account}</option>)}
      </select></label>
      {data.total > data.page_size && <Pager page={data.page} pageSize={data.page_size} total={data.total}
        onChange={page => setFilter({...filter, page})}/>}
    </>}
    <small className="muted">同课同期的学生只能在一个班，已在其他班的学生请从原班调班。教师可同时任教多个班。</small>
  </Editor>
}

function termKey(term: string) {
  return term.normalize('NFKC').replace(/\s/g, '').toLowerCase()
}

export default function AdminClasses() {
  const [version, setVersion] = useState(0)
  const [selected, setSelected] = useState('')
  const [course, setCourse] = useState('')
  const [action, setAction] = useState<Action>()
  const courses = useRead<Courses>('admin/courses')
  const groups = useRead<Groups>('admin/classes', version)
  const list = groups.data?.items.filter(g => !course || g.course_id === course) ?? []
  const group = list.find(g => g.class_id === selected) ?? list[0]
  const members = useRead<Members>(group ? 'admin/classes/' + group.class_id + '/members' : '', version)
  const current = action && action.kind !== 'new' && group?.class_id === action.group.class_id ? group : undefined
  const archived = group?.status === 'archived'
  const destinations = current ? list.filter(g => g.status === 'active' && g.class_id !== current.class_id &&
    g.course_id === current.course_id && termKey(g.term) === termKey(current.term)) : []
  const refresh = () => setVersion(v => v + 1)
  const onClose = () => setAction(undefined)
  const done = (groupId: string, message: string) => {
    setSelected(groupId)
    onClose()
    refresh()
    toast(message)
  }

  return <>
    <div className="between">
      <h1 className="page-title">教学班级</h1>
      <button className="primary" disabled={!courses.data?.items.length} onClick={() => setAction({kind: 'new'})}>
        <Icon name="plus"/>新建教学班
      </button>
    </div>
    <div className="adm-split">
      <aside className="panel stack">
        {courses.data ? <label>课程<select value={course} onChange={e => {setCourse(e.target.value); setSelected('')}}>
          <option value="">全部课程</option>
          {courses.data.items.map(c => <option value={c.course_id} key={c.course_id}>{c.course_code} · {c.title}</option>)}
        </select></label> : courses.pending}
        <div className="adm-group-list">
          {list.map(g => <button key={g.class_id} aria-pressed={group.class_id === g.class_id} onClick={() => setSelected(g.class_id)}>
            <strong>{g.label} {g.status === 'archived' && <Badge>已归档</Badge>}</strong>
            <small>{g.course_code} · {g.term} · {g.class_code} 班</small>
            <small>{g.teachers} 位教师 / {g.students} 名学生</small>
          </button>)}
        </div>
      </aside>
      <section className="panel stack">
        {!groups.data ? groups.pending : !group ? <EmptyState>暂无教学班</EmptyState> : <>
          <div className="between">
            <div>
              <h2>{group.label} {archived && <Badge>已归档</Badge>}</h2>
              <small className="muted">{group.title} / {group.term} / {group.class_code} 班</small>
            </div>
            <div className="row">
              <button onClick={() => setAction({kind: 'rename', group})}>更名</button>
              <button onClick={() => setAction({kind: 'archive', group})}>{archived ? '恢复教学班' : '归档'}</button>
              {!archived && <button disabled={!members.data} onClick={() => setAction({kind: 'add', group})}>
                <Icon name="plus"/>添加成员
              </button>}
            </div>
          </div>
          {!members.data ? members.pending : <>
            {!!members.data.conflicting_student_ids.length && <p role="alert">
              <Badge tone="warn">重复在读</Badge> 请核对下方已标注的学生，再决定是否结束多余的班级关系。
            </p>}
            <Records headers={['成员', '账号', '关系', '加入日期', '操作']} empty="暂无班级成员"
              rows={members.data.items.map(m => ({id: m.membership_id, cells: [
                <strong>{m.display_name}</strong>, <span className="mono">{m.account}</span>,
                members.data?.conflicting_student_ids.includes(m.user_id) ? <Badge tone="warn">重复在读</Badge> :
                  <Badge tone={m.kind === 'teacher' ? 'info' : 'neutral'}>{m.kind === 'teacher' ? '任教' : '在读'}</Badge>,
                m.started_at.slice(0, 10),
                <div className="row">
                  {m.kind === 'student' && <button className="small" onClick={() => setAction({kind: 'move', group, member: m})}>调班</button>}
                  <button className="small" onClick={() => setAction({kind: 'end', group, member: m})}>
                    {m.kind === 'teacher' ? '解除任课' : '退班'}
                  </button>
                </div>,
              ]}))}/>
          </>}
        </>}
      </section>
    </div>

    {action?.kind === 'new' && <Editor title="新建教学班" submit="创建教学班" onClose={onClose} onConflict={refresh}
      onSave={async form => {
        const created = await api<ClassInfo>('admin/classes', {
          course_id: readText(form, 'course_id'), term: checkedName(readText(form, 'term'), '学期'),
          class_code: checkedName(readText(form, 'class_code'), '班号'), label: checkedName(readText(form, 'label'), '班级名称'),
        } satisfies NewClass)
        setCourse(created.course_id)
        done(created.class_id, '已创建教学班')
      }}>
      <label>课程<select name="course_id" defaultValue={course || undefined} required>
        {courses.data?.items.map(c => <option key={c.course_id} value={c.course_id}>{c.course_code} · {c.title}</option>)}
      </select></label>
      <label>学期<input name="term" placeholder="例如 2026 秋季" required/></label>
      <label>班号<input name="class_code" placeholder="例如 03" required/></label>
      <label>班级名称<input name="label" required/></label>
    </Editor>}
    {action?.kind === 'add' && <AddMember group={current ?? action.group} version={version}
      members={current?.status === 'active' ? members.data : undefined} refresh={refresh} onClose={onClose} done={done}/>}
    {(action?.kind === 'rename' || action?.kind === 'archive') && <Editor
      title={action.kind === 'rename' ? '修改班名' : action.group.status === 'active' ? '归档教学班' : '恢复教学班'}
      onClose={onClose} onConflict={refresh} submit="确认" disabled={!current || current.status !== action.group.status}
      onSave={async form => {
        if (!current) return
        const body: EditClass = action.kind === 'rename'
          ? {rev: current.rev, label: checkedName(readText(form, 'label'), '新班名')}
          : {rev: current.rev, status: archived ? 'active' : 'archived'}
        await api<ClassInfo>('admin/classes/' + current.class_id, body, 'PATCH')
        done(current.class_id, '已更新教学班')
      }}>
      {!groups.data ? groups.pending : !current || current.status !== action.group.status ?
        <p role="alert">班级状态已变化，请关闭窗口重新核对。</p> :
        <p>当前班名 {current.label} · 修订 {current.rev}</p>}
      {action.kind === 'rename' ? <label>新班名<input name="label" required defaultValue={action.group.label}/></label>
        : <p>{action.group.status === 'archived' ? '恢复后，原有成员可重新访问该班。' : '归档会暂停教学访问，保留成员关系和已发布评价。'}</p>}
    </Editor>}
    {(action?.kind === 'move' || action?.kind === 'end') && <Editor
      title={action.kind === 'move' ? '调换教学班' : '结束班级关系'} onClose={onClose} onConflict={refresh}
      submit={action.kind === 'move' ? '确认调班' : '确认结束'}
      disabled={!current || !members.data?.items.some(m => m.membership_id === action.member.membership_id)
        || (action.kind === 'move' && !destinations.length)}
      onSave={async form => {
        const membership_id = action.member.membership_id
        if (action.kind === 'move') {
          const to_class_id = readText(form, 'to_class_id')
          if (!destinations.some(g => g.class_id === to_class_id)) throw new Error('请选择同课同期的目标班。')
          const result = await api<Moved>('admin/class-transfers', {membership_id, to_class_id, confirm: true} satisfies Move)
          done(result.current.class_id, '已调入目标班级')
        } else {
          await api<Membership>('admin/memberships/' + membership_id, {confirm: true} satisfies Confirm, 'PATCH')
          done(action.group.class_id, '已结束班级关系')
        }
      }}>
      <strong>{action.member.display_name} · {action.member.account} · {action.group.label}</strong>
      {!groups.data ? groups.pending : !members.data ? members.pending :
        !members.data.items.some(m => m.membership_id === action.member.membership_id) && <p>成员关系已变化，请关闭窗口重新核对。</p>}
      {action.kind === 'move' ? <>
        <label>目标班级<select name="to_class_id" defaultValue="" required>
          <option value="">{destinations.length ? '请选择目标班级' : '暂无同课同期的其他活动班'}</option>
          {destinations.map(g => <option key={g.class_id} value={g.class_id}>{g.label} · {g.class_code} 班</option>)}
        </select></label>
        <p>调班后保留原班已发布的成绩和评价，原班教师仍可批改已交作业与回复求助。新班作业需由新班教师补派。</p>
      </> : <p>该成员将失去本班访问权限，原有记录保留。</p>}
    </Editor>}
  </>
}
