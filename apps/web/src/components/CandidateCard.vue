<script setup lang="ts">
import { ref } from 'vue'
import { ApiError, type LifeEvent } from '@/api'
import { useChatStore } from '@/stores/chat'

const props = defineProps<{ messageId: string; candidate: LifeEvent }>()
const chat = useChatStore()
const error = ref('')
const busy = ref(false)

async function act(fn: () => Promise<void>) {
  busy.value = true
  error.value = ''
  try {
    await fn()
  } catch (e) {
    error.value = e instanceof ApiError ? e.message : '操作失败，请稍后重试。'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="candidate-card">
    <div>要记住这件事吗？</div>
    <div style="margin: 4px 0">
      <strong v-if="candidate.when_text || candidate.year_from">
        {{ candidate.when_text ?? `${candidate.year_from} 年` }}：
      </strong>
      {{ candidate.summary }}
    </div>
    <div v-if="error" class="error">{{ error }}</div>
    <div class="row">
      <button class="small" :disabled="busy" @click="act(() => chat.acceptCandidate(messageId, props.candidate))">
        记住
      </button>
      <button class="small ghost" :disabled="busy" @click="act(() => chat.dismissCandidate(messageId, props.candidate))">
        不用了
      </button>
    </div>
  </div>
</template>
