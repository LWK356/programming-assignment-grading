import type { Domain, Roster, Task, TestCase, Work } from './types'

export type TestInput = { args: string; expected: string; other?: Partial<TestCase> }
export type Draft = Omit<Task, 'tests' | 'reference'> & {
  tests: TestInput[]
  reference: string
  students: Roster
}
export function parse(text: string, name: string) {
  try {
    return JSON.parse(text, (_key, value) => {
      if (typeof value === 'number' && (!Number.isFinite(value) || Math.abs(value) > 1e15)) throw Error()
      return value
    })
  }
  catch { throw Error(name + '不是有效的 JSON 或数值超出 ±10¹⁵。字符串要用双引号，布尔值用 true 或 false。') }
}
export function validate(ok: unknown, message: string): asserts ok {
  if (!ok) throw Error(message)
}
function record(v: unknown): v is Record<string, unknown> {
  return !!v && typeof v === 'object' && !Array.isArray(v)
}
const length = (v: string) => [...v].length
function validSource(v: unknown): v is string {
  return typeof v === 'string' && !!v.trim() && length(v) <= 10000
}

export function validateRoster(value: unknown): asserts value is Roster {
  validate(record(value), '学生提交应为编号与 Python 源码对应的对象。')
  validate(Object.keys(value).length <= 200, '每次最多导入 200 份提交。')
  const identities = new Set<string>()
  for (const [id, source] of Object.entries(value)) {
    validate(id && length(id) <= 100, '提交编号需要 1–100 个字符。')
    validate(id === id.trim(), '提交编号首尾不能有空白。请检查 JSON 键或文件名，避免与已有编号混淆。')
    validate(!/[\p{Cc}\p{Cf}\p{Cs}\p{Default_Ignorable_Code_Point}\p{Zl}\p{Zp}]/u.test(id),
      '提交编号含不可见字符或控制符，请重新填写。')
    // Compare compatibility forms for ambiguity only. Never change a student's key.
    const key = id.normalize('NFKC').replace(/\s+/gu, ' ')
    validate(!identities.has(key), '提交编号重复或显示相同，请检查全半角、空白和组合字符。')
    identities.add(key)
    validate(validSource(source), '每份提交需有非空源码，最多 10000 字。')
  }
}
export function testInputs(tests: unknown): TestInput[] {
  validate(Array.isArray(tests) && tests.length <= 2000, '测试用例应为数组，最多 2000 条。')
  return tests.map((test, i) => {
    validate(record(test) && Array.isArray(test.args) && 'expected' in test, '用例 ' + (i + 1) + ' 需要 args 数组和 expected。')
    const { args, expected, ...other } = test
    validate(Object.keys(other).every(k => ['accepted', 'after'].includes(k)), '存在未支持的用例字段。')
    return { args: JSON.stringify(args), expected: JSON.stringify(expected), other }
  })
}

// JSON.parse silently replaces an earlier object member. After syntax validation,
// inspect only structural tokens, skipping strings (including Python source).
export function parsePackage(text: string) {
  const data = parse(text, '题包')
  const scopes: Set<string>[] = []
  for (const match of text.matchAll(/"(?:[^"\\]|\\.)*"|[{}]/g)) {
    const token = match[0]
    if (token === '{') scopes.push(new Set())
    else if (token === '}') scopes.pop()
    else if (/^\s*:/.test(text.slice(match.index + token.length))) {
      const keys = scopes.at(-1)!
      const key = JSON.parse(token)
      validate(!keys.has(key), '题包中有重复编号或字段，请检查后再导入。')
      keys.add(key)
    }
  }
  const draft = loadWork(data)
  // A task-only package is valid. Validate all supplied content before replacement.
  assignment(draft, false)
  return draft
}

