// 面向联调的简版师生视图。只读自己的归档；任课与成绩操作交给服务端复核。
import {api,action,state,button,card,table,col,row,h,field,select,title,small,
  badge,panelTitle,modal,editor,confirmOp,input,fmt,empty,tip,mono,url} from './ui.js'

import {grading} from './grading.js'
import {learning,explanations,historyView,hints,integers} from './learning.js'

const buttonLink=(text,fn)=>button(text,fn,'text')
async function archive(){
  const [result,mail]=await Promise.all([api('v1/me/archive'),api('v1/me/inbox')])
  const replies=mail.items.filter(x=>x.question)
  return col(title('成绩与反馈','这里保留本人仍在发布中的成绩和评价，包括转班前的记录。'),
    card(panelTitle('我的成绩'),table(['课程班级','作业','题号','稿次','成绩','已发布评价'],
      result.items.map(x=>[x.class_label,col(x.title,small('#'+x.assignment_id.slice(-6).toUpperCase())),x.code,
        col('第 '+x.attempt_no+' 稿',small(x.effective?'当前成绩':'历史稿次')),
        h('b','score',x.score+' 分'),h('span','wrap',x.comment)]),'暂无已发布成绩')),
    card(panelTitle('教师答疑'),...replies.map(x=>h('div','listItem',
      small('我问 · '+x.question),h('p','',x.comment),small(fmt(x.created_at)))) ,
      replies.length?null:empty('暂无已回复的问题')))
}
async function chooseStudent(){
  const turn=state.view
  const groups=(await api('v1/courses')).items
  const head=title('我的作业','只显示已派发给你的作业。转班前的成绩可在「成绩与反馈」中查看。')
  const choices=[]
  for(const g of groups){
    const cards=(await api(url('v1/courses/'+g.course_id+'/assignments',{class_id:g.class_id}))).items
    for(const a of cards)choices.push([a.assignment_id,g.class_label+'  /  '+a.title+' · #'+a.assignment_id.slice(-6).toUpperCase()])
  }
  if(!choices.length)return col(head,card(empty('暂时没有已派发的作业。')))
  const aid=choices.some(x=>x[0]===state.studentTask)?state.studentTask:choices[0][0]
  const list=select('班级与作业',choices,aid)
  list.onchange=()=>{state.studentTask=list.value;state.itemID='';state.reload()}
  const work=await api('v1/assignments/'+aid)
  const item=work.items.find(x=>x.item_id===state.itemID)||work.items[0]
  const choose=select('题目',work.items.map(x=>[x.item_id,x.code+' · '+x.title]),item.item_id)
  choose.onchange=()=>{state.itemID=choose.value;state.reload()}
  const path='v1/items/'+item.item_id
  const history=(await api(path+'/submissions?limit=100')).items
  const current=history.length?await api('v1/submissions/'+history[0].submission_id):null
  const originals=work.items.filter(x=>x.kind==='original')
  const done=originals.filter(x=>x.remaining_attempts<work.max_attempts).length
  const editable=work.state==='open'
  const progress=await api('v1/assignments/'+aid+'/progress')
  const from=progress.items.find(x=>x.item_id===(item.parent_item_id||item.item_id))
  const own=state.sources
  const code=h('textarea','code')
  const local=own.get(item.item_id)
  code.value=local?.base===(current?.submission_id||'')?local.source:current?.source||item.starter_code
  code.oninput=()=>own.set(item.item_id,{base:current?.submission_id||'',source:code.value})
  code.setAttribute('aria-label','我的代码')
  code.spellcheck=false
  const output=h('div','output',small('试跑使用公开测试，不消耗提交次数。'))
  const custom=input('自定义输入','','text','可选，例如 [59,60,61]')
  async function run(){
    const idea=custom.value.trim()
    const payload=idea?{mode:'custom',input:integers(idea)}:{mode:'public'}
    const source=code.value
    const data=await api(path+'/runs',{source,...payload})
    if(source!==code.value||idea!==custom.value.trim())return
    output.replaceChildren(table([idea?'自定义输入':'公开输入','期望','实际','结果'],data.results.map(x=>[
      mono(JSON.stringify(x.input)),x.expected,x.actual,badge(x.passed?'通过':'待修正',x.passed?'good':'bad')])))
  }
  function submit(){
    const source=code.value
    const key=crypto.randomUUID()
    const extra=item.parent_item_id?{parent_round_id:from?.round_id}:{}
    confirmOp('正式提交','将保存此版本并计入一次提交。还可提交 '+item.remaining_attempts+' 次。',async()=>{
      const saved=await action(path+'/submissions',{source,expected_suite_id:item.suite_id,
        expected_policy_rev:item.policy_rev,...extra},key)
      own.delete(item.item_id);state.itemID=saved.item_id
    },'确认提交','primary')
  }
  const send=button('正式提交',submit,'primary','arrow')
  send.disabled=item.remaining_attempts===0||work.state!=='open'
  function ask(){
    const text=h('textarea');text.maxLength=120
    const key=crypto.randomUUID()
    editor('向任课教师求助',[field('问题（最多 120 字）',text)],
      ()=>action('v1/submissions/'+current.submission_id+'/help-requests',{text:text.value},key),'发送问题')
  }
  const view=current&&!item.parent_item_id
  const [support,progressCard]=view?await Promise.all([
    hints(current,item),from?.round_id?learning(from.round_id,work,current):null
  ]):[]
  if(turn!==state.view)return
  state.studentTask=aid;state.itemID=item.item_id
  const reset=()=>output.replaceChildren(small('代码或输入已改变，请重新试跑。'))
  code.addEventListener('input',reset);custom.oninput=reset
  return col(head,row(list,choose,badge('已交 '+done+'/'+originals.length+' 题',done===originals.length?'good':'sky')),card(panelTitle(item.code+'  '+item.title,badge('还可提交 '+item.remaining_attempts+' 次','student')),
    h('div','pad col',h('b','',item.statement),small(item.input_rule),small(work.note),code,row(custom,button('试跑',run),
      view&&editable&&item.ask_enabled?button('求助',ask):null,send),output,support)),progressCard,
    card(panelTitle('我的提交'),table(['稿次','时间','测试版本','原测','试算分','状态','操作'],history.map(x=>[
      x.attempt_no,fmt(x.submitted_at),x.suite_id,x.passed_count+' / '+x.total_count,x.provisional_score,
      badge({passed:'通过',needs_fix:'待修改',review_required:'待复核'}[x.status],x.status==='passed'?'good':x.status==='review_required'?'pending':'off'),
      buttonLink('查看代码',()=>historyView(x,current))]))))
}
export const student=page=>page==='logs'?archive():chooseStudent()
const total=(n,visible)=>n===visible?n:col(n,small('当前可见 '+visible))
async function classes(k,list){
  const p='teacher/classes/'+k.class_id
  const [members,items]=await Promise.all([api(p+'/members'),api(p+'/assignments')])
  function open(){
    const label=input('作业名称','条件与循环'),template=select('练习内容',[['A3','Q01 统计及格人数'],['A4','Q02 / Q03 累加与取模']])
    editor('布置新作业',[field('作业名称',label),field('练习内容',template),tip('将对当前名册开放 30 天，每道题最多 10 次提交。')],
      ()=>api(p+'/assignments',{template:template.value,title:label.value,confirm:true}),'开放作业')
  }
  async function roster(a){
    const path='teacher/assignments/'+a.assignment_id
    const rows=(await api(path+'/roster')).items
    const late=members.items.filter(m=>!rows.some(x=>x.user_id===m.user_id))
    modal('应交名单 · '+a.title,table(['姓名','匿名前缀','已交原题','原稿数'],rows.map(x=>[
      x.display_name+(x.enrolled?'':'（已调离）'),mono(x.review_code),x.submitted_items+' / '+a.required_items,badge(x.originals+' 份',x.originals?'good':'off')])),
      late.length?panelTitle('新入班学生'):null,
      ...late.map(x=>h('div','pair',x.display_name,buttonLink('补派作业',()=>confirmOp('确认补派',
        '向 '+x.display_name+' 开放 '+a.title,()=>api(path+'/supplement',{user_id:x.user_id,confirm:true}),'确认补派','primary')))))
  }
  return col(title('任教班级','已开始表示至少交过一道原题。交齐按不同原题计算，重复提交与变式不多算。',button('布置作业',open,'primary','plus')),
    row(list),card(panelTitle('班级作业'),table(['作业','原题数','原派发','已开始','已交齐','原稿份数','截止时间','操作'],
      items.items.map(x=>[col(x.title,small('#'+x.assignment_id.slice(-6).toUpperCase())),x.required_items,
        total(x.expected,x.visible_expected),total(x.submitted,x.visible_submitted),total(x.completed,x.visible_completed),
        x.submissions,fmt(x.due_at),buttonLink('查看名单',()=>roster(x))])),
      h('div','inset',small('统计保留原派发记录。学生转出本校后，当前可查看人数可能减少。'))),
    card(panelTitle('当前在读'),table(['姓名','学号','入班日期'],members.items.map(m=>[m.display_name,mono(m.account),m.started_at.slice(0,10)]))))
}
async function queue(k,list){
  const items=await api('teacher/follow-up?class_id='+k.class_id)
  const lines=items.questions.map(x=>card(panelTitle(x.title,small(x.sid)),
    h('div','pad col',h('pre','code',x.source),h('b','',x.text),row(button('回复问题',()=>{
      const t=h('textarea');t.maxLength=500
      editor('回复学生',[field('答复',t)],()=>api('teacher/reply',{
        text:t.value,confirm:true,submission_id:x.submission_id,help_id:x.help_id}),'发送答复')
    },'primary')))))
  return col(title('学生求助与自述','当前教学班中尚未回复的问题和每份最新原稿的修改说明。'),row(list),
    ...(lines.length?lines:[card(empty('当前没有待答问题。'))]),explanations(items.explanations))
}
export async function teacher(page){
  const turn=state.view
  const me=await api('auth/me')
  if(turn!==state.view)return
  const groups=me.teaching_classes
  if(!groups.length)return card(empty('当前没有任教班级，请联系管理员分配。'))
  const k=groups.find(x=>x.class_id===state.classID)||groups[0]
  state.classID=k.class_id
  const list=select('任教班级',groups.map(x=>[x.class_id,x.label+' · '+x.term]),k.class_id)
  list.onchange=()=>{state.classID=list.value;state.bookID='';state.selection='';state.reportSession=null;state.reload()}
  return {class:classes,ink:grading,logs:queue}[page](k,list)
}
