// OpenAPI 0.6.2 · backend/docs/openapi.json
// Schema names preserve backend namespaces. Hyphens become underscores.

export type Academics = {
  department?: string
  major?: string
  grade?: string
  administrative_class?: string
}

export type Archive = {
  items: Array<Published>
}

export type Assignment = {
  assignment_id: string
  title: string
  state: 'open' | 'closed'
  opens_at: string
  due_at: string
  course_id: string
  max_attempts: number
  policy_rev: number
  note: string
  items: Array<Item>
}

export type AssignmentCard = {
  assignment_id: string
  title: string
  state: 'open' | 'closed'
  opens_at: string
  due_at: string
}

export type AttemptReceipt = {
  attempt: AttemptRecord
  round_rev: number
  progress: ProgressState
  next_challenge: Challenge | null
}

export type AttemptRecord = {
  attempt_id: string
  kind: 'predict' | 'locate' | 'peek' | 'example' | 'recall'
  seq: number
  verdict: 'pass' | 'wrong' | 'unsure' | 'copied' | 'new_fails' | 'same' | 'viewed'
  input?: Array<number> | null
  answer?: number | null
  observed?: Observation | null
  old_actual?: number | null
  positions?: Array<string> | null
  recalled_text?: string | null
}

export type Auto = {
  passed: number | null
  total: number
  score: number | null
  note: string
  hits: Array<Hit>
}

export type CampusInbox = {
  enabled: boolean
  items: Array<GradeMessage | ReplyMessage>
  unread: number
}

export type CampusPage = {
  items: Array<CodeSummary>
  next_cursor: string | null
  effective_grade: CurrentGrade | null
  latest_action: 'publish' | null
}

export type CampusSubmission = {
  submission_id: string
  item_id: string
  suite_id: string
  submitted_at: string
  passed_count: number
  total_count: number
  provisional_score: number
  status: 'passed' | 'needs_fix' | 'review_required'
  probe_status: 'not_run' | 'conflict' | 'clear'
  source: string
  public_results: Array<PublicResult>
  round_id?: string | null
  effective_grade: CurrentGrade | null
}

export type Catalogue = {
  books: Array<CatalogueRow>
}

export type CatalogueRow = {
  id: string
  course: string
  title: string
  source: string
  n: number
  graded: number
  reviewed: number
  released: number
  flag: number | null
  assignment_id: string
  assignment_title: string
  opens_at: string
  due_at: string
  suite_id: string
  volume: number
  review_required_count: number
  class_id: string
  item_id: string
  rev: number
}

export type Challenge = {
  challenge_id: string
  kind: 'predict' | 'locate'
  input: Array<number>
  options: Array<number>
  positions?: Array<string>
}

export type ChangePassword = {
  old_password: string
  new_password: string
}

export type ChangeStatus = {
  rev: number
  status: 'active' | 'disabled'
}

export type Checked = {
  id: string
  status: 'clear' | 'flag' | 'old'
  hits: Array<Hit>
  old: number
  failures: number
}

export type ClassCards = {
  items: Array<AssignmentCard>
  next_cursor?: null
}

export type ClassInfo = {
  course_id: string
  course_code: string
  title: string
  class_id: string
  class_code: string
  label: string
  term: string
  status: 'active' | 'archived'
  rev: number
  students: number
  teachers: number
}

export type CodeSummary = {
  submission_id: string
  item_id: string
  suite_id: string
  submitted_at: string
  passed_count: number
  total_count: number
  provisional_score: number
  status: 'passed' | 'needs_fix' | 'review_required'
  probe_status: 'not_run' | 'conflict' | 'clear'
}

export type Confirm = {
  confirm: true
}

export type Counts = {
  clear: number
  flag: number
  old: number
  skip: number
}

export type Course = {
  course_id: string
  course_code: string
  title: string
}

export type Courses = {
  items: Array<Course>
}

export type Created = {
  items: Array<Identity>
}

export type CurrentGrade = {
  final_score: number
  created_at: string
}

export type CustomRun = {
  mode: 'custom'
  source: string
  input: Array<number>
}

