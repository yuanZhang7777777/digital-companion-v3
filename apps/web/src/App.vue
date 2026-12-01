<script setup lang="ts">
import { onBeforeUnmount, onMounted } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import { useUsageStore } from '@/stores/usage'
import { formatDuration } from '@/utils/usage'

const usage = useUsageStore()
const router = useRouter()
const route = useRoute()
let timer: ReturnType<typeof setInterval> | undefined

onMounted(() => {
  // 刷新后计时起点从 sessionStorage 恢复，已满 2 小时则立即提醒
  usage.check()
  timer = setInterval(() => usage.check(), 30_000)
})
onBeforeUnmount(() => clearInterval(timer))

/** 退出：结束计时并回到人物列表，不做任何挽留 */
function exitSession() {
  usage.reset()
  router.push('/')
}

function duration() {
  const start = usage.startedAt
  return start ? formatDuration(Date.now() - start) : '2 小时'
}
</script>

<template>
  <header class="topbar">
    <RouterLink class="brand" to="/">数字陪伴</RouterLink>
    <span class="ai-badge" title="本应用中的人物形象与回复均由 AI 生成">AI 生成</span>
    <span class="grow"></span>
    <RouterLink v-if="route.name !== 'setup'" to="/setup">设置</RouterLink>
    <button class="ghost small" @click="exitSession">退出</button>
  </header>

  <RouterView />

  <div v-if="usage.reminderVisible" class="modal-mask">
    <div class="modal" role="dialog" aria-label="使用时长提醒">
      <h2>使用时长提醒</h2>
      <p>你已连续使用约 {{ duration() }}。建议休息一下，活动活动、喝点水。</p>
      <div class="row">
        <button class="ghost" @click="usage.dismissReminder()">继续使用</button>
        <button @click="usage.dismissReminder(); exitSession()">退出</button>
      </div>
    </div>
  </div>
</template>
