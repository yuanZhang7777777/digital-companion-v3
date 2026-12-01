// 连续使用计时：满 2 小时提醒；空闲超过 30 分钟视为新的一段使用

export const REMIND_AFTER_MS = 2 * 60 * 60 * 1000
export const IDLE_RESET_MS = 30 * 60 * 1000

export interface UsageState {
  start: number | null
  last: number | null
  remindedAt: number | null
}

export const emptyUsage = (): UsageState => ({ start: null, last: null, remindedAt: null })

/** 记录一次活动，返回新状态 */
export function touch(state: UsageState, now: number): UsageState {
  if (state.start === null || state.last === null || now - state.last > IDLE_RESET_MS) {
    return { start: now, last: now, remindedAt: null }
  }
  return { ...state, last: now }
}

/** 是否应弹出提醒：距开始或上次提醒已满 2 小时 */
export function shouldRemind(state: UsageState, now: number): boolean {
  if (state.start === null || state.last === null) return false
  if (now - state.last > IDLE_RESET_MS) return false
  return now - (state.remindedAt ?? state.start) >= REMIND_AFTER_MS
}

export function formatDuration(ms: number): string {
  const minutes = Math.floor(ms / 60000)
  const h = Math.floor(minutes / 60)
  const m = minutes % 60
  return h > 0 ? `${h} 小时 ${m} 分钟` : `${m} 分钟`
}

// ---- 持久化：计时起点存入 sessionStorage，刷新页面不会重置 ----

export const USAGE_STORAGE_KEY = 'companion.usage'

export interface UsageStorage {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
  removeItem(key: string): void
}

/** 取浏览器 sessionStorage；不可用（隐私模式、非浏览器环境）时返回 null */
export function defaultUsageStorage(): UsageStorage | null {
  try {
    return typeof sessionStorage === 'undefined' ? null : sessionStorage
  } catch {
    return null
  }
}

const numOrNull = (v: unknown): number | null =>
  typeof v === 'number' && Number.isFinite(v) ? v : null

/** 读取已保存的计时状态；内容损坏时当作没有 */
export function loadUsage(storage: UsageStorage | null): UsageState {
  if (!storage) return emptyUsage()
  try {
    const raw = storage.getItem(USAGE_STORAGE_KEY)
    if (!raw) return emptyUsage()
    const data = JSON.parse(raw) as Record<string, unknown>
    return {
      start: numOrNull(data.start),
      last: numOrNull(data.last),
      remindedAt: numOrNull(data.remindedAt),
    }
  } catch {
    return emptyUsage()
  }
}

export function saveUsage(storage: UsageStorage | null, state: UsageState): void {
  if (!storage) return
  try {
    if (state.start === null) storage.removeItem(USAGE_STORAGE_KEY)
    else storage.setItem(USAGE_STORAGE_KEY, JSON.stringify(state))
  } catch {
    // 存储已满或被禁用时忽略，计时退化为仅内存
  }
}