export type Draft = {
  score: number
  comment: string
  at: string
}

export type EditClass = {
  rev: number
  label?: string | null
  status?: 'active' | 'archived' | null
}

export type EffectiveGrade = {
  attempt_no: number
  score: number
}

export type ErrorBody = {
  code: string
  message: string
  request_id: string
  retryable: boolean
  field?: string | null
}

export type Events = {
  items: Array<backend__campus__contracts__Event>
  total: number
  page: number
  page_size: number
}

export type EvidenceReport = {
  rows: Array<Checked | Skipped>
  questions: Array<backend__schemas__Question>
  disagreements: number
  counts: Counts
  known: number
  total: number
  holdout: number
  reference: boolean
  tools: Record<string, string>
  excluded: Array<Array<JsonValue>>
  dropped: number
  original: number
  extra: number
  relations: Array<Array<string | number>>
  compare: 'exact' | 'lower' | 'round2' | 'float01'
  multiple: boolean
}

export type Example_Output = {
  args: Array<JsonValue>
  expected: JsonValue
  after?: JsonValue
  accepted?: Array<JsonValue>
}

export type Expected = {
  items: Array<RosterEntry>
}

export type ExplainRequest = {
  round_rev: number
  text: string
}

export type Explanation = {
  explanation_id: string
  round_id: string
  rev: number
  text: string
  review_rev: number
  state: 'pending' | 'confirmed' | 'revoked'
}

export type Export = {
  csv: string
}

export type FollowupResult = {
  state: 'replied' | 'confirmed' | 'revoked'
}

export type Grade = {
  book: string
  rev: number
  trusted: boolean
}

export type GradeMessage = {
  decision_id: string
  course_id: string
  assignment_id: string
  item_id: string
  comment: string
  created_at: string
  read: boolean
  final_score: number
  effective: true
}

export type Group = {
  course_id: string
  course_code: string
  title: string
  class_id: string
  class_code: string
  label: string
  term: string
  status: 'active' | 'archived'
  rev: number
}

export type Groups = {
  items: Array<ClassInfo>
}

export type Hint = {
  level: number
  submission_id: string
  text: string
  source: 'rules'
  public_case_id?: string | null
  line?: number | null
}

export type HintRequest = {
  level: number
}

export type Hit = {
  tool: string
  source: '原测' | '教师补测' | '补测' | '静态结构'
  args: Array<JsonValue> | null
  want: string
  got: string
}

export type Identity = {
  user_id: string
  account: string
  display_name: string
  role: 'student' | 'teacher' | 'admin'
  status: 'active' | 'disabled'
  rev: number
  profile: Profile | null
  password_set: boolean
}

export type Import = {
  items: Array<UserCreate>
}

export type Issue = {
  confirm: true
  template: 'A3' | 'A4'
  title: string
  max_attempts?: number
  days?: number
}

export type Issued = {
  assignment_id: string
  class_id: string
  title: string
  due_at: string
  expected: number
  submitted: number
  submissions: number
  required_items: number
  completed: number
  visible_expected: number
  visible_submitted: number
  visible_completed: number
}

export type Item = {
  item_id: string
  code: string
  title: string
  kind: 'original' | 'variant'
  parent_item_id: string | null
  statement: string
  input_rule: string
  starter_code: string
  suite_id: string
  policy_rev: number
  remaining_attempts: number
  hint_limit: number
  ask_enabled: boolean
  public_cases: Array<PublicCase>
}

export type JsonValue = null | boolean | number | string | JsonValue[] | { [key: string]: JsonValue }

export type Learning = {
  round_id: string
  rev: number
  archived: boolean
  old_submission_id: string | null
  new_submission_id: string
  old_suite_id: string | null
  new_suite_id: string
  starter_rev?: string | null
  progress: ProgressState
  challenge: Challenge | null
  attempts: Array<AttemptRecord>
  explanations: Array<Explanation>
  variant_item_id: string | null
  variant_submission_id: string | null
}

export type Leave = {
  rev: number
  confirm: true
  reason: 'school_transfer'
}

