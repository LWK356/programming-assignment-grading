// 面向联调的简版师生视图。只读自己的归档；任课与成绩操作交给服务端复核。
import {api,action,state,button,card,table,col,row,h,field,select,title,small,
  badge,panelTitle,modal,editor,confirmOp,input,fmt,empty,tip,grid,mono,toast,url} from './ui.js'

const buttonLink=(text,fn)=>button(text,fn,'text')
async function archive(){
  const [result,mail]=await Promise.all([api('v1/me/archive'),api('v1/me/inbox')])
  const replies=mail.items.filter(x=>x.question)
  return col(title('成绩与反馈','这里保留本人仍在发布中的成绩和评价，包括转班前的记录。'),
    card(panelTitle('我的成绩'),table(['课程班级','作业','题号','稿次','成绩','已发布评价'],
      result.items.map(x=>[x.class_label,x.title,x.code,col('第 '+x.attempt_no+' 稿',small(x.effective?'当前成绩':'历史稿次')),
        h('b','score',x.score+' 分'),h('span','wrap',x.comment)]),'暂无已发布成绩')),
    card(panelTitle('教师答疑'),...replies.map(x=>h('div','listItem',
      small('我问 · '+x.question),h('p','',x.comment),small(fmt(x.created_at)))) ,
      replies.length?null:empty('暂无已回复的问题')))
}
async function chooseStudent(){
  const groups=(await api('v1/courses')).items
  const head=title('我的作业','只显示已派发给你的作业。转班前的成绩可在「成绩与反馈」中查看。')
  const choices=[]
  for(const g of groups){
    const cards=(await api(url('v1/courses/'+g.course_id+'/assignments',{class_id:g.class_id}))).items
    for(const a of cards)choices.push([a.assignment_id,g.class_label+'  /  '+a.title])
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
  const code=h('textarea','code')
  code.value=current?.source||item.starter_code
  code.setAttribute('aria-label','我的代码')
  code.spellcheck=false
  const output=h('div','output',small('试跑使用公开测试，不消耗提交次数。'))
  async function run(){
    const data=await api(path+'/runs',{source:code.value,mode:'public'})
    output.replaceChildren(table(['公开输入','期望','实际','结果'],data.results.map(x=>[
      mono(JSON.stringify(x.input)),x.expected,x.actual,badge(x.passed?'通过':'待修正',x.passed?'good':'bad')])))
  }
  function submit(){
    const source=code.value
    const key=crypto.randomUUID()
    const extra=item.parent_item_id?{parent_round_id:current?.round_id}: {}
    confirmOp('正式提交','将保存此版本并计入一次提交。还可提交 '+item.remaining_attempts+' 次。',async()=>{
      if(item.parent_item_id){
        const p=await api('v1/assignments/'+aid+'/progress')
        extra.parent_round_id=p.items.find(x=>x.item_id===item.parent_item_id).round_id
      }
      const saved=await action(path+'/submissions',{source,expected_suite_id:item.suite_id,
        expected_policy_rev:item.policy_rev,...extra},key)
      state.itemID=saved.item_id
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
  return col(head,row(list,choose),card(panelTitle(item.code+'  '+item.title,badge('还可提交 '+item.remaining_attempts+' 次','student')),
    h('div','pad col',h('b','',item.statement),small(item.input_rule),code,row(button('试跑',run),
      item.ask_enabled&&current?button('求助',ask):null,send),output)),
    card(panelTitle('我的提交'),table(['稿次','时间','测试版本','试算分','状态'],history.map(x=>[
      x.attempt_no,fmt(x.submitted_at),x.suite_id,x.provisional_score,
      badge({passed:'通过',needs_fix:'待修改',review_required:'待复核'}[x.status],x.status==='passed'?'good':'off')]))))
}
export const student=page=>page==='logs'?archive():chooseStudent()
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
    modal('应交名单 · '+a.title,table(['姓名','匿名前缀','原稿数'],rows.map(x=>[
      x.display_name+(x.enrolled?'':'（已调离）'),mono(x.review_code),badge(x.originals+' 份',x.originals?'good':'off')])),
      late.length?panelTitle('新入班学生'):null,
      ...late.map(x=>h('div','pair',x.display_name,buttonLink('补派作业',()=>confirmOp('确认补派',
        '向 '+x.display_name+' 开放 '+a.title,()=>api(path+'/supplement',{user_id:x.user_id,confirm:true}),'确认补派','primary')))))
  }
  return col(title('任教班级','名册包含未提交的成员。已交按人数统计，原稿保留每次提交。',button('布置作业',open,'primary','plus')),
    row(list),card(panelTitle('班级作业'),table(['作业','应交人数','已交人数','原稿份数','截止时间','操作'],
      items.items.map(x=>[x.title,x.expected,x.submitted,x.submissions,fmt(x.due_at),buttonLink('查看名单',()=>roster(x))]))),
    card(panelTitle('当前在读'),table(['姓名','学号','入班日期'],members.items.map(m=>[m.display_name,mono(m.account),m.started_at.slice(0,10)]))))
}
async function grading(k,list){
  const books=(await api('book/list',{})).books.filter(x=>x.class_id===k.class_id)
  const head=title('作业复核','保存草稿不会改变学生能看到的成绩，发布后学生才会收到评价。')
  if(!books.length)return col(head,row(list),card(empty('此班暂时没有可批改的提交。')))
  const chosen=books.find(b=>b.id===state.bookID)||books[0]
  const pick=select('成绩册',books.map((x,i)=>[x.id,(i+1)+' · '+x.title+' / '+x.n+' 份']),chosen.id)
  pick.onchange=()=>{state.bookID=pick.value;state.reload()}
  const b=await api('book/get',{book:chosen.id,rev:chosen.rev})
  const people=(await api('teacher/assignments/'+chosen.assignment_id+'/roster')).items
  const drafts=state.unsaved
  const tasks=Object.entries(b.students).reverse().map(([sid,code])=>{
    const student=people.find(x=>sid.startsWith(x.review_code+'-'))
    const sent=b.published[sid]
    const value=b.marks[sid]||sent
    const score=input('教师分 '+sid,value?.score??b.auto[sid].score,'number')
    score.min=0;score.max=100;score.step=0.01
    const text=h('textarea','comment')
    text.placeholder='写下具体的学习建议';text.value=value?.comment||'';text.maxLength=1200
    text.setAttribute('aria-label','评语 '+sid)
    const key=b.id+'/'+sid
    const base=JSON.stringify([value,sent])
    const local=drafts.get(key)
    if(local&&local.base===base){
      score.value=local.score
      text.value=local.comment
    }else drafts.delete(key)
    const indicator=small(drafts.has(key)?'有未保存的修改':'')
    text.oninput=score.oninput=()=>{
      drafts.set(key,{base,score:score.value,comment:text.value})
      indicator.textContent='有未保存的修改'
    }
    const save=confirm=>{
      if(!score.value||!score.validity.valid)throw new Error('请填写 0 到 100 之间的分数。')
      if(confirm&&!text.value.trim())throw new Error('发布前请填写评语。')
      const data={book:b.id,rev:b.rev,sid,score:Number(score.value),comment:text.value,confirm}
      if(confirm)confirmOp('确认发布','将向 '+(student?.display_name||sid)+' 发布 '+data.score+' 分和当前评语。',
        async()=>{await api('book/publish',data);drafts.delete(key)},'确认发布','primary')
      else return api('book/save',data).then(()=>{drafts.delete(key);toast('草稿已保存');return state.reload()})
    }
    return card(panelTitle((student?.display_name||'学生')+' · '+sid,badge('试算 '+b.auto[sid].score+' 分'),
      sent?badge('已发布 '+sent.score+' 分','good'):badge('未发布','off')),
      h('div','pad col',h('pre','code',code),grid(field('教师分',score),field('评语',text)),
      row(button('保存草稿',()=>save(false)),button('发布成绩',()=>save(true),'primary'),
        sent?button('撤回',()=>confirmOp('撤回当前版本','这份原稿的已发布结果将停止展示。草稿保留。',
          ()=>api('book/withdraw',{book:b.id,rev:b.rev,sid,confirm:true})),'outlineDanger'):null,indicator)))
  })
  async function download(){
    const data=await api('book/csv',{book:b.id,rev:b.rev})
    const u=URL.createObjectURL(new Blob(['\uFEFF',data.csv],{type:'text/csv;charset=utf-8'}))
    const link=h('a');link.href=u;link.download='EduGrade-'+b.id+'.csv';link.click()
    setTimeout(()=>URL.revokeObjectURL(u),1000)
  }
  return col(head,row(list,pick,button('导出 CSV',download)),...tasks)
}
async function queue(k,list){
  const items=await api('teacher/follow-up?class_id='+k.class_id)
  const lines=items.questions.map(x=>card(panelTitle(x.title,small(x.sid)),
    h('div','pad col',h('pre','code',x.source),h('b','',x.text),row(button('回复问题',()=>{
      const t=h('textarea');t.maxLength=500
      editor('回复学生',[field('答复',t)],()=>api('teacher/reply',{
        text:t.value,confirm:true,submission_id:x.submission_id,help_id:x.help_id}),'发送答复')
    },'primary')))))
  return col(title('学生求助','只展示本班仍待答复的问题。'),row(list),...(lines.length?lines:[card(empty('当前没有待答问题。'))]))
}
export async function teacher(page){
  const me=await api('auth/me')
  const groups=me.teaching_classes
  if(!groups.length)return card(empty('当前没有任教班级，请联系管理员分配。'))
  const k=groups.find(x=>x.class_id===state.classID)||groups[0]
  const list=select('任教班级',groups.map(x=>[x.class_id,x.label+' · '+x.term]),k.class_id)
  list.onchange=()=>{state.classID=list.value;state.bookID='';state.reload()}
  return {class:classes,ink:grading,logs:queue}[page](k,list)
}
