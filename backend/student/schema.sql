-- 只在第一次使用学生练习时初始化。记录归属由会话确定。
CREATE TABLE IF NOT EXISTS students (
    owner TEXT PRIMARY KEY,
    cookie_hash TEXT UNIQUE NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS policies (
    assignment_id TEXT PRIMARY KEY,
    opens_at TEXT NOT NULL,
    due_at TEXT NOT NULL CHECK(due_at > opens_at),
    max_attempts INTEGER NOT NULL CHECK(max_attempts > 0),
    rev INTEGER NOT NULL CHECK(rev > 0)
);
CREATE TABLE IF NOT EXISTS suites (
    item_id TEXT PRIMARY KEY,
    suite_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS submissions (
    submission_id TEXT PRIMARY KEY,
    owner TEXT NOT NULL REFERENCES students(owner),
    item_id TEXT NOT NULL REFERENCES suites(item_id),
    attempt_no INTEGER NOT NULL,
    suite_id TEXT NOT NULL,
    policy_rev INTEGER NOT NULL,
    submitted_at TEXT NOT NULL,
    source TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('passed', 'review_required', 'needs_fix')),
    summary TEXT NOT NULL,
    public_results TEXT NOT NULL,
    private_evidence TEXT NOT NULL,
    parent_round_id TEXT REFERENCES learning_rounds(round_id),
    UNIQUE(owner, item_id, attempt_no)
);
CREATE INDEX IF NOT EXISTS variants ON submissions(parent_round_id, attempt_no);
CREATE TABLE IF NOT EXISTS decisions (
    decision_id TEXT PRIMARY KEY,
    submission_id TEXT NOT NULL REFERENCES submissions(submission_id),
    action TEXT NOT NULL CHECK(action IN ('publish', 'return')),
    final_score INTEGER,
    comment TEXT NOT NULL CHECK(length(comment) BETWEEN 1 AND 200),
    line INTEGER,
    created_at TEXT NOT NULL,
    CHECK((action = 'publish' AND final_score IS NOT NULL AND final_score BETWEEN 0 AND 100)
       OR (action = 'return' AND final_score IS NULL))
);
CREATE TABLE IF NOT EXISTS learning_rounds (
    round_id TEXT PRIMARY KEY,
    old_id TEXT REFERENCES submissions(submission_id),
    old_source TEXT NOT NULL,
    new_id TEXT UNIQUE NOT NULL REFERENCES submissions(submission_id),
    rev INTEGER NOT NULL,
    challenge TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attempts (
    attempt_id TEXT PRIMARY KEY,
    round_id TEXT NOT NULL REFERENCES learning_rounds(round_id),
    seq INTEGER NOT NULL,
    record TEXT NOT NULL,
    prompt TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(round_id, seq)
);
CREATE TABLE IF NOT EXISTS explanations (
    explanation_id TEXT PRIMARY KEY,
    round_id TEXT NOT NULL REFERENCES learning_rounds(round_id),
    rev INTEGER NOT NULL,
    text TEXT NOT NULL CHECK(length(text) BETWEEN 1 AND 120),
    state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending','confirmed','revoked')),
    review_rev INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE(round_id, rev)
);
CREATE TABLE IF NOT EXISTS receipts (
    owner TEXT NOT NULL REFERENCES students(owner),
    action_key TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    response TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (owner, action_key)
);