export type ListBooks = {
  book?: string | null
  rev?: number | null
}

export type Locate = {
  round_rev: number
  challenge_id: string
  kind: 'locate'
  positions: Array<string>
}

export type Login = {
  account: string
  password: string
}

export type Lookup = {
  confirm: true
  user_id: string
  reason: 'verified_request' | 'academic_review'
  assignment_id?: string | null
}

export type Me = {
  user_id: string
  account: string
  display_name: string
  role: 'student' | 'teacher' | 'admin'
  status: 'active' | 'disabled'
  rev: number
  profile: Profile | null
  password_set: boolean
  teaching_classes: Array<Group>
  permissions: Array<string>
  expires_at: string
  csrf_token: string
}

export type MemberAdd = {
  user_id: string
  kind: 'student' | 'teacher'
}

export type Members = {
  items: Array<Membership>
  conflicting_student_ids: Array<string>
}

export type Membership = {
  membership_id: string
  class_id: string
  user_id: string
  display_name: string
  account: string
  kind: 'student' | 'teacher'
  started_at: string
  ended_at: string | null
}

export type Metric = {
  ms: number
  prompt: number | null
  tokens: number | null
  cached: number | null
}

export type ModelCall = {
  number: number
  stage: 'plan' | 'repair' | 'suggest'
  valid: boolean
  ms: number | null
  prompt: number | null
  tokens: number | null
  notice: string
}
export type Metrics = {
  request_limit: number | null
  recent: ModelCall[]
  attempts: number
  valid_responses: number
  window: 'process'
}

export type Mine = {
  items: Array<MyClass>
  next_cursor?: null
}

export type Move = {
  confirm: true
  membership_id: string
  to_class_id: string
}

export type Moved = {
  previous: Membership
  current: Membership
}

export type MyClass = {
  course_id: string
  course_code: string
  title: string
  class_id: string
  class_code: string
  label: string
  term: string
  status: 'active' | 'archived'
  rev: number
  role?: 'student'
  class_label: string
}

export type MyWork = {
  items: Array<Issued>
}

export type NewClass = {
  course_id: string
  term: string
  class_code: string
  label: string
}

export type OK = {
  ok?: boolean
}

export type Observation = {
  input: Array<number>
  expected: number
  actual: number
  passed: boolean
}

export type OpenQuestion = {
  submission_id: string
  book_id: string
  sid: string
  title: string
  attempt_no: number
  suite_id: string
  source: string
  created_at: string
  text: string
  help_id: string
}

export type Peek = {
  round_rev: number
  challenge_id: string
  kind: 'peek'
}

export type Plan = {
  book: string
  rev: number
  mode?: 'cpu' | 'model'
}

export type PlanRequest = {
  task: Task_Input
  mode?: 'cpu' | 'model'
}

export type PlanResponse = {
  mode: 'cpu' | 'model'
  relations: Array<Array<string | number>>
  compare: 'exact' | 'lower' | 'round2' | 'float01'
  after: boolean
  summary: string
  domain: Array<Record<string, JsonValue>>
  inferred: boolean
  options: Record<string, string>
  selected: Record<string, string>
  manual: Array<string>
  probes: Array<Array<JsonValue>>
  metric: Metric | null
}

export type Practice = {
  item_id: string
  suite_id: string
  frozen?: boolean
}

export type Prediction = {
  round_rev: number
  challenge_id: string
  kind: 'predict'
  pick: number | null
}

export type Profile = {
  department?: string
  major?: string
  grade?: string
  administrative_class?: string
  student_no: string
  enrollment_status: 'active' | 'transferred_out'
}

export type Progress = {
  items: Array<ProgressState>
  next_cursor: string | null
}

export type ProgressState = {
  item_id: string
  round_id: string | null
  submission_id: string | null
  fix: 'not_started' | 'attempted' | 'passed' | 'unavailable' | 'disabled'
  predict_example: 'not_started' | 'attempted' | 'passed' | 'unavailable' | 'disabled'
  variant: 'not_started' | 'attempted' | 'passed' | 'unavailable' | 'disabled'
  recalled: boolean
  explanation_state: 'none' | 'pending' | 'confirmed' | 'revoked'
}

