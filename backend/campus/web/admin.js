import {state,api,patch,h,row,col,mono,icon,nameplate,small,table,
  badge,roles,fmt,title,panelTitle,button,input,field,select,card,modal,
  editor,confirmOp,tip,grid,empty,url,fail} from './ui.js'

const roleList=Object.entries(roles)
const privileged=()=>state.me.permissions.includes('roles.manage')
const left=u=>u.profile?.enrollment_status==='transferred_out'
const roleName=r=>badge(roles[r],r)
const status=u=>left(u)?badge('已转出','off'):u.status==='disabled'?badge('已停用','bad'):badge('正常','good')
const password=()=>input('设置密码','','password','10 至 128 个字符，请勿使用真实密码')
const navBtn=(t,fn)=>button(t,fn,'text')
const stat=(n,t,i,tone)=>h('div','stat',h('i','statIcon '+tone,icon(i)),h('div','',small(t),h('strong','',n)))
function pager(data,fn,unit='条'){
  const pages=Math.max(1,Math.ceil(data.total/data.page_size))
  const back=button('',()=>fn(data.page-1),'icon','left'),next=button('',()=>fn(data.page+1),'icon','right')
  back.setAttribute('aria-label','上一页');next.setAttribute('aria-label','下一页')
  back.disabled=data.page<=1;next.disabled=data.page>=pages
  return h('div','pager',small('共 '+data.total+' '+unit),row(back,mono(data.page+' / '+pages),next))
}
function createUser(){
  const role=select('角色',roleList.filter(([k])=>k!=='admin'||privileged()))
  const name=input('姓名'),account=input('账号','','text','学生使用 5 至 32 位学号'),pwd=password()
  editor('新增用户',[field('角色',role),field('姓名',name),field('账号',account),
    field('初始密码（可稍后设置）',pwd),tip('新增后在「教学班级」中为该用户分班。没有密码的账号暂时无法登录。')],
    async()=>{await api('admin/users',{role:role.value,account:account.value.trim(),display_name:name.value,
      ...(pwd.value?{initial_password:pwd.value}:{})});state.filters={}},'创建用户')
}
function bulk(){
  const text=h('textarea','import')
  text.placeholder='0001001, 叶同学\n0001002, 林同学'
  editor('批量录入学生',[field('每行填写学号和姓名，以逗号或制表符分隔',text),
    tip('最多 100 人。请勿包含表头或密码。有重复学号时整批取消，成功后再分别设置密码。')],
    async()=>{
      const items=text.value.trim().split(/\r?\n/).filter(s=>s.trim()).map((line,i)=>{
        const fields=line.split(/[,，\t]/).map(x=>x.trim())
        if(fields.length!==2)throw new Error('第 '+(i+1)+' 行格式有误')
        return {account:fields[0],display_name:fields[1],role:'student'}
      })
      await api('admin/users/import',{items});state.filters={}
    },'确认录入')
}
function profile(u){
  const labels={department:'学院',major:'专业',grade:'年级',administrative_class:'行政班'}
  const entries=Object.entries(labels).map(([k,v])=>[k,input(v,u.profile[k])])
  editor('修改学籍资料',[...entries.map(([k,node])=>field(labels[k],node)),tip('更新行政班不会改变教学班或已有作业。')],
    ()=>patch('admin/students/'+u.user_id+'/academic-profile',
      {rev:u.rev,profile:Object.fromEntries(entries.map(([k,node])=>[k,node.value]))}))
}
function reset(u){
  const pwd=password(),again=input('确认密码','','password')
  editor((u.password_set?'重置密码':'设置密码')+' · '+u.display_name,[
    field('新密码',pwd),field('再次输入',again),tip('该用户此前的登录会话将全部结束。请单独告知本人，勿在群内共享密码。')],()=>{
    if(again.value!==pwd.value)throw new Error('两次输入的密码不一致。')
    return api('admin/users/'+u.user_id+'/reset-password',{rev:u.rev,new_password:pwd.value})
  })
}
function renumber(u){
  const no=input('新学号')
  editor('变更学号',[small(u.display_name+'  ·  原学号 '+u.account),field('新学号',no),
    tip('学生需要使用新学号重新登录，原成绩和评价保留。旧号不再分配。')],
    ()=>api('admin/students/'+u.user_id+'/renumber',{rev:u.rev,new_account:no.value.trim()}),'确认变更')
}
function lookup(u){
  const reason=select('查阅事由',[['','请选择事由'],['verified_request','已核验的本人申请'],['academic_review','教务复核']])
  editor('查阅转出档案',[nameplate(u.display_name,u.account,u.role),field('查阅事由',reason),
    tip('仅限授权人员按已核验的申请查阅。本次操作将记录在日志中。')],async()=>{
    if(!reason.value)throw new Error('请选择查阅事由。')
    const records=await api('admin/archive-lookups',{user_id:u.user_id,reason:reason.value,confirm:true})
    modal('已发布记录 · '+u.display_name,...(records.items.length?records.items.map(x=>card(
        h('div','pad',h('b','',x.class_label+' · '+x.code+' · '+x.score+' 分'),h('p','',x.comment),
          small(x.title+'  /  当前成绩  /  '+fmt(x.at))))):[empty('暂无可查阅的发布记录')]))
    return false
  },'确认查阅')
}
async function details(id){
  const path='admin/users/'+id
  const u=await api(path),rev=u.rev
  const actions=[]
  const self=id===state.me.user_id
  const base=[nameplate(u.display_name,u.account,u.role),row(roleName(u.role),status(u),small(u.password_set?'已设置密码':'待设置密码')),
    small('内部编号  '+u.user_id+' · 修订 '+u.rev)]
  if(u.profile)base.push(tip([u.profile.department,u.profile.major,u.profile.grade,u.profile.administrative_class].filter(Boolean).join(' · ')||'暂未填写院系与行政班'))
  if(left(u)){
    if(state.me.permissions.includes('archive.read'))actions.push(button('查阅历史档案',()=>lookup(u),'primary','logs'))
  }else if(!self&&(u.role!=='admin'||privileged())){
    actions.push(button('修改姓名',()=>{
      const n=input('显示名称',u.display_name)
      editor('修改姓名',[field('显示名称',n)],()=>patch(path,{rev,display_name:n.value}))
    }),button(u.password_set?'重置密码':'设置密码',()=>reset(u),'','key'))
    if(u.role==='student'){
      actions.push(button('学籍资料',()=>profile(u)),button('变更学号',()=>renumber(u)))
      if(state.me.permissions.includes('students.transfer_out')){
        actions.push(button('转出本校',()=>{
          const confirm=input('核对学号','','text','输入当前学号确认')
          editor('确认转出本校',[tip('即将结束 '+u.display_name+' 的全部在读关系并关闭所有登录会话。历史记录保留。此版本不提供恢复操作。'),field('再次填写学号 '+u.account,confirm)],()=>{
            if(confirm.value!==u.account)throw new Error('学号与当前学生不匹配。')
            return api('admin/students/'+id+'/transfer-out',{rev,reason:'school_transfer',confirm:true})
          },'确认转出','danger')
        },'outlineDanger'))
      }
    }else if(privileged()){
      const target=u.role==='teacher'?'admin':'teacher'
      actions.push(button('变更角色',()=>confirmOp('变更为'+roles[target],u.display_name+' 将需要重新登录。角色变更前请先结束任课关系。',()=>patch(path+'/role',{rev,role:target}),'确认变更')))
    }
    const disable=u.status==='active'
    actions.push(button(disable?'停用账号':'重新启用',()=>confirmOp(disable?'停用账号':'重新启用',u.display_name+
       (disable?' 将退出所有会话。原班级关系和历史记录仍保留。':' 可重新登录原账号。'),
       ()=>patch(path+'/status',{rev,status:disable?'disabled':'active'}),'确认',disable?'danger':'primary'),disable?'outlineDanger':''))
  }else base.push(small(self?'当前登录账号。请通过左侧入口修改自己的密码。':'此账号由主管维护。'))
  modal('用户详情',...base,h('div','buttonGrid',...actions))
}
async function users(){
  const f=state.filters
  const [data,groups,...counts]=await Promise.all([api(url('admin/users',{...f,page_size:10})),
    api('admin/classes'),...['student','teacher','admin'].map(role=>api('admin/users?role='+role+'&page_size=1')),
    api('admin/users?status=disabled&page_size=1')])
  const q=input('搜索用户',f.q||'','search','搜索姓名、学号、工号或专业')
  const role=select('角色筛选',[['','全部角色'],...roleList],f.role)
  const group=select('教学班筛选',[['','全部教学班'],...groups.items.map(k=>[k.class_id,k.label])],f.class_id)
  const enabled=select('状态筛选',[['','全部状态'],['active','正常'],['disabled','已停用']],f.status)
  const apply=(page=1)=>{
    state.filters={q:q.value.trim(),role:role.value,status:enabled.value,class_id:group.value,page}
    return state.reload()
  }
  for(const s of [role,group,enabled])s.onchange=()=>apply()
  q.onkeydown=e=>{if(e.key==='Enter')apply()}
  q.onsearch=()=>{if(!q.value)apply()}
  return col(title('用户管理','维护登录账号、角色和学籍资料。',row(button('批量录入',bulk,'','upload'),button('新增用户',createUser,'primary','plus'))),
    h('div','stats',stat(counts[0].total,'学生账号','users','student'),stat(counts[1].total,'教师账号','class','teacher'),
      stat(counts[2].total,'管理员','roles','admin'),stat(counts[3].total,'已停用','lock','off')),
    card(h('div','filterBar',h('div','search',icon('search'),q),role,group,enabled,button('查询',()=>apply(),'subtle')),
      table(['用户','登录账号','角色','专业 / 行政班','账号状态','登录准备','操作'],data.items.map(u=>[
        nameplate(u.display_name,'',u.role),mono(u.account),roleName(u.role),
        small(u.profile?[u.profile.major,u.profile.administrative_class].filter(Boolean).join(' · ')||'—':'—'),status(u),
        u.status==='disabled'?small('—'):u.password_set?small('已设密码'):u.role==='admin'&&!privileged()?small('待主管设置'):navBtn('设置密码',()=>reset(u)),
        navBtn('详情',()=>details(u.user_id))]),'没有符合筛选条件的用户'),
      pager(data,apply,'人')),
    small('学号为学生登录账号。切换教学班请进入「教学班级」，仅修改行政班不会改变作业归属。'))
}
function newGroup(courses){
  const course=select('课程',courses.items.map(c=>[c.course_id,c.title])),term=input('学期','2026 秋季'),
    code=input('班号','','text','例：03'),label=input('班级名称','','text','例：Python 三班')
  editor('新建教学班',[field('课程',course),field('学期',term),field('班号',code),field('班级名称',label)],
    async()=>{const k=await api('admin/classes',{course_id:course.value,term:term.value,class_code:code.value,label:label.value})
      state.classID=k.class_id},'创建教学班')
}
function addMember(k,items){
  const q=input('筛选账号','','search','输入姓名或完整账号')
  const kind=select('成员类型',[['student','在读学生'],['teacher','任课教师']])
  const choice=select('选择用户',[])
  let turn=0
  async function search(){
    const id=++turn
    choice.replaceChildren()
    const result=await api(url('admin/users',{role:kind.value,q:q.value.trim(),available_for:k.class_id,page_size:100}))
    if(id!==turn)return
    for(const u of result.items){
      if(items.some(m=>m.user_id===u.user_id))continue
      const el=h('option','',u.display_name+' · '+u.account);el.value=u.user_id;choice.append(el)
    }
    if(!choice.options.length)choice.append(new Option('无可添加人员',''))
  }
  kind.onchange=()=>search().catch(fail)
  q.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();search().catch(fail)}}
  editor('添加成员 · '+k.label,[field('成员类型',kind),row(q,button('查找',search,'','search')),field('选择用户',choice),
    tip('学生同一学期同一课程只能在一个教学班。已在其他班的学生请从原班调班，旧作业由新班教师补派。教师可任教多个班。一次显示前 100 个可添加账号。')],()=>{
    if(!choice.value)throw new Error('请选择一位未加入此班的用户。')
    return api('admin/classes/'+k.class_id+'/members',{user_id:choice.value,kind:kind.value})
  },'添加成员')
  search().catch(fail)
}
function moveMember(m,k,groups){
  const term=v=>v.normalize('NFKC').replace(/\s/g,'').toLowerCase()
  const dest=select('目标班级',groups.filter(x=>x.class_id!==k.class_id&&term(x.term)===term(k.term)&&x.course_id===k.course_id&&x.status==='active').map(x=>[x.class_id,x.label]))
  editor('调换教学班',[nameplate(m.display_name,m.account,m.kind),small('原班级 · '+k.label),
    field('目标班级',dest),tip('原班任课教师仍可批改已交作业、回复原有求助。学生仍可查看原班已发布的成绩和评价。新班作业由新教师另行派发。')],()=>{
    if(!dest.value)throw new Error('暂无同学期可选教学班，请先新建。')
    return api('admin/class-transfers',{membership_id:m.membership_id,to_class_id:dest.value,confirm:true})
  },'确认调班')
}
async function classes(){
  const [groups,courses]=await Promise.all([api('admin/classes'),api('admin/courses')])
  const k=groups.items.find(x=>x.class_id===state.classID)||groups.items[0]
  const head=title('教学班级','按实际选课和任课关系分配教学权限。',button('新建教学班',()=>newGroup(courses),'primary','plus'))
  if(!k)return col(head,empty('先建一个教学班。'))
  const path='admin/classes/'+k.class_id
  const {items:members,conflicting_student_ids:conflicts}=await api(path+'/members')
  const buttons=groups.items.map(x=>{
    const node=button('',()=>{state.classID=x.class_id;return state.reload()},'classPick '+(k.class_id===x.class_id?'chosen':''))
    node.append(h('b','',x.label),small(x.term+' · '+x.class_code+' 班'),row(small(x.teachers+' 位教师 / '+x.students+' 名学生'),
      x.status==='active'?null:badge('已归档','off')))
    return node
  })
  const archived=k.status==='archived'
  const rename=button('更名',()=>{
    const n=input('班级名称',k.label)
    editor('修改班名',[field('班级名称',n)],()=>patch(path,{rev:k.rev,label:n.value}))
  })
  const archive=button(archived?'恢复教学班':'归档',()=>confirmOp(archived?'恢复教学班':'归档教学班',
    archived?'恢复原有成员的教学访问权限。':'归档后暂停教学访问，保留成员关系和已发布评价。如需换班，请使用调班。',
    ()=>patch(path,{rev:k.rev,status:archived?'active':'archived'})))
  return col(head,h('div','split',h('div','classList',buttons),card(
    panelTitle(k.label,rename,archive,!archived?button('添加成员',()=>addMember(k,members),'primary','plus'):null),
    h('div','inset',small(k.title+'  /  '+k.term+'  /  '+k.class_code+' 班')),
    conflicts.length?tip('发现同课同期重复在读记录。请核对标注的学生，再结束多余的班级关系。'):null,
    table(['成员','账号','关系','加入日期','操作'],members.map(m=>[nameplate(m.display_name,'',m.kind),mono(m.account),
      conflicts.includes(m.user_id)?badge('重复在读','bad'):badge(m.kind==='teacher'?'任教':'在读',m.kind),small(m.started_at.slice(0,10)),row(
        m.kind==='student'?navBtn('调班',()=>moveMember(m,k,groups.items)):null,
        navBtn(m.kind==='teacher'?'解除任课':'退班',()=>confirmOp('结束班级关系',
          '确认将 '+m.display_name+' 移出 '+k.label+'？原记录保留，下一次请求即失去该班权限。',
          ()=>patch('admin/memberships/'+m.membership_id,{confirm:true}))))]),'暂无成员，点击右上角添加。'))))
}

