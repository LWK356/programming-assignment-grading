import { useState } from 'react'
import { url } from './api'
import { Badge, Dialog, Icon, Pager, Segmented, StatCard, fmt } from './ui'
import type { Me, Events, Metrics, backend__campus__contracts__Event as AuditEvent,
  backend__campus__contracts__ModelStatus as ModelStatus } from './types'
import { Records, useRead } from './AdminUI'
import AdminUsers from './AdminUsers'
import AdminClasses from './AdminClasses'
import './admin.css'

const states = {
  not_configured: '未启用模型', unverified: '尚未验证', available: '最近一次可用', degraded: '最近一次异常',
}

function ModelService() {
  const [version, setVersion] = useState(0)
  const status = useRead<ModelStatus>('admin/model/status', version)
  const metrics = useRead<Metrics>('admin/model/metrics', version)
  const s = status.data
  const m = metrics.data
  return <>
    <div className="between">
      <h1 className="page-title">模型服务</h1>
      <button onClick={() => setVersion(v => v + 1)}><Icon name="refresh"/>刷新状态</button>
    </div>
    <section className="panel stack">
      <div className="between"><h2 className="row"><Icon name="model"/>推理服务</h2><Badge>只读</Badge></div>
      {s ? <>
        <div className="row">
          <strong>{s.mode === 'rules' ? '本机规则模式' : (s.mode === 'cloud' ? '硅基流动 · ' : '本机 SGLang · ') + s.name}</strong>
          <Badge tone={s.state === 'available' ? 'good' : s.state === 'degraded' ? 'warn' : 'neutral'}>{states[s.state]}</Badge>
        </div>
        <p className="muted">{s.configured ? '已配置模型' : '未配置模型'} · {s.fallback === 'rules' && '备用方式为本机规则'}。刷新状态不会触发推理请求。</p>
      </> : status.pending}
    </section>
    {m ? <>
      <div className="stats">
        <StatCard label="推理请求" value={m.attempts}/>
        <StatCard label="格式有效" value={m.valid_responses}/>
        {m.request_limit != null && <StatCard label="本次启动剩余请求" value={Math.max(0, m.request_limit - m.attempts)}/>}
        {m.attempts > 0 && <StatCard label="格式有效率" value={(100 * m.valid_responses / m.attempts).toFixed(1) + '%'}/>}
      </div>
      <p className="muted">统计从本次服务启动开始，重启后清零。格式有效仅代表返回结构符合约定，教师采纳情况需另行统计。</p>
      {!!m.recent.length && <section className="panel stack">
        <div className="between"><h2>最近的推理请求</h2><small>最多保留 12 条 · 不记录原文</small></div>
        <div style={{overflowX:'auto'}}>
          <table style={{width:'100%'}}><thead><tr>
            <th>序号</th><th>任务</th><th>格式</th><th>用时</th><th>输入 / 输出 token</th><th>提示</th>
          </tr></thead><tbody>{m.recent.map(call => <tr key={call.number}>
            <td>#{call.number}</td><td>{{plan:'读题规划',repair:'单稿试改',suggest:'评语草稿'}[call.stage]}</td>
            <td><Badge tone={call.valid ? 'good' : 'warn'}>{call.valid ? '有效' : '未通过'}</Badge></td>
            <td>{call.ms == null ? '—' : call.ms+' ms'}</td><td>{call.prompt ?? '—'} / {call.tokens ?? '—'}</td>
            <td>{call.notice || '—'}</td>
          </tr>)}</tbody></table>
        </div>
        <small>每个候选计一次。失败可能已产生用量，费用以服务商记录为准。</small>
      </section>}
    </> : metrics.pending}
  </>
}

const labels: Record<string, string> = {
  'auth.login':'账号登录','auth.logout':'账号退出','auth.change_password':'本人修改密码','user.create':'创建用户',
  'user.import':'导入学生','user.reset_password':'设置账号密码','user.active':'启用账号','user.disabled':'停用账号',
  'user.rename':'修改姓名','user.role':'调整角色','class.create':'新建教学班','class.update':'修改教学班',
  'membership.add':'分配班级成员','membership.end':'结束班级关系','student.transfer':'学生调班','student.profile':'更新学籍资料',
  'student.transfer_out':'转出本校','student.renumber':'变更学号','archive.lookup':'查阅档案','assignment.issue':'开放作业',
  'assignment.supplement':'补派作业','book.publish':'发布成绩','book.release':'批量发布','book.withdraw':'撤回成绩',
  'book.csv':'导出成绩','book.save':'保存评语草稿','teacher.reply':'教师回复','teacher.confirmed':'确认自述',
  'book.grade':'核对原测','book.plan':'分析题目','book.scan':'课堂质检','book.repair':'复验试改','book.suggest':'评语建议',
  'teacher.revoked':'撤销自述确认','campus.initialize':'初始化联调库'
}

