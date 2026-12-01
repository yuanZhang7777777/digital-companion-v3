<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ApiError, clearAllData, CLEAR_DATA_PHRASE, exportAllData } from '@/api'
import { useAppStore } from '@/stores/app'
import { useUsageStore } from '@/stores/usage'
import { downloadJson } from '@/utils/download'

const router = useRouter()
const app = useAppStore()
const usage = useUsageStore()

const phrase = ref('')
const busy = ref(false)
const error = ref('')
const info = ref('')

const canClear = computed(() => phrase.value.trim() === CLEAR_DATA_PHRASE && !busy.value)
const errText = (e: unknown) => (e instanceof ApiError ? e.message : '操作失败，请稍后重试。')

async function exportData() {
  busy.value = true
  error.value = ''
  info.value = ''
  try {
    const data = await exportAllData()
    const stamp = new Date().toISOString().slice(0, 10)
    downloadJson(`companion-export-${stamp}.json`, data)
    info.value = '已导出。文件含人物档案与聊天记录，请妥善保管。'
  } catch (e) {
    error.value = errText(e)
  } finally {
    busy.value = false
  }
}

async function clearData() {
  if (!canClear.value) return
  busy.value = true
  error.value = ''
  info.value = ''
  try {
    await clearAllData(phrase.value.trim())
    phrase.value = ''
    usage.reset()
    await app.loadStatus(true)
    router.push('/setup')
  } catch (e) {
    error.value = errText(e)
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="card" data-test="data-panel">
    <h2>我的数据</h2>
    <p class="muted">数据默认只保存在本机。你可以随时导出，或清空全部数据。</p>
    <div v-if="error" class="error">{{ error }}</div>
    <div v-if="info" class="notice ok">{{ info }}</div>
    <div class="row" style="margin-bottom: 14px">
      <button :disabled="busy" @click="exportData">导出我的全部数据</button>
    </div>
    <label class="field">
      <span>
        清空全部数据会删除所有人物、经历、授权记录和聊天记录，且无法恢复。请先导出备份，
        再输入“{{ CLEAR_DATA_PHRASE }}”确认。
      </span>
      <input v-model="phrase" type="text" :placeholder="CLEAR_DATA_PHRASE" autocomplete="off" />
    </label>
    <button class="danger" :disabled="!canClear" @click="clearData">清空全部数据</button>
  </section>
</template>
