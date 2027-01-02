import example from './teacher-demo.json'
import { loadWork } from './input'

export const demo = () => loadWork(example)
export const blank = () => loadWork({ tests: [] })
