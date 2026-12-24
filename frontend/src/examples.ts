// Fixtures for the local UI only. No submission is executed or graded here.
export const student = {
  title: "统计及格人数",
  statement: "统计成绩列表中及格的人数。成绩达到 60 分就算及格，返回一个整数。",
  source: [
    "def count_pass(scores):",
    "    n = 0",
    "    for s in scores:",
    "        if s > 60:",
    "            n += 1",
    "    return n",
  ],
  cases: [
    { input: "[70, 80]", expected: 2, actual: 2 },
    { input: "[59, 60, 85]", expected: 2, actual: 1 },
    { input: "[]", expected: 0, actual: 0 },
  ],
}

export const teacher = {
  title: "需要几个箱子",
  statement: "把 n 件物品装进箱子，每箱最多装 k 件。返回装完所有物品所需的最少箱数。",
  source: ["def bins_now(n, k):", "    return n // k"],
  cases: [
    { input: "4, 2", expected: 2, actual: 2 },
    { input: "9, 3", expected: 3, actual: 3 },
    { input: "5, 2", expected: 3, actual: 2 },
  ],
}
