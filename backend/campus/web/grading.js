// 只接受任教班服务返回的书册和原稿。评语、试改、草稿、发布是四个独立动作。
import {api,state,h,button,card,row,col,title,small,badge,panelTitle,modal,editor,
  confirmOp,input,field,select,fmt,empty,tip,toast,close} from './ui.js'

const identity=b=>({book:b.id,rev:b.rev})
const keyOf=(b,sid)=>b.id+'/'+sid
const short=id=>id.slice(-6).toUpperCase()
const reference=x=>x.assignment_title+' · '+x.title+' · #'+short(x.assignment_id)
const kind={passed:['通过','good'],needs_fix:['待修改','off'],review_required:['待复核','pending']}
const scanState={old:'公开样例有差异',flag:'发现新增差异',clear:'本轮未见差异',skip:'未完成检查'}
const label=(person,r)=>person.display_name+' · 第 '+r.attempt_no+' 稿'+(person.enrolled?'':' · 已调离')
const codeLine=(text,i)=>h('div','sourceLine',h('span','lineNo',String(i+1).padStart(2,'0')),text)
const sourceFrame=(name,code)=>h('div','sourceFrame',h('div','filebar',name),
  h('pre','code',code.split(/\r?\n/).map(codeLine)))
const visibleHit=x=>h('p','trace',x.source+'  '+JSON.stringify(x.args[0]??x.args)+'  ·  预期 '+x.want+'  ·  实际 '+x.got)
function warning(r,scan){
  if(r.status==='review_required')return '满分补测发现差异，保留原试算分，请人工复核。'
  if(scan?.status==='flag')return '教师质检发现新增差异，请人工复核。'
  if(scan?.status==='skip')return '质检未完成，请人工核对。'
  return ''
}
function evidence(b,sid,scan){
  const a=b.auto[sid],r=b.reviews[sid],p=r.probe
  const summary=a.passed===a.total?'原测全部通过':'原测未全部通过'
  const note=warning(r,scan)||a.note
  const hits=a.hits.length?a.hits.map(visibleHit):null
  const result=h('div','evidence',row(h('b','','原测 '+a.passed+' / '+a.total),small(summary)),
    note?h('div','examNotice',h('b','',note),p?h('p','trace','教师可见  '+JSON.stringify(p.input)+
      '  ·  预期 '+p.expected+'  ·  实际 '+p.actual):null):null,
    hits||small(r.probe_status==='clear'?'公开样例通过，额外补测未发现差异。':'公开样例未命中差异。'))
  if(scan)result.append(h('div','evidence extra',row(h('b','','教师质检'),small(scanState[scan.status])),
    scan.hits.filter(x=>x.source!=='原测').slice(0,3).map(visibleHit),
    small('仅针对本组公开样例和补充检查，试算分保持不变。')))
  return result
}
function verify(b,context){
  confirmOp('复验原测',context+'。仅在隔离练习环境中核对本组受限模板和提交时的测试版本。不会改分。',
    async()=>{await api('book/grade',{...identity(b),trusted:true});close();toast('原测结果与保存记录一致');return false},
    '确认复验','primary')
}
async function inspect(b,context,local){
  const view=state.view
  const plan=await api('book/plan',{...identity(b),mode:local?'model':'cpu'})
  if(view!==state.view)return
  const lines=h('textarea','probes')
  lines.setAttribute('aria-label','补充输入')
  lines.placeholder='每行一个整数列表，最多 8 行，可留空'
  lines.value=plan.probes.map(p=>JSON.stringify(p[0])).join('\n')
  const checked=input('确认本组原稿和检查范围','','checkbox')
  const spec=plan.domain[0]
  const help=spec?'每项 '+spec.min+' 至 '+spec.max+'，长度 '+spec.minLen+' 至 '+spec.maxLen+'。':'按题目限制填写。'
  const feedback=small('')
  editor('本组质检',[h('b','',context),small(b.task.prompt),plan.summary?tip(plan.summary):null,
    field('补充输入 · '+help,lines),
    tip('对照参考输出，检查本组 '+Object.keys(b.students).length+' 份原稿。确认后保存本轮报告并固定本组，后续提交另开一组。试算分与已发成绩不变。'),
    h('label','checkRow',checked,'我已核对本组原稿、输入范围和隔离练习环境。'),feedback],async()=>{
    if(!checked.checked)throw new Error('请先确认原稿和检查范围。')
    const values=lines.value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean)
    if(values.length>8)throw new Error('最多补充 8 组输入。')
    const probes=values.map((line,i)=>{
      let a
      try{a=JSON.parse(line)}catch{}
      if(!Array.isArray(a)||!a.every(Number.isSafeInteger))throw new Error('第 '+(i+1)+' 行需要填写整数列表。')
      return [a]
    })
    feedback.textContent='正在检查本组原稿…'
    try{
      const out=await api('book/scan',{...identity(b),tools:['output'],probes,exclude:[],confirmed:true})
      if(view===state.view)state.reportSession={...identity(out.book),token:out.report.token}
    }finally{feedback.textContent=''}
  },'确认质检')
}
function repair(b,sid,who,model){
  const report=state.reportSession
  if(!report||!b.report||report.book!==b.id||report.rev!==b.rev){
    modal('试改前先质检',tip('请先在本页完成一次本组质检。保存、发布、更换名单或刷新浏览器后，试改前需重新质检。'))
    return
  }
  const finding=b.report.rows.find(x=>x.id===sid)
  if(!['old','flag'].includes(finding?.status)){
    modal('暂无可试改的差异',tip('本次质检还没有可复验的差异。可以核对原稿，或在本组质检中补充能体现问题的输入。'))
    return
  }
  const edit=h('textarea','code')
  edit.value=b.students[sid];edit.spellcheck=false
  edit.setAttribute('aria-label','试改代码')
  const output=h('div','evidence')
  const run=async mode=>{
    output.replaceChildren(small('正在复验候选…'))
    edit.readOnly=true
    controls.inert=true
    try{
      const out=await api('book/repair',{...identity(b),sid,token:report.token,mode,
        ...(mode==='manual'?{code:edit.value}:{})})
      const stages=out.trace.map(x=>'第 '+x.turn+' 轮 · '+x.valid+' / '+x.n+' 个有效候选').join('，')
      output.replaceChildren(badge(out.ok?'有限复验通过':'未通过复验',out.ok?'good':'pending'),h('p','',out.message),small(stages))
      if(out.ok)output.append(sourceFrame('候选改动',out.diff||out.code),small(out.reason))
    }catch(err){output.replaceChildren();throw err}
    finally{edit.readOnly=false;controls.inert=false}
  }
  edit.oninput=()=>output.replaceChildren()
  const controls=row(button('复验试改',()=>run('manual'),'primary'),
    model?button('模型试改',()=>run('model')):null)
  modal('试改 · '+who,tip('候选留在本窗口。复验不会覆盖学生原稿，也不会改动成绩。'),edit,controls,output)
}
function suggest(b,sid,text,model){
  const proposal=h('div','evidence')
  const group=row(button('起草评语',()=>run('rule'),'','ink'),
    model?button('模型起草',()=>run('model')):null)
  async function run(mode){
    group.inert=true
    proposal.replaceChildren(small('正在起草…'))
    try{
      const out=await api('book/suggest',{...identity(b),sid,mode})
      if(!text.isConnected)return
      proposal.replaceChildren(small(mode==='rule'?'规则建议 · 待教师核对':'本机模型建议 · 待教师核对'),
        h('p','wrap',out.text),row(button(text.value.trim()?'替换当前评语':'采用建议',()=>{
          text.value=out.text;text.oninput();text.focus();proposal.replaceChildren()
        },'text'),button('放弃',()=>proposal.replaceChildren(),'text')))
    }catch(err){proposal.replaceChildren();throw err}
    finally{group.inert=false}
  }
  return h('div','suggest',group,proposal)
}
function assessment(b,sid,context,who,scan,model,onDirty){
  const a=b.auto[sid],r=b.reviews[sid],sent=b.published[sid],value=b.marks[sid]||sent
  const current=r.current_grade
  const effective=current?.attempt_no===r.attempt_no
  const withdrawn=!sent&&b.versions[sid]>0
  const stateText=current?'当前成绩 · 第 '+current.attempt_no+' 稿 · '+current.score+' 分':'当前没有已发布的成绩'
  const key=keyOf(b,sid),drafts=state.unsaved,base=JSON.stringify([value,sent])
  const score=input('教师分 '+sid,value?.score??a.score,'number')
  score.min=0;score.max=100;score.step=0.01
  const text=h('textarea','comment')
  text.placeholder='写下具体的学习建议';text.value=value?.comment||'';text.maxLength=1200
  text.setAttribute('aria-label','评语 '+sid)
  const indicator=small('')
  const local=drafts.get(key)
  if(local&&local.base===base){
    score.value=local.score;text.value=local.comment
    indicator.textContent='有未保存的修改'
  }else if(local){
    indicator.textContent='其他人已更新，当前显示服务器版本。'
    indicator.append(button('查看本地旧稿',()=>modal('未保存的旧稿',h('b','','教师分 '+local.score),
      h('p','wrap',local.comment),small('请自行对照服务器版本，重新填写后再保存。')),'text'))
  }
  text.oninput=score.oninput=()=>{
    drafts.set(key,{base,score:score.value,comment:text.value})
    indicator.textContent='有未保存的修改';onDirty()
  }
  const save=confirm=>{
    if(!score.value||!score.validity.valid)throw new Error('请填写 0 到 100 之间的分数，最多两位小数。')
    if(confirm&&!text.value.trim())throw new Error('发布前请填写评语。')
    const data={...identity(b),sid,score:Number(score.value),comment:text.value,confirm}
    const local=drafts.get(key)
    async function write(){
      await api(confirm?'book/publish':'book/save',data)
      if(drafts.get(key)===local)drafts.delete(key)
    }
    if(confirm){
      const reason=warning(r,scan)
      editor('确认发布',[h('b','',context),row(who,small(r.review_code)),
        reason?h('p','examNotice',reason):null,h('b','score','教师分 '+data.score+' 分'),h('p','wrap',data.comment),
        small(current&&current.attempt_no>r.attempt_no?'已有更高稿次的成绩生效。本次发布只保留为历史记录。':'学生可查看本题的当前成绩与评语，看不到稿次。')],write,'确认发布')
    }else return write().then(()=>{toast('草稿已保存');return state.reload()})
  }
  const back=()=>confirmOp('撤回当前版本',context+'。'+who+'。'+(effective?'撤回后恢复仍在发布的上一稿成绩与评语。没有其他已发布成绩时，本题不再显示正式成绩。':'这条记录并非当前成绩，撤回后学生看到的成绩不变。'),
    ()=>api('book/withdraw',{...identity(b),sid,confirm:true}),'确认撤回')
  return card(panelTitle('教师批改',sent?badge((effective?'已发布 ':'历史发布 ')+sent.score+' 分',effective?'good':'off'):badge(withdrawn?'本稿已撤回':'本稿未发布','off')),
    h('div','paper',h('b','',stateText),h('div','twoCols',
      h('div','scoreField',small('试算分'),h('strong','',a.score)),
      h('label','scoreField',small('本稿草稿分'),score)),
    field('给学生的评语',text),suggest(b,sid,text,model),
    row(button('保存草稿',()=>save(false)),button('发布成绩',()=>save(true),'primary'),sent?button('撤回',back,'text'):null),
    indicator,small(withdrawn?'撤回后保留此处草稿。重新发布前，学生看不到这份草稿。':'学生只看当前成绩和评语。稿次仅供教师复核。')))
}
function batch(b,context,rows){
  const saved=rows.filter(x=>b.marks[x.sid]?.comment?.trim()&&!state.unsaved.has(keyOf(b,x.sid)))
  if(!saved.length)return modal('批量发布',tip('请先保存有评语的教师草稿。存在未保存改动的稿件会自动排除。'))
  const picks=saved.map(({sid,who,scan})=>{
    const r=b.reviews[sid],mark=b.marks[sid],check=input('选择 '+sid,'','checkbox'),reason=warning(r,scan)
    return {sid,check,node:h('label','checkRow release',check,
      h('div','evidence',h('b','',who+' · '+mark.score+' 分'),small(r.review_code+(b.published[sid]?' · 将更新已发布成绩':'')),
        reason?h('p','examNotice',reason):null,h('p','wrap',mark.comment)))}
  })
  editor('批量发布',[h('b','',context),tip('只发布勾选的已保存草稿。同一学生同一题，仍在发布的最高稿次生效。请核对稿次、分数和评语。'),
    ...picks.map(x=>x.node)],async()=>{
    const ids=picks.filter(x=>x.check.checked).map(x=>x.sid)
    if(!ids.length)throw new Error('至少勾选一份草稿。')
    await api('book/release',{...identity(b),ids,confirm:true})
  },'确认发布所选')
}
async function download(b){
  const data=await api('book/csv',identity(b))
  const u=URL.createObjectURL(new Blob(['\uFEFF',data.csv],{type:'text/csv;charset=utf-8'}))
  const link=h('a');link.href=u;link.download='EduGrade-'+b.id+'.csv';link.click()
  setTimeout(()=>URL.revokeObjectURL(u),1000)
}
export async function grading(k,list){
  const turn=state.view
  const books=(await api('book/list',{})).books.filter(x=>x.class_id===k.class_id)
  if(!books.length)return col(title('作业复核','学生正式提交后，可在这里查看原稿。'),row(list),card(empty('本班暂无可批改的提交。')))
  const chosen=books.find(b=>b.id===state.bookID)||books[0]
  const pick=select('成绩册',books.map(x=>[x.id,'#'+short(x.assignment_id)+' · '+x.assignment_title+' · '+x.title+' · '+x.n+' 份'+
    (x.review_required_count?' · '+x.review_required_count+' 份待复核':'')]),chosen.id)
  pick.onchange=()=>{state.bookID=pick.value;state.selection='';state.reportSession=null;state.reload()}
  const [b,people,status]=await Promise.all([api('book/get',identity(chosen)),
    api('teacher/assignments/'+chosen.assignment_id+'/roster'),api('teacher/status')])
  if(turn!==state.view)return
  // 刷新时即使新开了同题的另一组，也留在教师刚才选中的组。
  state.bookID=b.id
  const model=status.model.configured
  const context=k.label+' · '+reference(chosen)
  const peopleMap=new Map(people.items.map(x=>[x.review_code,x]))
  const scans=new Map((b.report?.rows||[]).map(x=>[x.id,x]))
  const rows=Object.entries(b.reviews).reverse().map(([sid,r])=>{
    const person=peopleMap.get(r.review_code)
    if(!person)throw new Error('名册已变化，请重新加载后复核。')
    return {sid,r,who:label(person,r),person,scan:scans.get(sid)}
  })
  const head=title('作业复核',context,row(list,pick))
  const actions=row(button('复验原测',()=>verify(b,context)),button('本组质检',()=>inspect(b,context,false),'primary','check'),
    model?button('模型分析题目',()=>inspect(b,context,true)):null,button('批量发布',()=>batch(b,context,rows)),
    button('导出 CSV',()=>download(b)))
  const counts=b.report?.counts
  const bar=h('div','pair toolbar',row(badge(model?'本机模型已配置':'规则模式','sky'),
    chosen.review_required_count?badge('满分待复核 '+chosen.review_required_count+' 份','pending'):null,
    small(counts?'第 '+b.run+' 次质检 · 新增差异 '+counts.flag+' 份 · 未完成 '+counts.skip+' 份':
      '开放于 '+fmt(chosen.opens_at)+' · 此组尚未质检')),actions)
  const group=h('div','studentList'),main=h('div','mainGrid')
  const search=input('查找原稿','','search','姓名或匿名编号')
  const filter=select('筛选原稿',[['all','全部原稿'],['alert','待人工复核'],['open','未发布']])
  const count=small(rows.length+' 份')
  const panel=card(panelTitle('提交名单',count),h('div','finder',search,filter),group)
  main.append(panel)
  let selected=rows.find(x=>keyOf(b,x.sid)===state.selection)||rows.find(x=>x.r.status==='review_required')||rows[0]
  function choose(x,remember=true){
    if(remember)state.selection=keyOf(b,x.sid)
    selected=x
    for(const el of group.children){
      const on=el.dataset.sid===x?.sid
      el.classList.toggle('selected',on);el.setAttribute('aria-pressed',String(on))
    }
    while(main.children.length>1)main.lastChild.remove()
    if(!x){main.append(card(empty('没有符合筛选条件的原稿。')));return}
    const {r,sid,who,scan}=x
    const dirty=()=>{const tag=group.querySelector('.selected .draftFlag');if(tag)tag.textContent=' · 未保存'}
    main.append(card(panelTitle(who,badge(...kind[r.status])),
      h('div','paper',small(fmt(r.submitted_at)+' · '+r.suite_id+' · '+r.review_code),
        sourceFrame(b.task.function+'.py',b.students[sid]),evidence(b,sid,scan),
        row(button('试改',()=>repair(b,sid,who,model),'','ink'),small('试改不会修改原稿')))),
      assessment(b,sid,context,who,scan,model,dirty))
  }
  function render(){
    const term=search.value.trim().toLowerCase()
    const visible=rows.filter(x=>(x.person.display_name+' '+x.r.review_code).toLowerCase().includes(term)&&
      (filter.value==='all'||(filter.value==='open'?!b.published[x.sid]:!!warning(x.r,x.scan))))
    count.textContent=visible.length+' 份'
    group.replaceChildren(...visible.map(x=>{
      const {sid,r,person,scan}=x
      const mark=warning(r,scan)?['待复核','pending']:kind[r.status]
      const sub='第 '+r.attempt_no+' 稿 · 试算 '+b.auto[sid].score+' 分'+(person.enrolled?'':' · 已调离')
      const name=h('span','studentName',person.display_name,
        h('span','muted',sub,h('span','draftFlag',state.unsaved.has(keyOf(b,sid))?' · 未保存':'')),
        small(r.review_code+' · '+(r.current_grade?.attempt_no===r.attempt_no?'当前生效':b.published[sid]?'历史发布':b.marks[sid]?'已存稿':'未发布')))
      const el=button([name,badge(...mark)],()=>choose(x),'studentPick')
      el.dataset.sid=sid
      return el
    }))
    const current=visible.includes(selected)?selected:visible[0]
    choose(current,!!current)
    const active=group.querySelector('.selected')
    if(active){
      group.scrollTop=Math.max(0,active.offsetTop-group.clientHeight/2)
      group.scrollLeft=Math.max(0,active.offsetLeft-group.clientWidth/2)
    }
  }
  search.oninput=filter.onchange=render;render()
  return col(head,bar,main)
}
