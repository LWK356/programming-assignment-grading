import { useEffect, useState } from 'react'
import { api } from './api'
import type { Group, MyWork } from './types'
import { EmptyState, ErrorNotice, Icon, StatCard } from './ui'

type Topic = {
  code:string; title:string; submitted:number; first_pass:number; corrected:number
  flagged:number; need_fix:number; grades:number; average:number|null; buckets:number[]
}

export default function Insights({group, onGrade}:{group:Group; onGrade:(id:string)=>void}) {
  const [work,setWork]=useState<MyWork>()
  const [selected,select]=useState('')
  const [topics,setTopics]=useState<Topic[]>()
  const [error,setError]=useState<unknown>()
  const current=work?.items.find(x => x.assignment_id===selected) ?? work?.items[0]
  const id=current?.assignment_id
  useEffect(()=>{
    let live=true
    api<MyWork>('teacher/classes/'+group.class_id+'/assignments')
      .then(w=>{if (live) setWork(w)}).catch(e=>{if(live)setError(e)})
    return ()=>{live=false}
  },[group.class_id])
  useEffect(()=>{
    if(!id)return
    let live=true
    setError(undefined)
    api<Topic[]>('teacher/assignments/'+id+'/insights')
      .then(t=>{if(live)setTopics(t)}).catch(e=>{if(live)setError(e)})
    return ()=>{live=false}
  },[id])
  if(!work)return error?<ErrorNotice error={error}/>:<p>正在汇总班级数据…</p>
  if(!current)return <EmptyState>开放作业后即可查看学情。</EmptyState>
  return <div className="stack">
    <div className="between">
      <h1>学情分析</h1>
      <div className="row">
        <select aria-label="分析作业" value={id} onChange={e=>{setTopics(undefined);select(e.target.value)}}>
          {work.items.map(x=><option key={x.assignment_id} value={x.assignment_id}>{x.title} · #{x.assignment_id.slice(-6).toUpperCase()}</option>)}
        </select>
        <button className="primary" disabled={!current.submissions} onClick={()=>onGrade(current.assignment_id)}>去批改<Icon name="arrow"/></button>
      </div>
    </div>
    <div className="stats">
      <StatCard label="应交人数" value={current.expected}/>
      <StatCard label="未交" value={current.expected-current.submitted}/>
      <StatCard label="部分提交" value={current.submitted-current.completed}/>
      <StatCard label="已交齐" value={current.completed} hint={current.expected ? '交齐率 '+(100*current.completed/current.expected).toFixed(1)+'%' : '暂无应交学生'}/>
    </div>
    {error ? <ErrorNotice error={error}/> : !topics ? <p>正在读取分题成绩…</p> :
      topics.map(t=><section key={t.code} className="panel stack">
        <div className="between"><h2>{t.code}　{t.title}</h2><small>已提交 {t.submitted} 人</small></div>
        <div className="insight-grid">
          <div className="stack"><h3>解题过程</h3>
            {['首次提交通过','订正后通过','最新提交待修改','最新提交待复核'].map((name,i)=>{
              const n=[t.first_pass,t.corrected,t.need_fix,t.flagged][i]
              return <div className="meter" key={name}><span>{name}</span><progress max={t.submitted||1} value={n}/><b>{n} 人</b></div>
            })}
          </div>
          <div className="stack"><div className="between"><h3>当前正式成绩</h3>
            <strong>{t.average!==null ? t.grades+' 人 · 均分 '+t.average : '暂未发布'}</strong></div>
            {['低于 60 分','60 至不足 75 分','75 至不足 90 分','90 至 100 分'].map((name,i)=>
              <div className="meter" key={name}><span>{name}</span><progress max={t.grades||1} value={t.buckets[i]}/><b>{t.buckets[i]} 人</b></div>)}
          </div>
        </div>
      </section>)}
    <small>提交进度按派发名单统计。分题数据仅统计教师可见的原题，每题每人只计一次。首次通过与最新提交的状态可能重叠。订正后通过指首次未通过、最新已通过。均分只计当前生效的正式成绩。</small>
  </div>
}
