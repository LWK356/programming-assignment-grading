// Python preserves indentation and literal whitespace. Tolerate only physical line
// endings and the presence/absence of one final terminator in a manual echo.
export function sameCode(a: string, b: string) {
  const normal = (s: string) => s.replace(/\r\n?/g, '\n').replace(/\n$/, '')
  return normal(a) === normal(b)
}

// v8.2 passes str.splitlines() to difflib.unified_diff with lineterm="".
function lines(s: string) {
  const result = s.split(/\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/)
  if (result.at(-1) === '') result.pop()
  return result
}

// Replay the two sides of each hunk against the immutable submission and the
// candidate. Regions omitted by the server must also match, including the tail.
export function matchesDiff(source: string, candidate: string, diff: string) {
  if (sameCode(source, candidate)) return false // only failing submissions can be repaired
  const old = lines(source), next = lines(candidate)
  const patch = diff.replace(/\r\n/g, '\n').replace(/\n$/, '').split('\n')
  if (!patch[0]?.startsWith('--- ') || !patch[1]?.startsWith('+++ ') || patch.length < 4) return false
  let a = 0, b = 0, i = 2
  function unchanged(toA: number, toB: number) {
    if (toA < a || toB < b || toA > old.length || toB > next.length || toA - a !== toB - b) return false
    while (a < toA) if (old[a++] !== next[b++]) return false
    return true
  }
  while (i < patch.length) {
    const header = /^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@$/.exec(patch[i++])
    if (!header) return false
    const removed = Number(header[2] ?? 1), added = Number(header[4] ?? 1)
    // Empty ranges point to the line before the insertion/deletion.
    if (!unchanged(Number(header[1]) - (removed ? 1 : 0), Number(header[3]) - (added ? 1 : 0))) return false
    const endA = a + removed, endB = b + added
    let changed = false
    while (i < patch.length && !patch[i].startsWith('@@ ')) {
      const line = patch[i++], sign = line[0], body = line.slice(1)
      if (sign !== ' ' && sign !== '-' && sign !== '+') return false
      if (sign !== '+' && old[a++] !== body) return false
      if (sign !== '-' && next[b++] !== body) return false
      if (sign !== ' ') changed = true
    }
    if (!changed || a !== endA || b !== endB) return false
  }
  return unchanged(old.length, next.length)
}
