export type Mode = 'cpu' | 'model'
export type TestCase = { args: unknown[]; expected: unknown; after?: unknown; accepted?: unknown[] }
export type Domain = { type: string; [key: string]: unknown }
export type Task = {
  title: string
  function: string
  prompt: string
  rubric: string
  reference?: string
  tests: TestCase[]
  domain?: Domain[]
  confirmed?: TestCase[]
  reserve?: TestCase[]
  compare?: string
}
export type Roster = Record<string, string>
export type Work = { task: Task; students: Roster }
export type Model = { cloud: boolean; ok: boolean; name: string; why: string }
export type Plan = {
  domain: Domain[]
  options: Record<string, string>
  selected: Record<string, string>
  manual: string[]
  probes: unknown[][]
  relations: unknown[]
  inferred?: boolean
  summary?: string
  mode: Mode
  compare?: string
  after?: boolean
  metric?: { ms: number; prompt: number | null; tokens: number | null; cached: number | null } | null
}

export type Scan = Work & {
  tools: string[]
  confirmed: true
  probes: unknown[][]
  exclude: unknown[][]
}
export type Status = 'flag' | 'clear' | 'old' | 'skip'
export type Evidence = { args: unknown[] | null; want: string; got: string }
export type Hit = Evidence & { source: string; tool: string }
export type Row = { id: string; status: Status; note?: string; hits: Hit[]; failures?: number }

export type Question = { args: unknown[]; distribution: [string, number][]; split: number }
export type Report = {
  token: string
  counts: Record<Status, number>
  rows: Row[]
  questions: Question[]
  total: number
  extra: number
  holdout: number
  reference: boolean
  original: number
  known: number
  tools?: Record<string, string>
  excluded: unknown[][]
  dropped: number
  disagreements: number
}
export type Repair = {
  message: string
  trace: { turn: number; n: number; valid: number; issue: Hit[] | string }[]
  say?: { text: string; shown: boolean; match: number } | null
} & ({ ok: true; code: string; diff: string; reason: string } | { ok: false })
export type FixRequest = { token: string; id: string } & ({ mode: 'model' } | { mode: 'manual'; code: string })
export type Attempt = { result: Repair; mode: FixRequest['mode']; submitted?: string }
// 最近一份通过验证的 AI 候选。token 记录它依据的是哪份报告。
export type Candidate = { token: string; code: string }
export type Session = { mode: Mode; request: Scan; report: Report; reasons: string[]; change?: string }
