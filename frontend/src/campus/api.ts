import type { ChangePassword, ErrorBody, Login, Me, OK } from './types'

export class ApiError extends Error {
  readonly code: string
  readonly retryable: boolean
  readonly field?: string | null
  readonly request_id?: string
  readonly stale: boolean

  constructor(readonly status: number, data: Partial<ErrorBody>) {
    super(data.code === 'REVIEW_BUSY' ? '正在处理另一份报告，请稍后手动重试。' : data.message || '请求失败，请稍后重试。')
    this.name = 'ApiError'
    this.code = data.code || 'REQUEST_FAILED'
    this.retryable = data.retryable === true
    this.request_id = data.request_id
    this.field = data.field
    this.stale = this.code === 'STALE_RESPONSE'
  }
}

// A lost response does not imply that the server rolled back the write.
export function isUncertain(error: unknown) {
  return error instanceof ApiError && !error.stale && error.code !== 'REVIEW_BUSY'
    && (error.code === 'NETWORK' || error.status >= 500
      || (error.status >= 200 && error.status < 300 && error.code === 'SERVICE_UNAVAILABLE'))
}

type Session = { me: Me | null; epoch: number; message: string; restoring: boolean }
let session: Session = { me: null, epoch: 0, message: '', restoring: true }
const listeners = new Set<() => void>()
const channel = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('edu-campus-identity')

export function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => { listeners.delete(listener) }
}
export const snapshot = () => session

// Changing the epoch also unmounts all drafts, dialogs and temporary reports.
function replace(me: Me | null, message = '', broadcast = false) {
  session = { me, message, epoch: session.epoch + 1, restoring: false }
  listeners.forEach(listener => listener())
  if (broadcast) channel?.postMessage('changed')
}
if (channel) channel.onmessage = () => replace(null, '其他标签页的登录状态已变化，请重新登录。')

export function url(path: string, values: Record<string, string | number | boolean | null | undefined>) {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(values)) {
    if (value != null && value !== '') params.set(key, String(value))
  }
  return params.size ? path + '?' + params : path
}

const studentWrite = /^v1\/(items\/[^/]+\/submissions|submissions\/[^/]+\/(hints|help-requests)|learning-rounds\/[^/]+\/(attempts|explanations))$/
const stale = () => new ApiError(0, { code: 'STALE_RESPONSE' })

export async function api<T>(path: string, body?: unknown, method = body === undefined ? 'GET' : 'POST', key?: string): Promise<T> {
  const { epoch, me } = session
  const route = path.split('?')[0]
  const headers: Record<string, string> = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (route !== 'auth/login') {
    if (me) headers['X-CSRF-Token'] = me.csrf_token
    else if (route !== 'auth/me') throw stale()
  }
  if (method === 'POST' && studentWrite.test(route)) headers['Idempotency-Key'] = key ?? crypto.randomUUID()
  let response: Response
  let data: unknown
  try {
    response = await fetch('/api/' + path, {
      method, headers, credentials: 'same-origin', cache: 'no-store',
      body: body === undefined ? undefined : JSON.stringify(body),
    })
    data = await response.json().catch(() => null)
  } catch {
    if (epoch !== session.epoch) throw stale()
    throw new ApiError(0, { code: 'NETWORK', message: '无法连接校园服务，请检查网络和本机服务。', retryable: true })
  }
  if (epoch !== session.epoch) throw stale()
  if (!response.ok || !data || typeof data !== 'object') {
    const failure = new ApiError(response.status, data && typeof data === 'object' ? data : {
      code: 'SERVICE_UNAVAILABLE', message: '校园服务未返回有效数据，请检查服务和代理端口。', retryable: true,
    })
    if (me && (response.status === 401 || failure.code === 'CSRF_INVALID')) {
      replace(null, '登录已失效或账号已切换，请重新登录。')
    } else if (me && failure.status === 403 && route !== 'auth/me' && failure.code !== 'CHECK_PASSWORD') {
      void validate()
    }
    throw failure
  }
  return data as T
}

function checkMe(me: Me) {
  if (!me.csrf_token || !me.user_id || !['student', 'teacher', 'admin'].includes(me.role)) {
    throw new ApiError(0, { message: '无法识别当前身份，请检查校园服务版本。' })
  }
  return me
}

export async function restore() {
  const epoch = session.epoch
  try {
    const me = checkMe(await api<Me>('auth/me'))
    if (epoch === session.epoch) replace(me)
  } catch (error) {
    if (epoch === session.epoch) replace(null, error instanceof ApiError && error.status === 401
      ? '' : '暂时无法恢复登录，请检查校园服务或重新登录。')
  }
}

let refreshing: symbol | undefined
export async function refreshMe(): Promise<Me> {
  const { me: previous, epoch } = session
  if (!previous) throw stale()
  const request = Symbol()
  refreshing = request
  try {
    const me = checkMe(await api<Me>('auth/me'))
    if (epoch !== session.epoch || request !== refreshing) throw stale()
    if (me.status === 'disabled' || me.user_id !== previous.user_id ||
        me.csrf_token !== previous.csrf_token || me.role !== previous.role) {
      replace(null, '登录身份已变化，请重新登录。')
      throw stale()
    }
    // Views reconcile class membership locally. A profile edit must not remount the desk.
    session = { ...session, me }
    listeners.forEach(listener => listener())
    return me
  } catch (error) {
    if (epoch === session.epoch && error instanceof ApiError && error.status === 403) {
      replace(null, '当前身份无法继续访问，请重新登录。')
    }
    throw error
  } finally {
    if (refreshing === request) refreshing = undefined
  }
}

export async function validate() {
  if (!session.me || refreshing || document.hidden) return
  try { await refreshMe() }
  catch { /* Keep unsaved work through temporary failures. Auth failures invalidate the session above. */ }
}

export async function login(body: Login) {
  const epoch = session.epoch
  const me = checkMe(await api<Me>('auth/login', body))
  if (epoch === session.epoch) replace(me, '', true)
}

export async function signOut(password?: ChangePassword) {
  const epoch = session.epoch
  await api<OK>(password ? 'auth/change-password' : 'auth/logout', password ?? {})
  if (epoch === session.epoch) replace(null, password ? '密码已更新，请重新登录。' : '已退出登录。', true)
}
