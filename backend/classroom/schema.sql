-- 只有显式开启联调课堂才建这些表。既有的 teacher.sqlite3 和 student.sqlite3 保持独立。
-- 浏览器按主机共享 Cookie。用库内稳定标记区分同一浏览器打开的其他课堂。
CREATE TABLE IF NOT EXISTS room_identity (
    id INTEGER PRIMARY KEY CHECK(id = 1),
    scope TEXT NOT NULL
);
INSERT OR IGNORE INTO room_identity VALUES(1, lower(hex(randomblob(12))));

CREATE TABLE IF NOT EXISTS room_members (
    member_no INTEGER PRIMARY KEY,
    course_id TEXT NOT NULL,
    owner TEXT NOT NULL REFERENCES students(owner),
    UNIQUE(course_id, owner)
);
CREATE TABLE IF NOT EXISTS room_books (
    book_id TEXT PRIMARY KEY REFERENCES books(id),
    course_id TEXT NOT NULL,
    assignment_id TEXT NOT NULL,
    item_id TEXT NOT NULL REFERENCES suites(item_id),
    suite_id TEXT NOT NULL,
    volume INTEGER NOT NULL CHECK(volume > 0),
    UNIQUE(course_id, assignment_id, item_id, suite_id, volume)
);
-- 只允许一份原稿对应一个批改位置，导入的同名作业或同名编号不产生关联。
CREATE TABLE IF NOT EXISTS room_entries (
    submission_id TEXT PRIMARY KEY REFERENCES submissions(submission_id),
    book_id TEXT NOT NULL REFERENCES room_books(book_id),
    sid TEXT NOT NULL,
    UNIQUE(book_id, sid)
);

-- 以下只是查询，不复制发布数据。教师撤回就没有对应行，草稿、查询码和源码均不投影。
CREATE VIEW IF NOT EXISTS room_visible AS
SELECT s.owner, s.item_id, s.submission_id, s.attempt_no, s.suite_id,
       r.course_id, r.assignment_id, e.sid,
       json_extract(p.value, '$.score') AS final_score,
       json_extract(p.value, '$.comment') AS comment,
       json_extract(p.value, '$.at') AS created_at,
       json_extract(p.value, '$.version') AS version,
       'D' || s.submission_id || '-' || json_extract(p.value, '$.version') AS decision_id
  FROM submissions s
  JOIN room_entries e ON e.submission_id = s.submission_id
  JOIN room_books r ON r.book_id = e.book_id AND r.item_id = s.item_id AND r.suite_id = s.suite_id
  JOIN books b ON b.id = r.book_id
  JOIN json_each(b.body, '$.published') p ON p.key = e.sid;

CREATE TABLE IF NOT EXISTS room_reads (
    owner TEXT NOT NULL REFERENCES students(owner),
    decision_id TEXT NOT NULL,
    read_at TEXT NOT NULL,
    PRIMARY KEY(owner, decision_id)
);

CREATE TABLE IF NOT EXISTS room_hints (
    submission_id TEXT NOT NULL REFERENCES room_entries(submission_id),
    level INTEGER NOT NULL CHECK(level IN (1,2,3)),
    hint TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(submission_id, level)
);
CREATE TABLE IF NOT EXISTS room_questions (
    help_id TEXT PRIMARY KEY,
    submission_id TEXT NOT NULL REFERENCES room_entries(submission_id),
    text TEXT NOT NULL CHECK(length(text) BETWEEN 1 AND 120),
    created_at TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('open','replied','superseded')),
    reply TEXT,
    replied_at TEXT,
    CHECK((state='replied' AND reply IS NOT NULL AND length(reply) BETWEEN 1 AND 500 AND replied_at IS NOT NULL)
       OR (state!='replied' AND reply IS NULL AND replied_at IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS room_one_open ON room_questions(submission_id) WHERE state='open';
CREATE INDEX IF NOT EXISTS room_questions_submission ON room_questions(submission_id);
CREATE TABLE IF NOT EXISTS room_reviews (
    explanation_id TEXT NOT NULL REFERENCES explanations(explanation_id),
    review_rev INTEGER NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('confirmed', 'revoked')),
    created_at TEXT NOT NULL,
    PRIMARY KEY(explanation_id, review_rev)
);
CREATE VIEW IF NOT EXISTS room_answers AS
SELECT s.owner, s.item_id, s.submission_id, s.attempt_no, s.suite_id,
       r.course_id, r.assignment_id, e.sid, q.help_id AS decision_id, q.text AS question,
       q.reply AS comment, q.replied_at AS created_at
  FROM room_questions q JOIN submissions s ON q.submission_id=s.submission_id
  JOIN room_entries e ON e.submission_id=s.submission_id
  JOIN room_books r ON r.book_id=e.book_id AND r.item_id=s.item_id AND r.suite_id=s.suite_id
 WHERE q.state='replied';
