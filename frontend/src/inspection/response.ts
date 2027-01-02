import { matchesDiff, sameCode } from './difference'
import type { FixRequest, Mode, Model, Plan, Question, Repair, Report, Scan, Task } from './types'
import { validateDomain } from './input'

// Validate before updating any UI state. Ignore unrelated extensions from newer servers.
const record = (v: unknown): v is Record<string, unknown> =>
  !!v && typeof v === 'object' && !Array.isArray(v)
const text = (v: unknown): v is string => typeof v === 'string'
const integer = (v: unknown): v is number => Number.isSafeInteger(v) && Number(v) >= 0
const tools = new Set(['output','boolean','loop','sort','fresh','unchanged','state'])
const labels = (v: unknown): v is Record<string, string> => record(v) && Object.entries(v).every(([key, value]) => tools.has(key) && text(value))
const argsList = (v: unknown) => Array.isArray(v) && v.every(Array.isArray)
const hit = (v: unknown) => record(v) && text(v.source) && text(v.tool) && tools.has(v.tool)
  && (v.args === null || Array.isArray(v.args)) && text(v.want) && text(v.got)
const evidence = (v: unknown) => Array.isArray(v) && v.every(hit)
const statuses = ['flag', 'clear', 'old', 'skip'] as const

function check(valid: unknown): asserts valid {
  if (!valid) throw Error('返回的数据不完整或格式有误，请重试或联系管理员。')
}

export function modelInfo(value: unknown): Model {
  check(record(value) && record(value.model))
  const { ok, name, why } = value.model
  check(typeof ok === 'boolean' && text(name) && text(why))
  return { ok, name, why, cloud: value.model.provider === 'cloud' }
}

export function readPlan(v: unknown, task: Task, requested: Mode, mock: boolean): Plan {
  check(record(v) && (v.mode === 'cpu' || v.mode === 'model')
    && labels(v.options) && !!v.options.output && labels(v.selected)
    && argsList(v.probes) && Array.isArray(v.manual) && v.manual.every(text)
    && Array.isArray(v.relations) && (v.summary == null || text(v.summary))
    && (v.compare == null || text(v.compare)) && (v.after == null || typeof v.after === 'boolean')
    && (v.inferred == null || typeof v.inferred === 'boolean'))
  // No fallback is defined. The legacy simulator always replays a CPU template.
  if (!mock && v.mode !== requested) {
    throw Error('返回的规划模式与本次选择不一致，未采用该方案。请重新分析或联系管理员。')
  }
  const { options, selected } = v
  check(Object.keys(selected).every(k => Object.hasOwn(options,k)))
  const m = v.metric
  check(m == null || (record(m) && Number.isFinite(m.ms)
    && [m.prompt, m.tokens, m.cached].every(n => n == null || integer(n))))
  try { validateDomain(v.domain, task.tests) }
  catch { throw Error('服务返回的参数范围格式有误，请核对题面或联系管理员。') }
  return v as Plan
}

// Only original-pass submissions vote. v8.2 reports at most three representative
// questions and the most common outputs, so the visible sum may be incomplete.
function checkVotes(questions: Question[], disagreements: number, eligible: number) {
  const valid = questions.length <= Math.min(3, disagreements)
    && (disagreements === 0 || (eligible >= 2 && questions.length > 0))
    && questions.every(({ distribution, split }) => {
      if (distribution.length < 2 || distribution.length > eligible || split < 1 || split >= eligible) return false
      const seen = new Set<string>()
      let total = 0, largest = 0
      for (const [label, votes] of distribution) {
        if (seen.has(label) || votes < 1 || votes > eligible - total) return false
        seen.add(label)
        total += votes
        largest = Math.max(largest, votes)
      }
      return split === eligible - largest
    })
  if (!valid) throw Error('分歧数据与参与统计的人数不一致，未采用本次结果。请重新质检或联系管理员。')
}