export type PublicCase = {
  case_id: string
  input: Array<number>
  expected: number
}

export type PublicResult = {
  input: Array<number>
  expected: number
  actual: number
  passed: boolean
  case_id: string
}

export type PublicRun = {
  mode: 'public'
  source: string
}

export type Publication = {
  score: number
  comment: string
  at: string
  version: number
}

export type Publish = {
  confirm: boolean
  book: string
  rev: number
  sid: string
  score: number
  comment: string
}

export type Published = {
  course_id: string
  class_id: string
  class_label: string
  assignment_id: string
  title: string
  item_id: string
  code: string
  effective: true
  score: number
  comment: string
  at: string
}

export type QuestionRequest = {
  text: string
}

export type Queue = {
  questions: Array<OpenQuestion>
  explanations: Array<Statement>
}

export type Read = {
  book: string
  rev?: number | null
}

export type Recall = {
  kind: 'recall'
  round_rev: number
  source_round_id: string
}

export type Receipt = {
  decision_id: string
  read: true
}

export type Rejected = {
  ok: false
  trace: Array<Round>
  message: string
}

export type Release = {
  confirm: boolean
  book: string
  rev: number
  ids: Array<string>
}

export type Rename = {
  rev: number
  display_name: string
}

export type Renumber = {
  rev: number
  new_account: string
}

export type Repair = {
  book: string
  rev: number
  sid: string
  token: string
  mode: 'manual' | 'model'
  code?: string | null
}

export type RepairRequest = {
  token: string
  id: string
  mode: 'manual' | 'model'
  code?: string | null
}

export type Reply = {
  confirm: boolean
  submission_id: string
  help_id: string
  text: string
}

export type ReplyMessage = {
  decision_id: string
  course_id: string
  assignment_id: string
  item_id: string
  comment: string
  created_at: string
  read: boolean
  question: string
}

export type Reset = {
  rev: number
  new_password: string
}

export type Review = {
  confirm: boolean
  submission_id: string
  explanation_id: string
  review_rev: number
  action: 'confirm' | 'revoke'
}

export type ReviewConfig = {
  tools: Array<string>
  probes: Array<Array<JsonValue>>
  exclude: Array<Array<JsonValue>>
}

export type RoleChange = {
  rev: number
  role: 'student' | 'teacher' | 'admin'
}

export type Roster = {
  items: Array<Membership>
}

export type RosterEntry = {
  user_id: string
  display_name: string
  account: string
  review_code: string
  originals: number
  submitted_items: number
  enrolled: boolean
}

export type Round = {
  turn: number
  n: number
  valid: number
  issue: Array<Hit> | string
}

export type Save = {
  book: string
  rev: number
  sid: string
  score: number
  comment: string
  confirm?: boolean
}

export type Saved = {
  book: VisibleBook
}

export type Scan = {
  tools: Array<string>
  confirmed: true
  probes?: Array<Array<JsonValue>>
  exclude?: Array<Array<JsonValue>>
  book: string
  rev: number
}

export type ScanRequest = {
  tools: Array<string>
  confirmed: true
  probes?: Array<Array<JsonValue>>
  exclude?: Array<Array<JsonValue>>
  task: Task_Input
  students: Record<string, string>
}

export type ScanResponse = {
  rows: Array<Checked | Skipped>
  questions: Array<backend__schemas__Question>
  disagreements: number
  counts: Counts
  known: number
  total: number
  holdout: number
  reference: boolean
  tools: Record<string, string>
  excluded: Array<Array<JsonValue>>
  dropped: number
  original: number
  extra: number
  relations: Array<Array<string | number>>
  compare: 'exact' | 'lower' | 'round2' | 'float01'
  multiple: boolean
  token: string
}

export type Scanned = {
  book: VisibleBook
  report: ScanResponse
}

export type Skipped = {
  id: string
  status: 'skip'
  hits: Array<Hit>
  note: string
}

