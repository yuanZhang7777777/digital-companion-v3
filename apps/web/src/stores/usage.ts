import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import {
  defaultUsageStorage,
  emptyUsage,
  loadUsage,
  saveUsage,
  shouldRemind,
  touch,
  type UsageState,
} from '@/utils/usage'

export const useUsageStore = defineStore('usage', () => {
  const storage = defaultUsageStorage()
  // 从 sessionStorage 恢复，刷新页面后计时起点不变
  const state = ref<UsageState>(loadUsage(storage))
  const reminderVisible = ref(false)

  const startedAt = computed(() => state.value.start)

  function commit(next: UsageState) {
    state.value = next
    saveUsage(storage, next)
  }

  function activity(now = Date.now()) {
    commit(touch(state.value, now))
  }

  /** 由定时器调用；满 2 小时则显示提醒 */
  function check(now = Date.now()) {
    if (!reminderVisible.value && shouldRemind(state.value, now)) reminderVisible.value = true
  }

  function dismissReminder(now = Date.now()) {
    reminderVisible.value = false
    commit({ ...state.value, remindedAt: now })
  }

  function reset() {
    reminderVisible.value = false
    commit(emptyUsage())
  }

  return { state, startedAt, reminderVisible, activity, check, dismissReminder, reset }
})
