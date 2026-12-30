// 联调预览独立于团队前端。只用文本节点显示数据库内容。
export const root=document.querySelector('#root'), dialog=document.querySelector('#modal')
export const state={me:null,epoch:0,view:0,page:'',reload:null,exit:null}
export const roles={student:'学生',teacher:'教师',admin:'管理员'}
const paths={
  brand:'M3 7 12 3 21 7 12 11Z M3 12l9 4 9-4 M3 17l9 4 9-4',
  users:'M15 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2 M12.5 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M16 3a4 4 0 0 1 0 8 M18 14a5 5 0 0 1 4 5v2',
  class:'M2 6l10-4 10 4-10 4Z M5 8v7l7 3 7-3V8 M22 7v8',
  roles:'M12 2l8 3v6c0 5-4 9-8 11-4-2-8-6-8-11V5Z M8 12l3 3 5-6',
  model:'M2 12h5l3-8 4 16 3-8h5',
  logs:'M4 3h16v18H4Z M8 8h8 M8 12h8 M8 16h5',
  plus:'M12 5v14 M5 12h14',
  search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0 M15 15l6 6',
  upload:'M12 16V3 M7 8l5-5 5 5 M3 15v5h18v-5',
  exit:'M10 4H4v16h6 M8 12h13 M16 7l5 5-5 5',
  key:'M10 14a6 6 0 1 1 4-4L4 20H2v-4l3-3 M16 7h.1',
  close:'M6 6l12 12 M18 6 6 18',
  right:'m9 6 6 6-6 6',left:'m15 6-6 6 6 6',
  arrow:'M3 12h17 M14 6l6 6-6 6',
  refresh:'M20 11a8 8 0 1 0-2 7 M20 4v7h-7',
  book:'M12 6Q8 2 2 4v15q6-2 10 2 4-4 10-2V4q-6-2-10 2v15',
  ink:'M3 21h5L21 8l-5-5L3 16Z M13 6l5 5',
  check:'M4 12l5 5 11-11',
  lock:'M5 10h14v11H5Z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3'
}
export function icon(key){
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
  svg.setAttribute('viewBox','0 0 24 24')
  svg.setAttribute('aria-hidden','true')
  const p=document.createElementNS(svg.namespaceURI,'path')
  p.setAttribute('d',paths[key]||paths.book)
  svg.append(p)
  return svg
}
export function h(tag,cls,...parts){
  const el=document.createElement(tag)
  if(cls)el.className=cls
  for(const part of parts.flat()) if(part!==null&&part!==undefined&&part!==false)el.append(part)
  return el
}
export const row=(...args)=>h('div','row',...args)
export const col=(...args)=>h('div','col',...args)
export const small=t=>h('span','muted',t)
export const mono=t=>h('span','mono',t)
export const badge=(label,tone='')=>h('span','badge '+tone,label)
export const empty=t=>h('div','empty',t)
export const nameplate=(name,sub,tone='')=>h('div','row person',h('b','avatar '+tone,Array.from(name)[name.startsWith('小')&&name.length>1?1:0]),h('div','name',h('b','',name),sub?small(sub):null))
export const fmt=t=>t?t.replace('T',' ').slice(0,16):'—'
export const card=(...content)=>h('section','card',...content)
export const title=(name,desc,actions)=>h('div','heading',h('div','',h('h1','',name),small(desc)),actions)
export const panelTitle=(text,...actions)=>h('div','panelTitle',h('h2','',text),row(...actions))
export function table(cols,rows,msg='暂无内容'){
  return h('div','scroll',h('table','',h('thead','',h('tr','',cols.map(n=>h('th','',n)))),
    h('tbody','',rows.map(cells=>h('tr','',cells.map(x=>h('td','',x??'—')))))),!rows.length?empty(msg):null)
}
export function button(label,fn,kind='',symbol=''){
  const b=h('button',kind,symbol?icon(symbol):null,label)
  b.type='button'
  b.addEventListener('click',async()=>{
    if(b.disabled)return
    b.disabled=true
    try{await fn()}catch(e){fail(e)}finally{b.disabled=false}
  })
  return b
}
export function input(label,value='',type='text',placeholder=''){
  const el=h('input')
  el.type=type;el.value=value;el.placeholder=placeholder
  el.setAttribute('aria-label',label)
  if(type==='password')el.autocomplete='new-password'
  return el
}
export function select(label,opts,current){
  const s=h('select')
  s.setAttribute('aria-label',label)
  for(const [v,k] of opts){const op=h('option','',k);op.value=v;s.append(op)}
  if(current!==undefined)s.value=current
  return s
}
export const field=(label,el)=>h('label','field',label,el)
export const tip=t=>h('p','tip',t)
export const grid=(...e)=>h('div','grid',...e)
export const checks=t=>h('span','online',h('i','dot'),t)
export function close(){if(dialog.open)dialog.close();dialog.replaceChildren()}
export function modal(name,...content){
  const x=button('',close,'icon','close')
  x.setAttribute('aria-label','关闭窗口')
  dialog.replaceChildren(h('div','modalHead',h('h2','',name),x),h('div','modalBody',...content,
    h('div','errorText')))
  if(!dialog.open)dialog.showModal()
  dialog.scrollTop=0
}
dialog.addEventListener('cancel',e=>{
  if(dialog.querySelector('form[aria-busy="true"]'))e.preventDefault()
  else dialog.replaceChildren()
})
export function editor(name,fields,save,label='保存',kind='primary'){
  const form=h('form','col',...fields)
  const go=h('button',kind,label)
  go.type='submit'
  const cancel=button('取消',close)
  form.append(h('footer','actions',cancel,go))
  form.addEventListener('submit',async e=>{
    e.preventDefault()
    if(go.disabled||!form.isConnected)return
    const x=dialog.querySelector('.modalHead button')
    form.setAttribute('aria-busy','true')
    x.disabled=go.disabled=cancel.disabled=true
    const err=dialog.querySelector('.errorText')
    if(err)err.textContent=''
    try{
      const result=await save()
      if(result!==false&&form.isConnected){close();toast('已完成');await state.reload()}
    }catch(e){if(form.isConnected)fail(e)}finally{
      form.removeAttribute('aria-busy')
      x.disabled=go.disabled=cancel.disabled=false
    }
  })
  modal(name,form)
}
export function confirmOp(name,description,save,ok='确认',kind='danger'){
  editor(name,[h('p','explain',description)],save,ok,kind)
}
let timer
export function toast(message){
  const node=document.querySelector('#toast')
  clearTimeout(timer);node.textContent=message;node.hidden=false
  timer=setTimeout(()=>node.hidden=true,3000)
}
export function fail(err){
  if(err?.stale)return
  const el=dialog.open?dialog.querySelector('.errorText'):null
  const msg=err.message||'操作失败，请刷新重试。'
  if(el)el.textContent=msg
  else toast(msg)
}
export async function api(path,body,method,extra={}){
  const epoch=state.epoch
  const headers={...extra}
  if(body!==undefined)headers['Content-Type']='application/json'
  if(state.me)headers['X-CSRF-Token']=state.me.csrf_token
  const res=await fetch('/api/'+path,{method:method||(body===undefined?'GET':'POST'),headers,
    credentials:'same-origin',cache:'no-store',body:body===undefined?undefined:JSON.stringify(body)})
  const data=await res.json()
  if(epoch!==state.epoch)throw Object.assign(new Error(),{stale:true})
  if(!res.ok){
    if(state.me&&(res.status===401||data.code==='CSRF_INVALID'))state.exit('登录已变化，请重新进入。')
    throw Object.assign(new Error(data.message||data.error||'请求失败，请刷新。'),{status:res.status,code:data.code})
  }
  return data
}
export const patch=(url,data)=>api(url,data,'PATCH')
export const action=(path,data,key=crypto.randomUUID())=>api(path,data,'POST',{'Idempotency-Key':key})
export const url=(path,values)=>path+'?'+new URLSearchParams(Object.entries(values).filter(([,x])=>x!==''&&x!=null))