export function loadWork(data: unknown): Draft {
  validate(record(data), '请导入作业 JSON 对象。')
  const task = 'task' in data ? data.task : data
  validate(record(task), '题包中的 task 必须是对象。')
  validate(task === data || !('students' in task), '学生名单 students 必须与 task 同级，不能放进 task 里。')
  const students = 'students' in data ? data.students : {}
  validateRoster(students)
  const field = (key: string) => {
    const x = task[key] ?? ''
    validate(typeof x === 'string', key + ' 应为文字。')
    return x
  }
  const extra: Partial<Pick<Task, 'domain' | 'reserve' | 'confirmed' | 'compare'>> = {}
  if (task.domain != null) {
    validate(Array.isArray(task.domain) && task.domain.every((v): v is Domain => record(v) && typeof v.type === 'string'), '输入范围需要含 type 的对象数组。')
    extra.domain = task.domain
  }
  for (const k of ['reserve', 'confirmed'] as const) {
    if (task[k] != null) {
      testInputs(task[k])
      extra[k] = task[k] as TestCase[]
    }
  }
  if (task.compare) {
    validate(['exact', 'lower', 'round2', 'float01'].includes(field('compare')), '题包的输出比较方式暂不支持。')
    extra.compare = field('compare')
  }
  return {
    title: field('title'), function: field('function'), prompt: field('prompt'),
    rubric: field('rubric'), reference: field('reference'), tests: testInputs(task.tests ?? []), students, ...extra,
  }
}
export function assignment(draft: Draft, requireStudents = true): Work {
  const { students, tests, reference, ...fields } = draft
  validate(length(fields.title) <= 100, '题目名称最多 100 字。')
  validate(/^\p{ID_Start}\p{ID_Continue}{0,59}$/u.test(fields.function)
    && !/^(False|None|True|and|as|assert|async|await|break|class|continue|def|del|elif|else|except|finally|for|from|global|if|import|in|is|lambda|nonlocal|not|or|pass|raise|return|try|while|with|yield)$/.test(fields.function),
    '请填写 Python 函数名，最多 60 字，不含括号、空格，不能以下划线开头或使用关键字。')
  validate(fields.prompt.trim(), '请填写题目描述。')
  validate(length(fields.prompt + fields.rubric) <= 3800, '题目描述与评分要求共限 3800 字。')
  validate(!reference.trim() || validSource(reference), '参考答案最多 10000 字。')
  validate(tests.length && tests.length <= 2000, '请提供 1–2000 条原始测试用例。')
  const seen = new Map<string, { label: string; original: boolean; test: string }>()
  const checked = tests.map(({ args: text, expected, other }, i) => {
    const name = '用例 ' + (i + 1)
    const args = parse(text, name + ' 的输入')
    validate(Array.isArray(args) && args.length >= 1 && args.length <= 8, name + ' 的输入应为含 1–8 个位置参数的数组。')
    return { ...other, args, expected: parse(expected, name + ' 的期望输出') }
  })
  validate(checked.every(t => ('after' in t) === ('after' in checked[0])), '原测要么全部提供 after，要么都不提供。')
  const arities = new Set(checked.map(t => t.args.length))
  for (const [group, entries] of [['原测', checked], ['教师补测', fields.confirmed ?? []], ['留出用例', fields.reserve ?? []]] as const) {
    for (const [i,entry] of entries.entries()) {
      const label = '第 ' + (i + 1) + ' 条' + group
      validate(arities.has(entry.args.length), label + '的参数数量与原测不符。')
      const key = JSON.stringify(entry.args)
      const prev = seen.get(key)
      const test = JSON.stringify([entry.expected, entry.after, entry.accepted])
      validate(!prev || (group === '原测' && prev.original && prev.test === test), label + '与' + prev?.label + '输入重复或期望冲突。')
      seen.set(key, { label, original: group === '原测', test })
      if ('accepted' in entry) {
        validate(Array.isArray(entry.accepted) && entry.accepted.some(a => JSON.stringify(a) === JSON.stringify(entry.expected)),
          '多解用例的 accepted 必须包含期望输出。')
      }
    }
  }
  validateRoster(students)
  if (requireStudents) validate(Object.keys(students).length > 0, '请先批量导入学生 .py 文件，或载入有提交的示例。')
  const task = { ...fields, tests: checked, reference: reference.trim() ? reference : '' }
  if (fields.domain) {
    validateDomain(fields.domain, checked)
    validateCases(task, fields.domain, [])
  }
  return { task, students }
}

