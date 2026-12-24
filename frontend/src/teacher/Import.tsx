import { useState } from 'react'
import { Code, Dialog, ErrorNotice, FileButton, Icon } from './ui'
import { loadWork, parse, parsePackage, readFiles, testInputs, validate, validateRoster, type Draft } from './input'
import { blank, demo } from './sample'
import type { Mode } from './types'

function Papers() {
  return <svg aria-hidden="true" viewBox="0 0 160 98" width="148" height="90" fill="none">
    <ellipse cx="79" cy="88" rx="66" ry="6" fill="#e4ebfa"/>
    <path d="M22 36q-1-6 5-6h27l7 7h66q7 0 6 7l-6 38H28Z" fill="#96b4fa"/>
    <g transform="rotate(-10 76 53)"><rect x="43" y="12" width="59" height="66" rx="5" fill="white" stroke="#80a3f8" strokeWidth="2"/>
    <path d="M52 23h26M52 30h34M52 37h31" stroke="#a4bffe" strokeWidth="3" strokeLinecap="round"/></g>
    <g transform="rotate(9 95 44)"><path d="M77 7h25l14 14v46H72V12q0-5 5-5Z" fill="#fff" stroke="#4880fc" strokeWidth="2"/>
    <path d="M102 8v13h13" fill="#ccddff" stroke="#4880fc" strokeWidth="2"/>
    <path d="m86 30-5 5 5 5m14-10 5 5-5 5m-5-13-5 16" stroke="#245ce2" strokeWidth="2.5" strokeLinecap="round"/></g>
    <path d="M23 51q0-4 5-4h34l7 7h63q5 0 4 5l-6 24q-1 5-7 5H34q-5 0-6-5Z" fill="#3973ee"/>
    <path d="M65 67h29" stroke="#99c2ff" strokeWidth="4" strokeLinecap="round"/>
  </svg>
}

