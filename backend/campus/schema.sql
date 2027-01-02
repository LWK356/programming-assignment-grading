-- 专用账号联调库。登录、教学和审计在同一个事务域内。仅供虚构数据。
CREATE TABLE IF NOT EXISTS campus_meta (
    id INTEGER PRIMARY KEY CHECK(id=1),
    schema_version INTEGER NOT NULL CHECK(schema_version=1),
    scope TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS roles (
    role TEXT PRIMARY KEY CHECK(role IN ('admin','teacher','student')),
    label TEXT NOT NULL UNIQUE
);
INSERT OR IGNORE INTO roles VALUES ('admin','管理员'),('teacher','教师'),('student','学生');
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    account TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL REFERENCES roles(role),
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','disabled')),
    password_hash TEXT,
    privileged INTEGER NOT NULL DEFAULT 0 CHECK(privileged IN (0,1)),
    rev INTEGER NOT NULL DEFAULT 1 CHECK(rev>0),
    CHECK(privileged=0 OR role='admin')
);
-- 账号变更后旧学号仅保留归属，不能被其他人认领或继续登录。
CREATE TABLE IF NOT EXISTS account_history (
    account TEXT PRIMARY KEY COLLATE NOCASE,
    user_id TEXT NOT NULL REFERENCES users(user_id)
);
CREATE TABLE IF NOT EXISTS student_profiles (
    user_id TEXT PRIMARY KEY REFERENCES users(user_id),
    department TEXT NOT NULL DEFAULT '',
    major TEXT NOT NULL DEFAULT '',
    grade TEXT NOT NULL DEFAULT '',
    administrative_class TEXT NOT NULL DEFAULT '',
    enrollment_status TEXT NOT NULL DEFAULT 'active' CHECK(enrollment_status IN ('active','transferred_out')),
    left_at TEXT
);
-- 学生业务使用的外键 owner 仍在，身份凭据仅存于 sessions。
CREATE TABLE IF NOT EXISTS students (owner TEXT PRIMARY KEY REFERENCES users(user_id));
CREATE TABLE IF NOT EXISTS sessions (
    digest TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(user_id),
    expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS session_owner ON sessions(user_id);
CREATE TABLE IF NOT EXISTS courses (
    course_id TEXT PRIMARY KEY,
    course_code TEXT NOT NULL UNIQUE COLLATE NOCASE,
    title TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS teaching_classes (
    class_id TEXT PRIMARY KEY,
    course_id TEXT NOT NULL REFERENCES courses(course_id),
    term TEXT NOT NULL,
    class_code TEXT NOT NULL COLLATE NOCASE,
    label TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','archived')),
    rev INTEGER NOT NULL DEFAULT 1,
    UNIQUE(course_id,term,class_code)
);
CREATE TABLE IF NOT EXISTS class_memberships (
    membership_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(user_id),
    class_id TEXT NOT NULL REFERENCES teaching_classes(class_id),
    kind TEXT NOT NULL CHECK(kind IN ('student','teacher')),
    started_at TEXT NOT NULL,
    ended_at TEXT,
    CHECK(ended_at IS NULL OR ended_at>=started_at)
);
CREATE UNIQUE INDEX IF NOT EXISTS active_member ON class_memberships(user_id,class_id)
    WHERE ended_at IS NULL;
CREATE INDEX IF NOT EXISTS class_members ON class_memberships(class_id,kind,ended_at);
CREATE TABLE IF NOT EXISTS audit_logs (
    event_id TEXT PRIMARY KEY,
    actor_id TEXT REFERENCES users(user_id),
    action TEXT NOT NULL,
    target_id TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK(outcome IN ('ok','denied')),
    reason_code TEXT
);
CREATE INDEX IF NOT EXISTS audit_target ON audit_logs(target_id,occurred_at);
CREATE TABLE IF NOT EXISTS academic_changes (
    change_id TEXT PRIMARY KEY REFERENCES audit_logs(event_id),
    user_id TEXT NOT NULL REFERENCES users(user_id),
    previous TEXT NOT NULL,
    current TEXT NOT NULL
);
-- 复用学生服务的 policies、suites、submissions，扩展一次布置与题库的映射。
CREATE TABLE IF NOT EXISTS class_assignments (
    assignment_id TEXT PRIMARY KEY REFERENCES policies(assignment_id),
    class_id TEXT NOT NULL REFERENCES teaching_classes(class_id),
    title TEXT NOT NULL,
    template TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS class_work ON class_assignments(class_id);
CREATE TABLE IF NOT EXISTS assignment_items (
    item_id TEXT PRIMARY KEY REFERENCES suites(item_id),
    assignment_id TEXT NOT NULL REFERENCES class_assignments(assignment_id),
    exercise_key TEXT NOT NULL,
    UNIQUE(assignment_id,exercise_key)
);
CREATE TABLE IF NOT EXISTS assignment_roster (
    assignment_id TEXT NOT NULL REFERENCES class_assignments(assignment_id),
    user_id TEXT NOT NULL REFERENCES users(user_id),
    membership_id TEXT NOT NULL REFERENCES class_memberships(membership_id),
    review_code TEXT NOT NULL,
    assigned_at TEXT NOT NULL,
    PRIMARY KEY(assignment_id,user_id),
    UNIQUE(assignment_id,review_code)
);
CREATE TRIGGER IF NOT EXISTS require_roster_member BEFORE INSERT ON assignment_roster
WHEN NOT EXISTS (
    SELECT 1 FROM class_memberships m JOIN class_assignments a ON m.class_id=a.class_id
    WHERE a.assignment_id=NEW.assignment_id AND m.membership_id=NEW.membership_id
    AND m.user_id=NEW.user_id AND m.kind='student' AND m.ended_at IS NULL
)
BEGIN SELECT RAISE(ABORT,'roster mismatch'); END;
CREATE TABLE IF NOT EXISTS books (id TEXT PRIMARY KEY, rev INTEGER NOT NULL, body TEXT NOT NULL);