export function validateDomain(domain: unknown, tests: TestCase[]): asserts domain is Domain[] {
  validate(Array.isArray(domain) && domain.length === Math.max(...tests.map(t => t.args.length)), '参数范围数量应与用例中的最大参数个数一致。')
  domain.forEach((d, i) => {
    const label = '参数 ' + (i + 1)
    validate(record(d) && typeof d.type === 'string' && d.type, label + ' 缺少参数类型。')
    validate(['str','int','int[]','sample'].includes(d.type), label + ' 暂不支持此类型，请用 int、str、int[] 或 sample。')
    if (d.type === 'sample') {
      validate(Array.isArray(d.forms) && d.forms.every(k => ['tuple','float','str','list','dict','NoneType','int','bool'].includes(k)),
        label + ' 的样本类型 forms 有误。')
      return
    }
    const bounds = (a: unknown, b: unknown, floor: number, max: number) =>
      typeof a === 'number' && Number.isInteger(a) && typeof b === 'number' && Number.isInteger(b)
      && a >= floor && b <= max && a <= b
    if (d.type !== 'int') validate(bounds(d.minLen,d.maxLen,0,1024), label + ' 的长度上下界应为 0–1024 的整数，最短不能大于最长。')
    if (d.type === 'str') {
      validate(typeof d.alphabet === 'string' && d.alphabet && length(d.alphabet) <= 512, label + ' 的字符表需要 1–512 个字符。')
      if ('choices' in d) validate(Array.isArray(d.choices) && d.choices.length && d.choices.every(x => typeof x === 'string'), label + ' 的可选值应是非空字符串数组。')
    } else validate(bounds(d.min,d.max,-1e12,1e12), label + ' 的上下界应为 ±10¹² 以内的整数，最小值不能大于最大值。')
    if (d.type === 'int[]') validate(['unique','sorted'].every(k => !(k in d) || typeof d[k] === 'boolean'), label + ' 的去重和排序约束应为布尔值。')
    if (d.type === 'int' && 'le_len' in d) validate(typeof d.le_len === 'number' && Number.isInteger(d.le_len)
      && ['str','int[]'].includes(domain[d.le_len]?.type), label + ' 的 le_len 应指向字符串或数组，编号从 0 开始。')
  })
}

// Only check explicit constraints. Inferred relationships and execution stay on the server.
export function validateCases(task: Task, domain: Domain[], probes: unknown[][]) {
  const sizes = new Set(task.tests.map(t => t.args.length))
  function check(args: unknown[], label: string) {
    validate(sizes.has(args.length), label + '的参数数量不符，应有 ' + [...sizes].join(' 或 ') + ' 个。')
    args.forEach((x,j) => {
      const d = domain[j]
      const name = label + (args.length > 1 ? '参数 ' + (j+1) + ' ' : '')
      const number = (n: unknown) => {
        validate(typeof n === 'number' && Number.isInteger(n), name + '需要整数。')
        validate(n >= Number(d.min), name + '输入为 ' + n + '，低于当前最小值 ' + d.min + '。')
        validate(n <= Number(d.max), name + '输入为 ' + n + '，超出当前最大值 ' + d.max + '。')
      }
      const size = (n: number) => validate(n >= Number(d.minLen) && n <= Number(d.maxLen),
        name + '长度为 ' + n + '，应在 ' + d.minLen + '–' + d.maxLen + ' 之间。')
      if (d.type === 'str') {
        validate(typeof x === 'string', name + '需要字符串。')
        size(length(x))
        validate([...x].every(c => String(d.alphabet).includes(c)), name + '含字符表以外的字符。')
        validate(!Array.isArray(d.choices) || d.choices.includes(x), name + '不在可选字符串中。')
      } else if (d.type === 'int[]') {
        validate(Array.isArray(x), name + '需要整数数组。')
        size(x.length)
        x.forEach(number)
        validate(!d.unique || x.length === new Set(x).size, name + '的数组包含重复值。')
        validate(!d.sorted || x.every((v,i) => !i || v >= x[i-1]), name + '的数组应按升序排列。')
      } else if (d.type === 'int') {
        number(x)
        if (typeof d.le_len === 'number') {
          const other = args[d.le_len]
          const n = typeof other === 'string' ? length(other) : Array.isArray(other) ? other.length : -1
          validate(Number(x) <= n, name + '超出关联参数的长度。')
        }
      }
    })
  }
  for (const [group,entries] of [['原测',task.tests], ['教师补测',task.confirmed ?? []], ['留出用例',task.reserve ?? []]] as const) {
    entries.forEach((test,i) => check(test.args, '第 ' + (i+1) + ' 条' + group))
  }
  probes.forEach((args,i) => check(args, '第 ' + (i+1) + ' 条候选补测'))
}
export async function readFiles(files: File[], extension: string) {
  validate(files.length && files.length <= 200 && files.reduce((n, f) => n + f.size, 0) <= 2_000_000,
    '一次最多选择 200 个文件，总计不超过 2 MB。发送请求时另限 64 KB。')
  validate(files.every(f => f.name.toLowerCase().endsWith(extension)), '请选择 ' + extension + ' 文件。')
  return Promise.all(files.map(async f => {
    const bytes = await f.arrayBuffer()
    try { return new TextDecoder('utf-8', { fatal: true }).decode(bytes) }
    catch { throw Error('文件编码无法识别，请另存为 UTF-8。') }
  }))
}