type Props = {
  draft: Draft; setDraft: (value: Draft) => void
  mode: Mode; setMode: (mode: Mode) => void; model: boolean
  analyze: () => void; error: string; busy: boolean
}
export function Import({ draft: d, setDraft, mode, setMode, model, analyze, error, busy }: Props) {
  const [selected, select] = useState('')
  const [dialog, open] = useState<'paste' | 'add' | 'edit' | 'reference' | 'extra' | 'json' | ''>('')
  const [value, type] = useState('')
  const [originalId, setOriginalId] = useState('')
  const [id, setId] = useState('')
  const [issue, report] = useState('')
  const [reading, setReading] = useState(false)
  const [dragging, drag] = useState(false)
  const ids = Object.keys(d.students)
  const current = ids.includes(selected) ? selected : ids[0]
  const dirty = ids.length || d.tests.length || d.function || d.title || d.reference || d.prompt || d.rubric
  const patch = (data: Partial<Draft>) => { report(''); setDraft({ ...d, ...data }) }
  const change = (next: Draft) => {
    if (dirty && !confirm('替换当前题目、测试和提交？当前编辑内容将丢失。')) return false
    report(''); select(''); setDraft(next)
    return true
  }
  const close = () => { open(''); report('') }
  const edit = (kind: typeof dialog, text = '', name = '') => {
    setOriginalId(kind === 'edit' ? name : '')
    report(''); type(text); setId(name); open(kind)
  }
  const read = async (files: File[], ext: string, apply: (text: string[]) => void) => {
    if (reading || busy) return
    setReading(true)
    try { apply(await readFiles(files, ext)) }
    catch (e) { report((e as Error).message) }
    finally { setReading(false) }
  }
  const roster = (files: File[]) => read(files, '.py', texts => {
    const names = files.map(f => f.name.slice(0, -3))
    validate(new Set(names).size === names.length, '文件名重复，请先给每份提交分配不同编号。')
    const next = Object.fromEntries(names.map((n, i) => [n, texts[i]]))
    validateRoster(next)
    if (ids.length && !confirm('用新选择的 ' + files.length + ' 份提交替换当前名单？')) return
    select(''); patch({ students: next })
  })
  const save = () => {
    try {
      if (dialog === 'paste') {
        if (!change(parsePackage(value))) return
      } else if (dialog === 'reference') patch({ reference: value })
      else if (dialog === 'extra') {
        const { domain, confirmed, reserve, compare } = loadWork(parse(value, '检查约束'))
        patch({ domain, confirmed, reserve, compare })
      }
      else if (dialog === 'json') patch({ tests: testInputs(parse(value, '测试用例')) })
      else {
        const name = dialog === 'edit' ? originalId : id
        if (dialog === 'edit') validate(Object.hasOwn(d.students, name), '该提交已不在名单中，请关闭后重新选择。')
        else validate(!Object.hasOwn(d.students, name), '编号重复，请换一个编号。')
        const students = { ...d.students, [name]: value }
        validateRoster(students)
        patch({ students }); select(name)
      }
      close()
    } catch (e) { report((e as Error).message) }
  }
  const titles = { extra: '输入范围与教师用例', paste: '粘贴题包 JSON', add: '添加学生提交', edit: '编辑学生提交', reference: '参考答案', json: '批量编辑测试用例' }
  return <>
    <ErrorNotice error={!dialog ? issue || error : ''}/>
    <div inert={reading} className="stack">
      <div className="work-grid import-grid">
        <section className="sheet">
          <div className="sheet-heading">
            <h2><Icon name="document" size={21}/>作业内容</h2>
            <div className="row">
              <button className="plain" onClick={() => edit('paste')}>粘贴 JSON</button>
              <FileButton className="small" accept=".json" onRead={f => read(f, '.json', ([s]) => change(parsePackage(s)))}>导入题包</FileButton>
            </div>
          </div>
          <div className="pad stack">
            <div className="pair">
              <label>题目名称<input value={d.title} onChange={e => patch({ title: e.target.value })} placeholder="例如，图书逾期判断"/></label>
              <label>Python 函数名 <em>*</em><input className="mono" value={d.function} spellCheck={false} onChange={e => patch({ function: e.target.value.trim() })} placeholder="is_overdue"/></label>
            </div>
            {(['prompt', 'rubric'] as const).map(key => <div key={key}>
              <div className="row between field-head">
                <label htmlFor={key}>{key === 'prompt' ? <>题目描述 <em>*</em></> : '评分要求'}</label>
                <FileButton accept=".txt" onRead={f => read(f, '.txt', ([s]) => patch({ [key]: s }))}>导入文本</FileButton>
              </div>
              <textarea id={key} rows={key === 'prompt' ? 3 : 2} value={d[key]} onChange={e => patch({ [key]: e.target.value })}
                placeholder={key === 'prompt' ? '说明函数的输入、输出和边界条件' : '例如，必须返回布尔值'}/>
            </div>)}
            <div>
              <div className="row between field-head">
                <h3>原始测试 <em>*</em> <span className="count">{d.tests.length}</span></h3>
                <div className="row">
                  <FileButton accept=".json" onRead={f => read(f, '.json', ([s]) => patch({ tests: testInputs(parse(s, '测试用例')) }))}>导入用例</FileButton>
                  <button className="link" onClick={() => edit('json', JSON.stringify(d.tests.map(t => {
                    try { return { ...t.other, args: JSON.parse(t.args), expected: JSON.parse(t.expected) } }
                    catch { return { ...t.other, args: t.args, expected: t.expected } }
                  }), null, 2))}>JSON</button>
                </div>
              </div>
              {!d.tests.length && <p className="hint">例如输入 [14]，期望 false，表示借阅 14 天不逾期。</p>}
              {d.tests.length > 0 && <div className="test-list">
                <div className="test-row muted"><span>#</span><span>输入参数数组</span><span>期望输出</span></div>
                {d.tests.map((test, i) => <div key={i} className="test-row">
                  <span>{i + 1}</span>
                  {(['args', 'expected'] as const).map(k => <input key={k} className="mono" aria-label={'用例 ' + (i+1) + (k === 'args' ? ' 输入' : ' 期望输出')}
                    value={test[k]} placeholder={k === 'args' ? '[3]' : 'false'} onChange={e => patch({
                      tests: d.tests.map((t,j) => j === i ? { ...t, [k]: e.target.value } : t),
                    })}/>)}
                  <button className="icon" aria-label={'删除用例 ' + (i + 1)} onClick={() => patch({ tests: d.tests.filter((_,j) => j !== i) })}><Icon name="trash" size={16}/></button>
                </div>)}
              </div>}
              <button className="add-test" disabled={d.tests.length >= 2000} onClick={() => patch({ tests: [...d.tests, { args: '', expected: '' }] })}><Icon name="plus"/>添加测试用例</button>
            </div>
            <div className="row between top-line">
              <h3>参考答案 <small>{d.reference.trim() ? '已提供' : '选填'}</small></h3>
              <div className="row">
                <FileButton accept=".py" onRead={f => read(f, '.py', ([s]) => patch({ reference: s }))}>导入 .py</FileButton>
                <button className="small" onClick={() => edit('reference', d.reference)}>{d.reference.trim() ? '查看 / 编辑' : '手动填写'}</button>
              </div>
            </div>
            <div className="row between">
              <span className="hint">{d.domain ? '已指定范围' : '自动推断范围'}，教师补测 {d.confirmed?.length ?? 0} 组，留出 {d.reserve?.length ?? 0} 组</span>
              <button className="link" onClick={() => edit('extra', JSON.stringify({ domain:d.domain, confirmed:d.confirmed ?? [], reserve:d.reserve ?? [], compare:d.compare ?? 'exact' }, null, 2))}>高级设置</button>
            </div>
          </div>
        </section>
        <div className="stack right-col">
          <section className="sheet roster">
            <div className="sheet-heading">
              <h2><Icon name="people" size={22}/>学生提交 <span className="count">{ids.length}</span></h2>
              <button className="link" onClick={() => edit('add')}><Icon name="plus" size={16}/>粘贴代码</button>
            </div>
            <div className="pad stack">
              {!ids.length ? <div className={'drop' + (dragging ? ' drag' : '')}
                onDragOver={e => { e.preventDefault(); drag(true) }} onDragLeave={() => drag(false)}
                onDrop={e => { e.preventDefault(); drag(false); roster(Array.from(e.dataTransfer.files)) }}>
                <Papers/>
                <h3>将学生的 .py 文件拖到这里</h3>
                <p>文件名作为提交编号，首尾不能有空白，单次最多 200 份</p>
                <FileButton className="outline" accept=".py" multiple onRead={roster}>批量选择文件</FileButton>
              </div> : <>
                <div className="row between"><strong>按编号预览</strong>
                  <FileButton accept=".py" multiple onRead={roster}>重新批量导入</FileButton>
                </div>
                <div className="tabs ids">{ids.map(n => <button key={n} aria-pressed={current === n} onClick={() => select(n)}>{n}</button>)}</div>
                <Code label={current + '.py'} source={d.students[current]}/>
                <div className="row between">
                  <button className="plain" onClick={() => edit('edit', d.students[current], current)}>编辑这份代码</button>
                  <button className="plain" onClick={() => {
                    if (!confirm('从当前名单移除 ' + current + '？')) return
                    const students = { ...d.students }; delete students[current]; patch({ students })
                  }}><Icon name="trash" size={16}/>移除</button>
                </div>
              </>}
            </div>
          </section>
          {!ids.length ? <section className="example row between">
            <div><h3><Icon name="lab"/>试用示例作业</h3>
              <p>图书逾期判断 · 6 份提交 · 2 组原测</p></div>
            <button onClick={() => change(demo())}>载入示例<Icon name="right" size={16}/></button>
          </section> : <div className="row between"><button className="plain" onClick={() => change(blank())}>清空作业</button>
            <button className="link" onClick={() => change(demo())}><Icon name="lab"/>重新载入示例</button></div>}
        </div>
      <div className="actions import-actions">
        <div className="switch" aria-label="分析模式">
          <button aria-pressed={mode === 'cpu'} onClick={() => setMode('cpu')}><Icon name="rule"/>CPU 规则</button>
          <button aria-pressed={mode === 'model'} disabled={!model} title={!model ? '模型未连接' : ''} onClick={() => setMode('model')}><Icon name="spark"/>模型模式</button>
        </div>
        <button className="primary" disabled={busy || reading} onClick={analyze}>{reading ? '读取文件中…' : '分析题目'}<Icon name="next"/></button>
        <span className="safety"><Icon name="shield"/>仅在本机处理，不写正式成绩</span>
      </div>
      </div>
    </div>
    {dialog && <Dialog title={titles[dialog]} close={close}>
      <ErrorNotice error={issue}/>
      {(dialog === 'add' || dialog === 'edit') && <label>匿名提交编号<input disabled={dialog === 'edit'} placeholder="例如 S07" value={id} onChange={e => setId(e.target.value)}/></label>}
      <label>{dialog === 'paste' ? '题面字段与 students 平级，或使用 { task, students }' : dialog === 'extra' ? '编辑 JSON。domain 是输入范围，删除该字段可重新推断。confirmed 是已确认补测，reserve 是独立留出，compare 是比较方式。' : dialog === 'json' ? '每组包含 args 数组和 expected' : '完整 Python 函数'}
        <textarea rows={10} spellCheck={false} className="mono" value={value} onChange={e => type(e.target.value)}/>
      </label>
      <div className="row end">{dialog === 'reference' && <button className="plain" onClick={() => type('')}>清除内容</button>}
        <button onClick={close}>取消</button><button className="primary" onClick={save}>{dialog === 'paste' ? '导入' : '保存'}</button></div>
    </Dialog>}
  </>
}
