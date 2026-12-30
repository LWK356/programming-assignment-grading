// 个人记录只来自受当前账号限制的 v1 路由。自述审核走教师接口，和程序验算分开。
import {api,action,state,h,button,row,col,card,small,panelTitle,badge,editor,field,input,
  select,table,modal,tip,confirmOp,empty,grid} from './ui.js'

const explanationsState={pending:'待教师确认',confirmed:'教师已确认',revoked:'已撤销确认',none:'尚未提交'}
const progressLabel={not_started:'未开始',attempted:'已尝试',passed:'已通过',unavailable:'暂无可用追问',disabled:'未开放'}
const verdict={pass:'验证通过',wrong:'再想一想',unsure:'暂不确定',copied:'请自行构造不同的输入',
  new_fails:'新版仍有差异，请继续订正原题',same:'旧版在这组输入上也正确',viewed:'已查看'}
const attemptName={predict:'预测',locate:'定位',peek:'查看',example:'举例',recall:'回看'}
export function integers(str){
  let a
  try{a=JSON.parse(str)}catch{}
  if(!Array.isArray(a)||!a.every(Number.isSafeInteger))throw new Error('请填写整数列表，例如 [59,60,61]。')
  return a
}
export async function historyView(x,latest){
  const turn=state.view
  const entry=await api('v1/submissions/'+x.submission_id)
  if(turn!==state.view)return
  const code=source=>h('pre','code',source)
  const before=entry.source.split(/\r?\n/),after=latest.source.split(/\r?\n/)
  const changes=[]
  for(let i=0;i<Math.max(before.length,after.length);i++){
    if(before[i]!==after[i])changes.push([i+1,h('code','',before[i]??'—'),h('code','',after[i]??'—')])
  }
  modal('第 '+x.attempt_no+' 稿 · '+x.suite_id,
    small('原测 '+x.passed_count+' / '+x.total_count+' · 试算 '+x.provisional_score+' 分'),code(entry.source),
    latest.submission_id!==x.submission_id?table(['行','本稿','最新稿'],changes,'与最新稿代码相同'):null,
    table(['公开输入','预期','实际'],entry.public_results.map(y=>[JSON.stringify(y.input),y.expected,y.actual])))
}
export async function hints(current,item){
  if(!item.hint_limit)return null
  const path='v1/submissions/'+current.submission_id
  const data=await api(path+'/support')
  const box=h('div','evidence')
  const render=()=>{
    const next=data.hints.length+1
    const more=async()=>{
      const res=await action(path+'/hints',{level:next})
      data.hints.push(res);render()
    }
    box.replaceChildren(...data.hints.map(x=>tip('提示 '+x.level+'　'+x.text)),
      next<=item.hint_limit&&data.current&&data.open&&current.status!=='passed'?
        row(button('查看第 '+next+' 层提示',more,'text'),small('按公开结果生成')):h('span'))
  }
  render()
  return box
}
function attemptForm(info){
  const q=info.challenge,base='v1/learning-rounds/'+info.round_id+'/attempts'
  const ask=body=>action(base,{round_rev:info.rev,...body}).then(()=>state.reload())
  if(q){
    const values=JSON.stringify(q.input)
    const submit=payload=>ask({...payload,challenge_id:q.challenge_id})
    const peek=button('查看结果',()=>submit({kind:'peek'}),'text')
    if(q.kind==='predict'){
      const pick=select('预测输出',[['','请选择输出'],...q.options.map(x=>[x,String(x)]),['unsure','不确定']])
      return col(h('b','','输入 '+values+' 时，本次提交的程序会输出什么？'),
        row(pick,button('提交预测',()=>{
          if(!pick.value)throw new Error('请先选择一个输出。')
          return submit({kind:'predict',pick:pick.value==='unsure'?null:Number(pick.value)})
        },'primary'),peek))
    }
    const pos=q.positions.map(v=>({v,check:input('位置 '+v,'','checkbox')}))
    return col(h('b','','输入 '+values+' 时，哪些位置对新旧程序结果的贡献不同？'),
      row(pos.map(({v,check})=>h('label','checkRow',check,v==='n'?'初始值':'第 '+(Number(v)+1)+' 项'))),
      row(button('提交定位',()=>{
        const positions=pos.filter(x=>x.check.checked).map(x=>x.v)
        if(!positions.length)throw new Error('请至少选择一项。')
        return submit({kind:'locate',positions})
      }),peek))
  }
  if(info.progress.predict_example==='unavailable')return tip('本轮暂无新追问。若新版仍有差异，请先订正。')
  if(info.progress.predict_example==='passed')return tip('已完成预测与举例。可以写下修改原因，或继续练习变式题。')
  const example=input('自己的例子','','text','输入 1 到 8 个整数的列表')
  return col(h('b','','构造一个旧版出错、新版正确的例子。'),row(example,
    button('验证例子',()=>ask({kind:'example',input:integers(example.value)}),'primary')))
}
function explain(info){
  const note=h('textarea')
  note.maxLength=120;note.setAttribute('aria-label','修改原因')
  note.value=info.explanations.at(-1)?.text||''
  const ref=crypto.randomUUID()
  editor('写下修改原因',[field('你改了什么，为什么这样改？',note),small('提交后由任课教师确认，历史说明会保留。')],
    ()=>action('v1/learning-rounds/'+info.round_id+'/explanations',{round_rev:info.rev,text:note.value},ref),'提交自述')
}
export async function learning(rid,work,current){
  const info=await api('v1/learning-rounds/'+rid)
  if(info.archived||current.submission_id!==info.new_submission_id)return null
  const p=info.progress,open=work.state==='open'
  const steps=[['改对原题',p.fix],['预测与举例',p.predict_example],['变式题',p.variant]]
  const variant=work.items.find(x=>x.item_id===info.variant_item_id)
  const record=info.explanations.at(-1)
  const jump=()=>{state.itemID=info.variant_item_id;state.reload()}
  const attempts=info.attempts.slice().reverse().map(x=>[attemptName[x.kind],
    x.input?JSON.stringify(x.input):'—',x.old_actual,x.observed?.actual,verdict[x.verdict]])
  return card(panelTitle('学习记录',small('第 '+current.attempt_no+' 稿 · 对照'+(info.old_submission_id?'上次未通过的原稿':'题目初始代码'))),
    h('div','pad col',row(steps.map(([name,v])=>badge(name+' · '+progressLabel[v],v==='passed'?'good':'sky'))),
      open?attemptForm(info):null,
      attempts.length?h('details','',h('summary','','作答记录 · '+attempts[0][4]),
        table(['步骤','输入','旧版','新版','结果'],attempts)):null,
      row(open?button('写下修改原因',()=>explain(info)):null,small(explanationsState[p.explanation_state]),
        variant?button('练习变式题',jump):null),record?h('p','wrap',record.text):null))
}
export function explanations(items){
  function review(x){
    const revoke=x.state==='confirmed'
    const name=revoke?'撤销确认':'确认自述'
    confirmOp(name,x.title+' · '+x.sid+'。此操作只改变自述的人工确认状态，不改动自动验证或成绩。',
      ()=>api('teacher/review-explanation',{submission_id:x.submission_id,explanation_id:x.explanation_id,
        review_rev:x.review_rev,action:revoke?'revoke':'confirm',confirm:true}),name,revoke?'danger':'primary')
  }
  const entry=x=>h('div','listItem col',
    row(h('b','',x.title),small(x.sid+' · '+x.suite_id),badge(explanationsState[x.state],x.state==='confirmed'?'good':'off')),
    h('p','wrap',x.text),grid(col(small(x.from_starter?'初始代码':'此前原稿'),h('pre','code',x.old_source)),
      col(small('第 '+x.attempt_no+' 稿'),h('pre','code',x.source))),
    row(button(x.state==='confirmed'?'撤销确认':'确认自述',()=>review(x))))
  return card(panelTitle('学生自述',small('教师单独确认修改说明')),items.length?items.map(entry):empty('当前暂无自述。'))
}