export type Statement = {
  submission_id: string
  book_id: string
  sid: string
  title: string
  attempt_no: number
  suite_id: string
  source: string
  created_at: string
  text: string
  explanation_id: string
  old_source: string
  from_starter: boolean
  rev: number
  review_rev: number
  state: 'pending' | 'confirmed' | 'revoked'
}

export type Status = {
  model: TeacherProvider
}

export type StudentEdit = {
  rev: number
  profile: Academics
}

export type SubmissionReview = {
  submission_id: string
  review_code: string
  attempt_no: number
  current_grade: EffectiveGrade | null
  submitted_at: string
  suite_id: string
  status: 'passed' | 'needs_fix' | 'review_required'
  probe_status: 'not_run' | 'conflict' | 'clear'
  probe: Observation | null
}

export type Submit = {
  source: string
  expected_suite_id: string
  expected_policy_rev: number
  parent_round_id?: string | null
}

export type Suggest = {
  book: string
  rev: number
  sid: string
  mode: 'rule' | 'model'
}

export type Suggestion = {
  mode: 'rule' | 'model'
  text: string
  model?: string | null
  metric?: Metric | null
}

export type Supplement = {
  confirm: true
  user_id: string
}

export type Support = {
  hints: Array<Hint>
  requests: Array<backend__student__schemas__Question>
  current: boolean
  open: boolean
}

export type Task_Input = {
  function: string
  title?: string
  prompt: string
  rubric?: string
  tests: Array<backend__schemas__Example>
  confirmed?: Array<backend__schemas__Example>
  reserve?: Array<backend__schemas__Example>
  reference?: string
  compare?: 'exact' | 'lower' | 'round2' | 'float01'
  domain?: Array<Record<string, JsonValue>> | null
}

export type Task_Output = {
  function: string
  title?: string
  prompt: string
  rubric?: string
  tests: Array<Example_Output>
  confirmed?: Array<Example_Output>
  reserve?: Array<Example_Output>
  reference?: string
  compare?: 'exact' | 'lower' | 'round2' | 'float01'
  domain?: Array<Record<string, JsonValue>> | null
}

export type TasksResponse = {
  protocol: 'review-v5'
  model: backend__schemas__ModelStatus
  tasks: Array<Record<string, JsonValue>>
  precise: Array<string>
  need_value: Array<string>
  none: string
}

export type TeacherProvider = {
  name: string
  provider: 'cpu' | 'sglang' | 'cloud'
  configured: boolean
  ok: boolean
  why: string
  attempts: number
  valid_responses: number
  request_limit: number | null
}

export type TrialResult = {
  mode: 'public' | 'custom'
  results: Array<Observation>
  counted: false
}

export type UserCreate = {
  account: string
  display_name: string
  role: 'student' | 'teacher' | 'admin'
  profile?: Academics | null
  initial_password?: string | null
}

export type UserPage = {
  items: Array<Identity>
  total: number
  page: number
  page_size: number
}

export type Verified = {
  ok: true
  trace: Array<Round>
  message: string
  code: string
  reason: string
  diff: string
}

export type VisibleBook = {
  id: string
  practice?: Practice | null
  rev: number
  course: string
  task: Task_Output
  students: Record<string, string>
  source: string
  created: string
  auto: Record<string, Auto>
  marks: Record<string, Draft>
  published: Record<string, Publication>
  versions?: Record<string, number>
  history: Array<backend__books__contracts__Event>
  report: EvidenceReport | null
  reviewConfig?: ReviewConfig | null
  run: number
  reviews: Record<string, SubmissionReview>
}

export type Withdraw = {
  confirm: boolean
  book: string
  rev: number
  sid: string
}

export type backend__books__contracts__Event = {
  at: string
  kind: string
  who: string
  score?: number | null
  version?: number | null
}

export type backend__campus__contracts__Empty = Record<string, never>

export type backend__campus__contracts__Event = {
  event_id: string
  actor_id: string | null
  action: string
  target_id: string
  occurred_at: string
  outcome: 'ok' | 'denied'
  reason_code: string | null
}

