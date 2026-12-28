// 题面、原稿和输入的自由文本只写入 textContent。
const questions = document.querySelector('#questions')
const statements = document.querySelector('#statements')
const refresh = document.querySelector('#refresh')
const statusBox = document.querySelector('#status')
const drafts = new Map()
const state = { pending: '待教师确认', confirmed: '已确认自述', revoked: '已撤销确认' }
let working = false

function el(tag, text, cls) {
  const node = document.createElement(tag)
  if (text != null) node.textContent = text
  if (cls) node.className = cls
  return node
}
function announce(text, bad = false) {
  statusBox.textContent = text
  statusBox.className = bad ? 'bad' : ''
}
async function request(name, body) {
  const response = await fetch('/api/teacher/' + name, body
    ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
    : { cache: 'no-store' })
  const result = await response.json()
  if (!response.ok) throw Error(result.error || result.message || '无法更新，请刷新列表。')
  return result
}
function card(row) {
  const box = el('article')
  const header = el('div', null, 'line')
  const link = el('a', '查看对应批改')
  link.href = '/teacher?' + new URLSearchParams({ book: row.book_id, sid: row.sid }) + '#grade'
  link.target = '_blank'
  link.rel = 'noopener'
  header.append(el('h3', row.title + ' · ' + row.sid), link)
  const info = '第 ' + row.attempt_no + ' 次提交 · ' + row.suite_id + ' · ' + row.created_at.slice(0,16).replace('T',' ')
  box.append(header, el('small',info), el('blockquote',row.text))
  const details = el('details')
  details.append(el('summary',row.old_source ? '对照修改前后的代码' : '查看本次提交原稿'))
  if (row.old_source) {
    details.append(el('h4',row.from_starter ? '题目初始代码' : '修改前'),el('pre',row.old_source),el('h4','修改后'))
  }
  details.append(el('pre', row.source))
  box.append(details)
  return box
}
function question(row) {
  const box = card(row)
  const text = el('textarea')
  text.placeholder = '给出一个可验证的方向，请勿包含隐藏用例或其他学生信息。'
  text.rows = 3
  text.maxLength = 500
  text.setAttribute('aria-label','回复 '+row.sid)
  text.value = drafts.get(row.help_id) || ''
  text.oninput = () => drafts.set(row.help_id, text.value)
  const send = el('button','发送回复','primary')
  send.onclick = () => {
    if (!text.value.trim()) { text.focus(); announce('请先填写回复。',true); return }
    if (confirm('确认将回复仅发送给 ' + row.sid + ' 对应的学生？')) {
      perform('reply',{ submission_id:row.submission_id, help_id:row.help_id, text:text.value.trim() },'回复已送达该学生的反馈列表。')
    }
  }
  const foot = el('footer')
  foot.append(el('small','仅回复该次提问，最多 500 字'),send)
  box.append(text,foot)
  return box
}
function statement(row) {
  const box = card(row)
  const foot = el('footer')
  const approved = row.state === 'confirmed'
  const button = el('button',approved ? '撤销确认' : '确认自述',approved ? '' : 'primary')
  button.onclick = () => {
    if (confirm('确认对 ' + row.sid + ' 的自述修订 ' + row.rev + ' 执行「' + button.textContent + '」？')) {
      perform('review-explanation',{ submission_id:row.submission_id, explanation_id:row.explanation_id,
        action:approved ? 'revoke' : 'confirm', review_rev:row.review_rev },'自述记录已更新，成绩保持不变。')
    }
  }
  foot.append(el('strong','修订 ' + row.rev + ' · ' + state[row.state]),button)
  box.append(foot)
  return box
}
async function perform(action, body, success) {
  if (working) return
  working = true
  const buttons = document.querySelectorAll('button, textarea')
  buttons.forEach(b => { b.disabled = true })
  announce(action ? '正在保存…' : '正在读取…')
  let saved = false
  try {
    if (action) {
      await request(action,{...body,confirm:true})
      saved = true
      if (body.help_id) drafts.delete(body.help_id)
    }
    const data = await request('follow-up')
    questions.replaceChildren(...data.questions.map(question))
    statements.replaceChildren(...data.explanations.map(statement))
    if (!data.questions.length) questions.append(el('div','暂无待回复的问题。','empty'))
    if (!data.explanations.length) statements.append(el('div','学生在学习追问中保存修改原因后，可在这里核对。','empty'))
    announce(success || '')
  } catch (e) {
    announce(saved ? '已保存，但列表未刷新，请重新读取。' : e.message,true)
  } finally {
    working = false
    buttons.forEach(b => { b.disabled = false })
    if (action) statusBox.scrollIntoView({block:'nearest'})
  }
}
refresh.onclick = () => perform()
perform()
