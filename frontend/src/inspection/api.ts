import type { FixRequest, Mode, Scan, Task } from './types'
import { modelInfo, readPlan, readRepair, readReport } from './response'

import { api as campus } from '../campus/api'
export const simulated = false

async function request(action: 'tasks' | 'plan' | 'scan' | 'repair', data?: unknown): Promise<unknown> {
  if (data !== undefined && new Blob([JSON.stringify(data)]).size > 65536)
    throw Error('请求超过 64 KB，请精简题面或分批检查。')
  return campus(action === 'tasks' ? 'tasks' : 'new/' + action, data)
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
  async repair(data: FixRequest, source: string, cloud: boolean) {
    return readRepair(await request('repair', data), data, source, simulated, cloud)
  },
}
