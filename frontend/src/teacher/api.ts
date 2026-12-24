import type { FixRequest, Mode, Scan, Task } from './types'
import { modelInfo, readPlan, readRepair, readReport } from './response'

// Browser requests stay same-origin. Only the explicit auxiliary dev mode uses the old mock.
export const simulated = import.meta.env.MODE === 'mock'
const params = new URLSearchParams(location.search)
const scenario = simulated ? params.get('mock') : null
let injectExpiry = scenario === 'expired'
const limit = 1_000_000

export class ApiError extends Error {
  constructor(message: string, public status = 0) { super(message) }
}

export function payload(data: unknown) {
  const json = JSON.stringify(data)
  if (new Blob([json]).size >= limit) throw new ApiError('一次请求需小于 1 MB。请拆分班级或减少用例。')
  return json
}

async function request(action: 'tasks' | 'plan' | 'scan' | 'repair', data?: unknown): Promise<unknown> {
  const path = action === 'tasks' ? '/api/tasks' : '/api/new/' + action
  const fault = scenario && ['slow', 'error', 'down'].includes(scenario)
    && (!params.has('step') || params.get('step') === action)
  const body = data === undefined ? undefined : payload(data)
  if (!['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)) {
    throw new ApiError('请在本机打开工作台。')
  }
  let response: Response
  let raw: string
  const signal = AbortSignal.timeout(body ? 240000 : 8000)
  try {
    response = await fetch(path + (fault ? '?mock=' + scenario : ''), {
      method: body ? 'POST' : 'GET',
      headers: body ? { 'Content-Type': 'application/json' } : {},
      body, cache: 'no-store', credentials: 'omit', redirect: 'error',
      signal,
    })
    raw = await response.text()
  } catch (e) {
    throw new ApiError(signal.aborted || (e instanceof Error && e.name === 'TimeoutError')
      ? '等待超时，服务可能仍在处理。请检查本地服务状态后再试。'
      : '无法连接本机服务。请检查服务地址和端口是否就绪。')
  }
  let json
  try { json = JSON.parse(raw) } catch { json = null }
  if (!response.ok || json?.error) {
    const message = typeof json?.error === 'string' ? json.error : typeof json?.detail === 'string' ? json.detail : ''
    const note = response.status === 403 ? ' 请核对本机代理、Host 和 Origin。' : response.status === 502 || /SGLang|模型.*(超时|异常|无响应)/i.test(message)
      ? ' 可先用规则模式分析，或手动试改。'
      : response.status === 404 ? ' 请核对本机接口地址。'
      : response.status >= 500 ? ' 请联系后端同学检查服务。' : ''
    throw new ApiError((message || '服务未完成请求（HTTP ' + response.status + '）') + note, response.status)
  }
  if (!json || typeof json !== 'object') throw new ApiError('未收到有效的 JSON 数据，请检查接口地址。')
  return json
}

export const api = {
  async tasks() {
    return modelInfo(await request('tasks'))
  },
  async plan(task: Task, mode: Mode) {
    return readPlan(await request('plan', { task, mode }), task, mode, simulated)
  },
  async scan(scan: Scan) {
    return readReport(await request('scan', scan), scan, simulated)
  },
  async repair(data: FixRequest, source: string) {
    const body = injectExpiry ? { ...data, token: 'expired' } : data
    injectExpiry = false
    return readRepair(await request('repair', body), data, source, simulated)
  },
}
