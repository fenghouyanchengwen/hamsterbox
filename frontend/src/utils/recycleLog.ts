/**
 * 最近删除记录。
 *
 * 后端把文件移入**系统回收站**，没有提供"回收站列表"接口（也没必要重复实现系统能力），
 * 所以这里只在前端留一份轻量日志，用于告诉用户"刚删了什么、去哪儿找回来"。
 * 记录仅存本机，最多保留 20 条。
 */

export interface RecycledFileRecord {
  name: string
  size: number | null
}

export interface RecycleLogEntry {
  at: string
  files: RecycledFileRecord[]
}

const STORAGE_KEY = 'hamsterbox.recycle-log'
const MAX_ENTRIES = 20

function hasStorage(): boolean {
  return typeof localStorage !== 'undefined'
}

export function loadRecycleLog(): RecycleLogEntry[] {
  if (!hasStorage()) {
    return []
  }
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) {
      return []
    }
    const parsed = JSON.parse(raw) as unknown
    if (!Array.isArray(parsed)) {
      return []
    }
    return parsed.filter((item): item is RecycleLogEntry => {
      const entry = item as Partial<RecycleLogEntry>
      return typeof entry.at === 'string' && Array.isArray(entry.files)
    })
  } catch {
    return []
  }
}

export function appendRecycleLog(files: RecycledFileRecord[]): void {
  if (!hasStorage() || files.length === 0) {
    return
  }
  const entry: RecycleLogEntry = { at: new Date().toISOString(), files }
  const next = [entry, ...loadRecycleLog()].slice(0, MAX_ENTRIES)
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
  } catch {
    // 存储不可用时忽略：本次会话仍能在删除结果里看到
  }
}

export function clearRecycleLog(): void {
  if (!hasStorage()) {
    return
  }
  try {
    localStorage.removeItem(STORAGE_KEY)
  } catch {
    // 忽略
  }
}
