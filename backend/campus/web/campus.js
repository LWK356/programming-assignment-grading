import {root,h,state,api,small,icon,button,close,field,input,editor,roles,nameplate,checks} from './ui.js'
import {admin} from './admin.js'
import {student,teacher} from './classroom.js'

const brand=()=>h('div','brand',h('i','brandIcon',icon('book')),'EduGrade')
const menus={
  admin:[['users','用户管理'],['class','教学班级'],['roles','角色权限'],['model','模型服务'],['logs','操作日志']],
  student:[['book','我的作业'],['logs','成绩与反馈']],
  teacher:[['class','任教班级'],['ink','作业复核'],['logs','学生求助']]
}
let viewBox
const channel=typeof BroadcastChannel!=='undefined'?new BroadcastChannel('edu-campus-identity'):null
if(channel)channel.onmessage=()=>{
  if(state.me)state.exit('其他标签页更换了登录身份，请重新进入。')
}
function resetPage(){
  state.filters={};state.audit={};state.classID='';state.bookID='';state.studentTask='';state.itemID=''
  state.unsaved=new Map();state.selection='';state.reportSession=null;state.sources=new Map()
  document.getElementById('toast').hidden=true
}
function login(message=''){
  close()
  state.me=null;state.epoch++;state.view++;state.page='';state.reload=null
  viewBox=null
  resetPage()
  document.title='登录 · EduGrade'
  const acct=input('登录账号','','text','学号、工号或管理员账号')
  const pass=input('登录密码','','password','请输入密码')
  acct.autocomplete='username';pass.autocomplete='current-password'
  acct.required=pass.required=true;acct.maxLength=32;pass.maxLength=128
  const error=h('p','errorText',message)
  error.setAttribute('role','alert')
  const submit=h('button','primary large','登录工作台',icon('arrow'))
  const form=h('form','loginForm',h('span','eyebrow','EDUGRADE  /  CAMPUS'),h('h2','','账号登录'),
    small('登录后将根据你的身份进入对应工作台。'),
    field('登录账号',acct),field('登录密码',pass),submit,error,
    h('div','footnote',icon('lock'),'学生使用学号，教师使用工号。忘记密码请联系管理员。'))
  const art=h('div','illustration',...Array.from({length:7},(_,i)=>h('i','pageShape p'+i)),
    h('b','mark',icon('check')))
  root.replaceChildren(h('main','loginWrap',h('section','cover',brand(),
    h('div','intro',h('h1','','每一次练习，',h('br'),'都有迹可循。'),
    h('p','','从代码提交、教师复核到学习反馈，',h('br'),'让每一份作业都有清楚的记录。')),art,
    h('div','coverFoot',checks('本机联调'),h('span','','校园版  /  0.5'))),h('div','loginRight',form)))
  form.addEventListener('submit',async e=>{
    e.preventDefault()
    if(submit.disabled)return
    error.textContent='';submit.disabled=true
    try{
      const me=await api('auth/login',{account:acct.value.trim(),password:pass.value})
      pass.value=''
      channel?.postMessage('changed')
      home(me)
    }catch(ex){error.textContent=ex.message;pass.value='';pass.focus()}
    finally{submit.disabled=false}
  })
}
state.exit=login
function changePassword(){
  const old=input('原密码','','password'),next=input('新密码','','password','10 至 128 个字符')
  const again=input('确认新密码','','password')
  editor('修改密码',[field('原密码',old),field('新密码',next),field('确认新密码',again),
    small('修改后，此账号的所有设备都需要重新登录。')],async()=>{
      if(next.value!==again.value)throw new Error('两次输入的新密码不相同。')
      await api('auth/change-password',{old_password:old.value,new_password:next.value})
      channel?.postMessage('changed')
      login('密码已更新，请重新登录。')
      return false
    })
}
async function logout(){
  await api('auth/logout',{})
  channel?.postMessage('changed')
  login('已安全退出。')
}
function home(me){
  close()
  state.epoch++;state.me=me
  resetPage()
  const nav=h('nav','')
  const items=menus[me.role]
  viewBox=h('main','work')
  const switchTo=id=>{
    state.page=id
    document.title=items.find(m=>m[0]===id)[1]+' · EduGrade'
    for(const b of nav.children){
      b.classList.toggle('active',b.dataset.page===id)
      if(b.dataset.page===id)b.setAttribute('aria-current','page')
      else b.removeAttribute('aria-current')
    }
    reload()
  }
  for(const [id,label] of items){
    const b=button(label,()=>switchTo(id),'navBtn',id)
    b.dataset.page=id;nav.append(b)
  }
  const desk={admin:'教务管理',teacher:'教师工作台',student:'学生工作台'}[me.role]
  const avatar=nameplate(me.display_name,roles[me.role]+' · '+me.account,me.role)
  nav.setAttribute('aria-label',desk)
  const refresh=button('',()=>reload(),'icon','refresh')
  refresh.setAttribute('aria-label','刷新当前页')
  refresh.title='刷新当前页'
  const rail=h('header','rail',brand(),nav,
    h('div','railBottom',avatar,refresh,button('修改密码',changePassword,'navBtn','key'),button('退出登录',logout,'navBtn','exit')))
  root.replaceChildren(h('div','layout',rail,viewBox))
  state.reload=reload
  switchTo(items[0][0])
}
async function reload(){
  const turn=++state.view
  const before=viewBox
  if(!state.me)return
  before.setAttribute('aria-busy','true')
  before.inert=true
  if(!before.children.length)before.append(h('div','boot','正在读取…'))
  try{
    const node=await ({admin,teacher,student}[state.me.role])(state.page)
    if(turn!==state.view)return
    before.replaceChildren(node)
  }catch(err){
    if(turn!==state.view||err.stale)return
    before.replaceChildren(h('div','card empty',h('p','',err.message),
      button('重新加载',()=>reload(),'','refresh')))
  }finally{if(turn===state.view){before.removeAttribute('aria-busy');before.inert=false}}
}
async function validate(){
  if(!state.me||document.hidden)return
  const old=state.me
  try{
    const me=await api('auth/me')
    if(old!==state.me)return
    if(JSON.stringify(old.teaching_classes)!==JSON.stringify(me.teaching_classes)||old.rev!==me.rev){
      close()
      home(me)
    }
  }catch(e){if(!e.stale && state.me)login('身份暂时无法确认，请重新登录。')}
}
document.addEventListener('visibilitychange',validate)
window.addEventListener('pageshow',e=>{if(e.persisted)validate()})
setInterval(validate,30000)
api('auth/me').then(home).catch(e=>login(e.status===401?'':'无法连接本机课堂，请检查服务。'))
