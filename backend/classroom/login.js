const form = document.querySelector('form')
const code = document.querySelector('#code')
const notice = document.querySelector('#notice')
form.addEventListener('submit', async event => {
  event.preventDefault()
  notice.textContent = ''
  try {
    const response = await fetch('/api/teacher/login', {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code: code.value.trim() }),
    })
    if (response.ok) {
      location.replace('/teacher')
      return
    }
    notice.textContent = '口令未通过，请核对当前启动窗口。'
  } catch {
    notice.textContent = '无法连接，请确认本机服务还在运行。'
  }
  code.value = ''
  code.focus()
})