export type backend__campus__contracts__ModelStatus = {
  mode: 'rules' | 'local' | 'cloud'
  name: string
  configured: boolean
  state: 'not_configured' | 'unverified' | 'available' | 'degraded'
  fallback: 'rules'
}

export type backend__schemas__Example = {
  args: Array<JsonValue>
  expected: JsonValue
  after?: JsonValue
  accepted?: Array<JsonValue>
}

export type backend__schemas__ModelStatus = {
  provider: 'cpu' | 'sglang' | 'cloud'
  ok: boolean
  name: string
  why: string
}

export type backend__schemas__Question = {
  args: Array<JsonValue>
  distribution: Array<[string, number]>
  split: number
}

export type backend__student__schemas__Empty = Record<string, never>

export type backend__student__schemas__Example = {
  kind: 'example'
  round_rev: number
  input: Array<number>
}

export type backend__student__schemas__Question = {
  text: string
  help_id: string
  submission_id: string
  created_at: string
  state: 'open' | 'replied' | 'superseded'
  reply?: string | null
  replied_at?: string | null
}

// Path and query parameters exclude headers supplied by api.ts.
export interface Operations {
  'POST /api/auth/login': { body: Login; response: Me }
  'GET /api/auth/me': { response: Me }
  'POST /api/auth/logout': { body: backend__campus__contracts__Empty; response: OK }
  'POST /api/auth/change-password': { body: ChangePassword; response: OK }
  'GET /api/admin/users': { params: { q?: string; role?: 'student' | 'teacher' | 'admin' | null; status?: 'active' | 'disabled' | null; class_id?: string | null; available_for?: string | null; enrollment_status?: 'active' | 'transferred_out' | null; page?: number; page_size?: number }; response: UserPage }
  'POST /api/admin/users': { body: UserCreate; response: Identity }
  'GET /api/admin/users/{uid}': { params: { uid: string }; response: Identity }
  'PATCH /api/admin/users/{uid}': { params: { uid: string }; body: Rename; response: Identity }
  'PATCH /api/admin/users/{uid}/status': { params: { uid: string }; body: ChangeStatus; response: Identity }
  'POST /api/admin/users/{uid}/reset-password': { params: { uid: string }; body: Reset; response: Identity }
  'PATCH /api/admin/users/{uid}/role': { params: { uid: string }; body: RoleChange; response: Identity }
  'POST /api/admin/users/import': { body: Import; response: Created }
  'GET /api/admin/courses': { response: Courses }
  'GET /api/admin/classes': { params: { course_id?: string | null }; response: Groups }
  'POST /api/admin/classes': { body: NewClass; response: ClassInfo }
  'PATCH /api/admin/classes/{kid}': { params: { kid: string }; body: EditClass; response: ClassInfo }
  'GET /api/admin/classes/{kid}/members': { params: { kid: string }; response: Members }
  'POST /api/admin/classes/{kid}/members': { params: { kid: string }; body: MemberAdd; response: Membership }
  'PATCH /api/admin/memberships/{mid}': { params: { mid: string }; body: Confirm; response: Membership }
  'POST /api/admin/class-transfers': { body: Move; response: Moved }
  'POST /api/admin/students/{uid}/renumber': { params: { uid: string }; body: Renumber; response: Identity }
  'PATCH /api/admin/students/{uid}/academic-profile': { params: { uid: string }; body: StudentEdit; response: Identity }
  'POST /api/admin/students/{uid}/transfer-out': { params: { uid: string }; body: Leave; response: Identity }
  'POST /api/admin/archive-lookups': { body: Lookup; response: Archive }
  'GET /api/admin/model/status': { response: backend__campus__contracts__ModelStatus }
  'GET /api/admin/model/metrics': { response: Metrics }
  'GET /api/admin/audit-logs': { params: { action?: string; actor_id?: string | null; target_id?: string | null; outcome?: 'ok' | 'denied' | null; page?: number; page_size?: number }; response: Events }
  'GET /api/admin/audit-logs/{eid}': { params: { eid: string }; response: backend__campus__contracts__Event }
  'GET /api/v1/courses': { response: Mine }
  'GET /api/v1/courses/{course_id}/assignments': { params: { course_id: string; class_id: string }; response: ClassCards }
  'GET /api/v1/me/archive': { response: Archive }
  'GET /api/teacher/classes/{kid}/members': { params: { kid: string }; response: Roster }
  'GET /api/teacher/classes/{kid}/assignments': { params: { kid: string }; response: MyWork }
  'POST /api/teacher/classes/{kid}/assignments': { params: { kid: string }; body: Issue; response: Issued }
  'POST /api/teacher/assignments/{aid}/supplement': { params: { aid: string }; body: Supplement; response: Issued }
  'GET /api/teacher/assignments/{aid}/roster': { params: { aid: string }; response: Expected }
  'POST /api/book/list': { body: ListBooks; response: Catalogue }
  'POST /api/book/get': { body: Read; response: VisibleBook }
  'POST /api/book/save': { body: Save; response: Saved }
  'POST /api/book/publish': { body: Publish; response: Saved }
  'POST /api/book/release': { body: Release; response: Saved }
  'POST /api/book/withdraw': { body: Withdraw; response: Saved }
  'POST /api/book/csv': { body: Read; response: Export }
  'GET /api/teacher/follow-up': { params: { class_id: string }; response: Queue }
  'POST /api/teacher/reply': { body: Reply; response: FollowupResult }
  'POST /api/teacher/review-explanation': { body: Review; response: FollowupResult }
  'GET /api/teacher/status': { response: Status }
  'GET /api/tasks': { response: TasksResponse }
  'POST /api/new/plan': { body: PlanRequest; response: PlanResponse }
  'POST /api/new/scan': { body: ScanRequest; response: ScanResponse }
  'POST /api/new/repair': { body: RepairRequest; response: Verified | Rejected }
  'POST /api/book/grade': { body: Grade; response: Saved }
  'POST /api/book/plan': { body: Plan; response: PlanResponse }
  'POST /api/book/scan': { body: Scan; response: Scanned }
  'POST /api/book/repair': { body: Repair; response: Verified | Rejected }
  'POST /api/book/suggest': { body: Suggest; response: Suggestion }
  'GET /api/v1/me/inbox': { response: CampusInbox }
  'POST /api/v1/me/inbox/{decision_id}/read': { params: { decision_id: string }; body: backend__student__schemas__Empty; response: Receipt }
  'GET /api/v1/assignments/{assignment_id}': { params: { assignment_id: string }; response: Assignment }
  'POST /api/v1/items/{item_id}/runs': { params: { item_id: string }; body: PublicRun | CustomRun; response: TrialResult }
  'POST /api/v1/items/{item_id}/submissions': { params: { item_id: string }; body: Submit; response: CampusSubmission }
  'GET /api/v1/items/{item_id}/submissions': { params: { item_id: string; cursor?: string | null; limit?: number }; response: CampusPage }
  'GET /api/v1/submissions/{submission_id}': { params: { submission_id: string }; response: CampusSubmission }
  'GET /api/v1/submissions/{submission_id}/support': { params: { submission_id: string }; response: Support }
  'POST /api/v1/submissions/{submission_id}/hints': { params: { submission_id: string }; body: HintRequest; response: Hint }
  'POST /api/v1/submissions/{submission_id}/help-requests': { params: { submission_id: string }; body: QuestionRequest; response: backend__student__schemas__Question }
  'GET /api/v1/assignments/{assignment_id}/progress': { params: { assignment_id: string }; response: Progress }
  'GET /api/v1/learning-rounds/{round_id}': { params: { round_id: string }; response: Learning }
  'POST /api/v1/learning-rounds/{round_id}/attempts': { params: { round_id: string }; body: Prediction | Locate | Peek | backend__student__schemas__Example | Recall; response: AttemptReceipt }
  'POST /api/v1/learning-rounds/{round_id}/explanations': { params: { round_id: string }; body: ExplainRequest; response: Explanation }
}