function permissions(){
  const rows=[
    ['查看课程和作业','本人已获派','任教班级','仅班级资料'],
    ['查看代码和成绩','本人代码、当前成绩','任教班级，含稿次','仅主管按事由查转出成绩'],
    ['批改、发布和撤回','无权','任教班级','无权'],
    ['维护账号及教学班','无权','无权','允许'],
    ['模型状态与管理日志','无权','无权','只读'],
    ['变更教职工角色','无权','无权','仅主管'],
    ['转出本校及受理查档','无权','无权','仅主管，查档留痕']
  ]
  return col(title('角色权限','每个账号使用一个角色，操作时还会核对当前班级关系。'),
    card(panelTitle('操作范围',badge(privileged()?'当前为主管账号':'当前为普通管理员','admin')),
      table(['操作','学生','教师','管理员'],rows.map(([op,...values])=>[op,...values.map(x=>x==='无权'?small('—'):x)]))),
    tip('前往「用户管理 → 详情」变更教职工角色。请先解除原任课关系。涉学籍变动通过学生资料、调班或转出办理。'))
}
async function model(){
  const [s,m]=await Promise.all([api('admin/model/status'),api('admin/model/metrics')])
  const names={not_configured:'未启用模型',unverified:'尚未验证',available:'最近一次可用',degraded:'最近一次异常'}
  return col(title('模型服务','仅展示本次启动的运行状态。刷新页面不会触发模型调用。'),
    card(panelTitle('推理服务',badge(names[s.state],s.state==='available'?'good':'off')),
      h('div','inset',h('h2','',s.mode==='rules'?'本机规则模式':'本地模型'),h('p','',
        s.configured?'按实际返回情况判断服务状态。':'当前联调不连接外部模型。学生可继续试跑和提交，教师可人工复核与发布。'))),
    h('div','stats',stat(m.attempts,'推理请求','model','admin'),stat(m.valid_responses,'格式有效','check','student')),
    small('格式有效次数仅表示模型返回符合约定结构，教师采纳情况需单独统计。'))
}
const labels={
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
async function logs(){
  const f=state.audit||{}
  const data=await api(url('admin/audit-logs',{...f,page_size:12}))
  const actionType=select('操作类型',[['','全部操作'],...Object.entries(labels)],f.action)
  const outcome=select('操作结果',[['','全部结果'],['ok','成功'],['denied','拒绝']],f.outcome)
  const target=input('对象编号',f.target_id||'','search','对象编号')
  const ids=[...new Set(data.items.map(e=>e.actor_id).filter(Boolean))]
  const actors=new Map(await Promise.all(ids.map(async id=>[id,(await api('admin/users/'+id)).display_name])))
  function apply(page=1){
    state.audit={action:actionType.value,outcome:outcome.value,target_id:target.value.trim(),page}
    return state.reload()
  }
  async function inspect(id){
    const e=await api('admin/audit-logs/'+id)
    const info=[['发生时间',fmt(e.occurred_at)],['操作人',actors.get(e.actor_id)||'系统'],['人员编号',e.actor_id||'—'],
      ['操作类型',labels[e.action]||e.action],['记录编号',e.event_id],['操作对象',e.target_id],
      ['执行结果',e.outcome==='ok'?'成功':'拒绝'],['原因标识',e.reason_code||'—']]
    modal('操作详情',...info.map(([k,v])=>h('div','pair',small(k),mono(v))))
  }
  return col(title('操作日志','记录关键操作，不存放密码、成绩和评语正文。'),
    card(h('div','filterBar',actionType,outcome,target,button('筛选',()=>apply(),'subtle','search')),
      table(['操作日期','操作人','事件','对象编号','结果',''],data.items.map(e=>[
        mono(fmt(e.occurred_at)),actors.get(e.actor_id)||'系统',labels[e.action]||e.action,
        mono(e.target_id.length>14?e.target_id.slice(0,10)+'…':e.target_id),
        e.outcome==='ok'?badge('成功','good'):badge('拒绝','bad'),navBtn('详情',()=>inspect(e.event_id))])),
      pager(data,apply)))
}
export function admin(page){return {users,class:classes,roles:permissions,model,logs}[page]()}
