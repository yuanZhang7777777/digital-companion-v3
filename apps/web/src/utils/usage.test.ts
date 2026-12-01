import { createPinia, setActivePinia } from 'pinia'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { useUsageStore } from '@/stores/usage'
import {
  emptyUsage,
  IDLE_RESET_MS,
  loadUsage,
  REMIND_AFTER_MS,
  saveUsage,
  shouldRemind,
  touch,
  USAGE_STORAGE_KEY,
  type UsageStorage,
} from './usage'
import { sortTimeline } from './timeline'

function fakeStorage(): UsageStorage & { data: Map<string, string> } {
  const data = new Map<string, string>()
  return {
    data,
    getItem: (k) => data.get(k) ?? null,
    setItem: (k, v) => void data.set(k, v),
    removeItem: (k) => void data.delete(k),
  }
}

describe('连续使用提醒', () => {
  it('满 2 小时才提醒，提醒后重新计时', () => {
    let s = touch(emptyUsage(), 0)
    // 每 20 分钟有一次活动，保持连续
    for (let t = 20 * 60000; t <= REMIND_AFTER_MS; t += 20 * 60000) s = touch(s, t)
    expect(shouldRemind(s, REMIND_AFTER_MS - 1)).toBe(false)
    expect(shouldRemind(s, REMIND_AFTER_MS)).toBe(true)
    s = { ...s, remindedAt: REMIND_AFTER_MS }
    expect(shouldRemind(s, REMIND_AFTER_MS + 60000)).toBe(false)
  })

  it('空闲超过 30 分钟视为新一段使用', () => {
    const s = touch(touch(emptyUsage(), 0), 10 * 60000)
    const later = touch(s, 10 * 60000 + IDLE_RESET_MS + 1)
    expect(later.start).toBe(10 * 60000 + IDLE_RESET_MS + 1)
  })
})

describe('时间线排序', () => {
  it('按 year_from 升序，缺失的排最后', () => {
    const base = { source_type: 'user_told', confirmed: true } as const
    const sorted = sortTimeline([
      { ...base, summary: 'c' },
      { ...base, summary: 'b', year_from: 1990 },
      { ...base, summary: 'a', year_from: 1982 },
    ])
    expect(sorted.map((e) => e.summary)).toEqual(['a', 'b', 'c'])
  })
})

describe('连续使用计时持久化（刷新不重置）', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('保存后再读取得到同样的起点；损坏内容当作没有', () => {
    const st = fakeStorage()
    saveUsage(st, touch(emptyUsage(), 1000))
    expect(loadUsage(st).start).toBe(1000)
    st.setItem(USAGE_STORAGE_KEY, '{坏')
    expect(loadUsage(st)).toEqual(emptyUsage())
    expect(loadUsage(null)).toEqual(emptyUsage())
  })

  it('模拟刷新：重新创建 store 后起点不变，满 2 小时仍会提醒', () => {
    const st = fakeStorage()
    vi.stubGlobal('sessionStorage', st)

    setActivePinia(createPinia())
    const first = useUsageStore()
    first.activity(1000)
    first.activity(1000 + 20 * 60000)

    // 刷新页面：内存状态丢失，只剩 sessionStorage
    setActivePinia(createPinia())
    const reloaded = useUsageStore()
    expect(reloaded.startedAt).toBe(1000)
    for (let t = 40 * 60000; t <= REMIND_AFTER_MS; t += 20 * 60000) reloaded.activity(1000 + t)
    expect(reloaded.startedAt).toBe(1000)

    reloaded.check(1000 + REMIND_AFTER_MS)
    expect(reloaded.reminderVisible).toBe(true)
  })

  it('退出会清除已保存的计时', () => {
    const st = fakeStorage()
    vi.stubGlobal('sessionStorage', st)
    setActivePinia(createPinia())
    const usage = useUsageStore()
    usage.activity(1000)
    expect(st.data.has(USAGE_STORAGE_KEY)).toBe(true)
    usage.reset()
    expect(st.data.has(USAGE_STORAGE_KEY)).toBe(false)
  })
})