function LogDetail({id, onClose}: {id: string; onClose: () => void}) {
  const {data: event, pending} = useRead<AuditEvent>('admin/audit-logs/' + id)
  const fields = event && [
    ['发生时间', fmt(event.occurred_at)], ['操作人编号', event.actor_id ?? '—'],
    ['操作类型', labels[event.action] ?? event.action], ['记录编号', event.event_id],
    ['对象编号', event.target_id], ['执行结果', event.outcome === 'ok' ? '成功' : '拒绝'],
    ['原因标识', event.reason_code ?? '—'],
  ]
  return <Dialog title="操作详情" onClose={onClose}>
    {fields ? <dl className="adm-details">{fields.map(([k,v]) =>
      <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl> : pending}
  </Dialog>
}

function AuditLogs() {
  const [id, setId] = useState('')
  const [filters, setFilters] = useState({action: '', actor_id: '', target_id: '', outcome: ''})
  const [draft, setDraft] = useState(filters)
  const [page, setPage] = useState(1)
  const [version, setVersion] = useState(0)
  const {data, pending} = useRead<Events>(url('admin/audit-logs', {...filters, page, page_size: 12}), version)
  const dirty = draft.action !== filters.action || draft.outcome !== filters.outcome ||
    draft.actor_id !== filters.actor_id || draft.target_id !== filters.target_id
  const invalid = [draft.actor_id, draft.target_id].some(value => value !== '' && !/^[A-Za-z0-9_-]{1,80}$/.test(value.trim()))
  return <>
    <div className="between"><h1 className="page-title">操作日志</h1><Badge>只读</Badge></div>
    <section className="panel stack">
      <form className="adm-filters adm-audit" onSubmit={e => {
        e.preventDefault()
        if (invalid) return
        const next = {...draft, actor_id: draft.actor_id.trim(), target_id: draft.target_id.trim()}
        setFilters(next)
        setDraft(next)
        setPage(1)
        setVersion(v => v + 1)
      }}>
        <select name="action" aria-label="操作类型" value={draft.action} onChange={e => setDraft({...draft, action: e.target.value})}>
          <option value="">全部操作</option>
          {Object.entries(labels).map(([action, label]) => <option key={action} value={action}>{label}</option>)}
        </select>
        <select name="outcome" aria-label="操作结果" value={draft.outcome} onChange={e => setDraft({...draft, outcome: e.target.value})}>
          <option value="">全部结果</option>
          <option value="ok">成功</option><option value="denied">拒绝</option>
        </select>
        <input name="actor_id" type="search" aria-label="操作人编号" placeholder="操作人编号" value={draft.actor_id}
          onChange={e => setDraft({...draft, actor_id: e.target.value})}/>
        <input name="target_id" type="search" aria-label="对象编号" placeholder="对象编号" value={draft.target_id}
          onChange={e => setDraft({...draft, target_id: e.target.value})}/>
        <button type="submit"><Icon name="search"/>筛选</button>
      </form>
      {dirty && <div className="between">
        {invalid ? <p role="alert">编号须为 1 至 80 位英文字母、数字、下划线或短横线。不筛选时请清空。</p> :
          <p className="muted" role="status">新条件尚未应用。请先筛选或恢复原条件，再翻页。</p>}
        <button type="button" className="small" onClick={() => setDraft(filters)}>恢复原条件</button>
      </div>}
      {data ? <>
        <Records headers={['操作时间', '操作人编号', '事件', '对象编号', '结果', '操作']} empty="暂无匹配的操作记录"
          rows={data.items.map(e => ({id: e.event_id, cells: [
            fmt(e.occurred_at), <span className="mono">{e.actor_id ?? '—'}</span>, labels[e.action] ?? e.action,
            <span className="mono">{e.target_id || '—'}</span>,
            e.outcome === 'ok' ? <Badge tone="good">成功</Badge> : <Badge tone="warn">拒绝</Badge>,
            <button className="small" onClick={() => setId(e.event_id)}>详情</button>,
          ]}))}/>
        <fieldset className="adm-fields" disabled={dirty}>
          <Pager page={data.page} total={data.total} pageSize={data.page_size} onChange={setPage}/>
        </fieldset>
      </> : pending}
    </section>
    {id && <LogDetail id={id} onClose={() => setId('')}/>}
  </>
}

const tabs = ['用户管理', '教学班级', '模型服务', '操作日志'] as const

export default function AdminView({me}: {me: Me}) {
  const [page, setPage] = useState<typeof tabs[number]>('用户管理')
  return <div className="stack adm-root">
    <div className="between"><Segmented options={tabs} value={page} onChange={setPage}/></div>
    {page === '用户管理' && <AdminUsers me={me}/>}
    {page === '教学班级' && <AdminClasses/>}
    {page === '模型服务' && <ModelService/>}
    {page === '操作日志' && <AuditLogs/>}
  </div>
}
