import example from './teacher-demo.json'
import type { Attempt, Row, Session, Task } from './types'

export function impact(rows: Row[], penalty: number) {
  const points = penalty === 5 || penalty === 10 ? penalty : 0
  const flagged = rows.filter(row => row.status === 'flag').map(row => row.id)
  const affectedIds = points ? [...new Set(flagged)] : []
  return {
    policy: points ? '模拟扣' + points + '分' : '只提醒',
    assumedBase: 100,
    penalty: points,
    affectedIds,
    changed: affectedIds.length,
    simulatedScore: 100 - points,
    written: 0,
  }
}

const tools = new Set(['output', 'boolean', 'loop', 'sort', 'fresh', 'unchanged', 'state'])
const sources = new Set(['原测', '补测', '教师补测', '静态结构'])
const reasons = new Set(['题意不明确', '可能超出输入范围', '需要人工核对'])
const hidden = '已隐藏'

// Exact allow-list, independent of the order of JSON object members.
function matches(actual: unknown, expected: unknown): boolean {
  if (actual === expected) return true
  if (!expected || typeof expected !== 'object' || !actual || typeof actual !== 'object'
      || Array.isArray(actual) !== Array.isArray(expected)) return false
  return Object.keys(actual).length === Object.keys(expected).length &&
    Object.entries(expected).every(([key,value]) =>
      Object.hasOwn(actual,key) && matches((actual as Record<string, unknown>)[key], value))
}

// Only these three top-level omissions have identical defaults in v8.2.
function withDefaults({ confirmed = [], reserve = [], compare = 'exact', ...rest }: Task) {
  return { ...rest, confirmed, reserve, compare }
}

export function isOfficial({ request, report }: Session) {
  const { students, ...task } = example
  return matches(withDefaults(request.task), withDefaults(task)) && matches(request.students, students)
    && request.tools.length === 2 && request.tools.includes('output') && request.tools.includes('boolean')
    && report.rows.length === 6 && report.rows.every(row => Object.hasOwn(students, row.id))
    && !request.probes.length
}

function safeOutput(value: string) {
  return /^(?:true|false|True|False|None|null)$/.test(value) ? value : hidden
}

export function sanitized(session: Session, attempts: Map<string, Attempt>, penalty: number, exportedAt?: string) {
  const { request, report } = session
  const { clear, flag, old, skip } = report.counts
  const official = isOfficial(session)
  const inputs = new Map<string, string>()
  function safeInput(args: unknown[] | null) {
    if (args === null) return null
    if (official && args.length === 1 && Number.isInteger(args[0]) && Number(args[0]) >= 0 && Number(args[0]) <= 31) return args
    const key = JSON.stringify(args)
    if (!inputs.has(key)) inputs.set(key, '输入组-' + (inputs.size + 1))
    return inputs.get(key)
  }
  const aliases = new Map<string, string>()
  let serial = 0
  function anonymous(id: string) {
    if (official) return id
    if (!aliases.has(id)) {
      let label
      do { label = '匿名-' + String(++serial).padStart(3, '0') }
      while (Object.hasOwn(request.students, label))
      aliases.set(id, label)
    }
    return aliases.get(id)!
  }
  // Build a fresh object: never serialize the request, report or a repair response.
  const rows = report.rows.map(row => {
    const attempt = attempts.get(row.id)
    return {
      id: anonymous(row.id),
      status: row.status,
      failures: Number.isInteger(row.failures) ? row.failures : undefined,
      hits: row.hits.filter(hit => sources.has(hit.source) && tools.has(hit.tool)).map(hit => ({
        tool: hit.tool,
        source: hit.source,
        args: safeInput(hit.args),
        want: safeOutput(hit.want),
        got: safeOutput(hit.got),
      })),
      verification: attempt ? {
        mode: attempt.mode,
        ok: attempt.result.ok,
        rounds: attempt.result.trace.length,
      } : null,
    }
  })
  const preview = impact(report.rows, penalty)
  return {
    title: official ? example.title : '自定义作业（题名已隐藏）',
    exportedAt,
    notice: '假设原测通过均为 100 分，仅作模拟，未写正式成绩。',
    redaction: official ? '统一示例保留演示编号与天数，隐藏源码和自由文本。'
      : '全员使用本报告内的临时编号。相同输入共用组号，仅保留布尔值和空值输出。',
    tools: request.tools.filter(tool => tools.has(tool)),
    exclude: request.exclude.map(safeInput),
    reasons: request.exclude.map((_, i) => reasons.has(session.reasons[i]) ? session.reasons[i] : hidden),
    counts: { clear, flag, old, skip },
    rows,
    impact: { ...preview, affectedIds: preview.affectedIds.map(anonymous) },
  }
}
