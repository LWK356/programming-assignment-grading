import { useState } from "react"
import { createRoot } from "react-dom/client"
import { student, teacher } from "./examples"
import "./style.css"

function CodeLine({ line }: { line: string }) {
  const parts = line.split(/(\b(?:def|return|if|for|in|count_pass|bins_now|\d+)\b)/)
  return <div>{parts.map((part, i) => {
    if (i % 2 === 0) return part
    const kind = /^\d/.test(part) ? "number" : part.includes("_") ? "fn" : "keyword"
    return <span className={kind} key={i}>{part}</span>
  })}</div>
}

function App() {
  const [review, setReview] = useState(false)
  const [index, setIndex] = useState(1)
  const task = review ? teacher : student
  const result = task.cases[index]
  const passed = result.expected === result.actual

  function switchRole(next: boolean) {
    if (review === next) return
    setReview(next)
    setIndex(next ? 2 : 1)
  }

  return <>
    <header><div className="frame bar">
      <div className="brand">
        <svg viewBox="0 0 40 34" width="38" aria-hidden="true">
          <path fill="#346cfa" d="M1 2 Q12 2 20 9 V33 Q10 27 1 28Z"/>
          <path fill="#1645e2" d="M39 2 Q28 2 20 9 V33 Q30 27 39 28Z"/>
          <path fill="#729eff" d="M20 9 Q28 2 39 2 L20 23Z"/>
        </svg>EduGrade
      </div>
      <nav aria-label="切换示例">
        <button aria-pressed={!review} onClick={() => switchRole(false)}>学生作业</button>
        <button aria-pressed={review} onClick={() => switchRole(true)}>教师质检</button>
      </nav>
      <span className="local">本地预览</span>
    </div></header>
    <main className="frame">
      <p className="crumb">Python 程序设计　/　{review ? "新题质检" : "条件与循环"}</p>
      <h1><span>{review ? "示例题" : "Q01"}</span>{task.title}</h1>
      <div className="workspace">
        <section className="problem">
          <h2>题目描述</h2>
          <p>{task.statement}</p>
          <h3>输入范围</h3>
          <p>{review ? "n 为非负整数，k 为正整数。" : "每项成绩为 0 到 100 的整数，允许空列表。"}</p>
          <h3>{review ? "原测与补测" : "公开样例"}</h3>
          <div className="samples">
            {task.cases.map((entry, i) =>
              <button key={i} aria-pressed={index === i} onClick={() => setIndex(i)}>
                <span>{review && i === 2 ? "补测" : "0" + (i + 1)}</span>
                <code>{entry.input}</code>
                <span aria-hidden="true">›</span>
              </button>)}
          </div>
        </section>
        <section className="editor">
          <h2><span className="brackets">&lt;/&gt;</span> {review ? "提交 A" : "main.py"}<small>Python 3</small></h2>
          <pre>{task.source.map((line, i) => <CodeLine key={i} line={line}/>)}</pre>
          <div className="foot">只读示例</div>
        </section>
        <section className="results" aria-live="polite">
          <h2>{review ? "复查示例" : "试跑示例"}</h2>
          <strong className={passed ? "pass" : "fail"}>{passed ? "✓　结果一致" : "！　结果不一致"}</strong>
          <dl>
            <dt>输入</dt><dd>{result.input}</dd>
            <dt>期望输出</dt><dd>{result.expected}</dd>
            <dt>实际输出</dt><dd className={passed ? "ok" : "wrong"}>{result.actual}</dd>
          </dl>
          <p>{passed ? "当前样例的输出符合题目要求。" : review
            ? "两个箱子只能装下 4 件物品。剩下的 1 件还需要一个箱子。"
            : "试着只看 60 分这一项。它算及格吗？"}</p>
        </section>
      </div>
      <p className="notice">切换样例可对比预设结果。当前未连接后端，不执行代码，也不记录成绩。</p>
    </main>
  </>
}

createRoot(document.getElementById("root")!).render(<App />)
