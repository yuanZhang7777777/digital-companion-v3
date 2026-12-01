import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { getSetupStatus, type SetupStatus } from '@/api'

export const useAppStore = defineStore('app', () => {
  const status = ref<SetupStatus | null>(null)

  async function loadStatus(force = false): Promise<SetupStatus> {
    if (!status.value || force) status.value = await getSetupStatus()
    return status.value
  }

  const isReady = () => Boolean(status.value?.configured && status.value.declaration_done)

  /** 已声明为未成年人（以后端状态为准） */
  const isMinor = computed(
    () => status.value?.minor_mode === true || status.value?.age_group === 'minor',
  )

  return { status, loadStatus, isReady, isMinor }
})
