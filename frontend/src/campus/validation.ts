export function checkedAccount(value: string) {
  const normalized = value.trim()
  if (!/^[A-Za-z0-9_-]{3,32}$/.test(normalized)) {
    throw new Error('账号须为 3 至 32 位，只能包含英文字母、数字、下划线或短横线。')
  }
  return normalized
}

export function studentNumber(value: string, label = '学号') {
  const number = value.trim()
  if (!/^[0-9]{5,32}$/.test(number)) throw new Error(label + '须为 5 至 32 位数字。')
  return number
}

// Match the campus Name contract after trimming, counting Unicode code points.
export function checkedName(input: string, label: string) {
  const value = input.trim()
  if (!/^[^\p{C}]{1,50}$/u.test(value)) throw new Error(label + '须为 1 至 50 个字符，不能包含控制字符或隐藏格式字符。')
  return value
}