export function readReport(v: unknown, scan: Scan, mock: boolean): Report {
  check(record(v) && text(v.token) && v.token.trim() && record(v.counts)
    && [v.extra, v.holdout, v.original, v.dropped].every(integer)
    && integer(v.total) && integer(v.known) && integer(v.disagreements)
    && typeof v.reference === 'boolean' && argsList(v.excluded) && (v.tools == null || labels(v.tools)))
  check(Array.isArray(v.rows) && v.rows.every((r: unknown) =>
    record(r) && text(r.id) && r.id && statuses.some(k => r.status === k)
    && evidence(r.hits) && (r.note == null || text(r.note))
    && (r.failures === undefined || integer(r.failures)) && (r.old === undefined || integer(r.old))))
  check(Array.isArray(v.questions) && v.questions.every((q: unknown) => record(q)
    && Array.isArray(q.args) && integer(q.split) && Array.isArray(q.distribution)
    && q.distribution.every((pair: unknown) => Array.isArray(pair) && pair.length === 2 && text(pair[0]) && integer(pair[1]))))
  const { rows, counts } = v
  const ids = new Set(rows.map(row => row.id))
  check(ids.size === rows.length && statuses.every(k => counts[k] === rows.filter(row => row.status === k).length))
  if (!mock) {
    check(ids.size === Object.keys(scan.students).length && Object.keys(scan.students).every(k => ids.has(k)))
    check(JSON.stringify(v.excluded) === JSON.stringify(scan.exclude))
    check(v.reference === !!scan.task.reference && (!v.reference || v.disagreements === 0))
    // Each distinct disagreement needs at least one input without an expected output.
    check(v.disagreements <= v.total - v.known)
    checkVotes(v.questions, v.disagreements, rows.filter(r => r.status === 'clear' || r.status === 'flag').length)
  }
  return v as Report
}

function checkRounds(trace: Repair['trace'], manual: boolean, cloud: boolean) {
  // One manual or cloud candidate, four local model candidates per round.
  const valid = trace.length > 0 && trace.length <= (manual ? 1 : 3)
    && trace.every(({ turn, n, valid, issue }, i) => {
      if (turn !== i + 1 || n !== (manual || cloud ? 1 : 4) || valid > n) return false
      if (typeof issue === 'string') return valid === 0
      if (issue.length) return valid > 0 && issue.length <= 2
      // Once the visible checks pass, v8.2 freezes the candidate for holdout.
      return valid === 0 || turn === trace.length
    })
  if (!valid) throw Error('验证记录的轮次或候选数量不一致，未采纳本次数据。请重试或联系管理员。')
}

export function readRepair(v: unknown, request: FixRequest, source: string, mock: boolean, cloud = false): Repair {
  check(record(v) && typeof v.ok === 'boolean' && text(v.message)
    && Array.isArray(v.trace) && v.trace.every((t: unknown) =>
      record(t) && integer(t.turn) && integer(t.n) && integer(t.valid)
      && (text(t.issue) || evidence(t.issue))))
  check(!v.ok || (text(v.code) && v.code.trim() && text(v.diff) && text(v.reason)))
  const manual = request.mode === 'manual'
  // A failed holdout may have no visible issue. Only a successful final round
  // must have an evaluable candidate and no error or visible counterexample.
  checkRounds(v.trace, manual && !mock, cloud)
  if (v.ok) {
    const last = v.trace.at(-1)
    check(last.valid > 0 && Array.isArray(last.issue) && !last.issue.length)
    // The old simulator returns its own fixed submissions, unrelated to the editor.
    if (!mock) {
      check(text(v.code) && text(v.diff) && text(source))
      if (manual && !sameCode(request.code, v.code)) {
        throw Error('返回的候选与您提交的代码不一致，未采纳本次数据。草稿已保留，请重新验证或联系管理员。')
      }
      if (!matchesDiff(source, v.code, v.diff)) {
        throw Error('原稿、候选与最终差异不一致，未采纳本次数据。请重新验证或联系管理员。')
      }
    }
  }
  const say = v.say
  check(say == null || (record(say) && text(say.text) && typeof say.shown === 'boolean' && Number.isFinite(say.match)))
  return v as Repair
}
