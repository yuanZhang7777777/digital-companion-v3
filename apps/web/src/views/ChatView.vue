<script setup lang="ts">
import { nextTick, onMounted, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { getPersona } from '@/api'
import CandidateCard from '@/components/CandidateCard.vue'
import FeedbackBar from '@/components/FeedbackBar.vue'
import { useChatStore } from '@/stores/chat'
import { useUsageStore } from '@/stores/usage'
import { isCrisisMessage } from '@/utils/messages'

const route = useRoute()
const chat = useChatStore()
const usage = useUsageStore()

const personaId = (route.query.persona as string | undefined) ?? null
const personaName = ref('')
const input = ref('')
const listEl = ref<HTMLElement | null>(null)

onMounted(async () => {
  usage.activity()
  await chat.load(route.params.conversationId as string, personaId)
  if (personaId) {
    try {
      personaName.value = (await getPersona(personaId)).name
    } catch {
      personaName.value = ''
    }
  }
})

watch(
  () => chat.items.length,
  async () => {
    await nextTick()
    listEl.value?.scrollIntoView({ block: 'end' })
  },
)

async function send() {
  const text = input.value
  if (!text.trim()) return
  usage.activity()
  input.value = ''
  const ok = await chat.send(text)
  if (!ok) input.value = text
}
</script>

<template>
  <main class="page">
    <div class="row">
      <RouterLink v-if="personaId" :to="`/persona/${personaId}`">‹ 人物档案</RouterLink>
      <RouterLink v-else to="/">‹ 返回</RouterLink>
      <strong>{{ personaName || '对话' }}</strong>
      <span class="ai-badge">{{ chat.aiLabel }}</span>
    </div>
    <p class="muted">以下回复均由 AI 生成，人物不是真人。</p>

    <div v-if="chat.error" class="error">{{ chat.error }}</div>

    <div class="chat-list">
      <div
        v-for="m in chat.items"
        :key="m.id"
        class="bubble-row"
        :class="[m.role, { pending: m.pending }]"
      >
        <div class="bubble-wrap">
          <div class="bubble">{{ m.content }}</div>
          <template v-if="m.role === 'assistant'">
            <div v-if="isCrisisMessage(m)" class="crisis-card">
              如果你正感到难受，或有伤害自己的念头，请立刻联系身边可信任的人，或拨打心理援助热线
              12356（全国统一心理援助热线，上线前需核对）。情况紧急请拨打 120 / 110。
            </div>
            <CandidateCard
              v-for="(c, i) in m.candidates ?? []"
              :key="c.id ?? i"
              :message-id="m.id"
              :candidate="c"
            />
            <FeedbackBar :item="m" />
          </template>
        </div>
      </div>
      <div v-if="chat.sending" class="muted">对方正在输入……</div>
      <div ref="listEl"></div>
    </div>

    <div class="chat-input">
      <div class="row">
        <textarea
          v-model="input"
          class="grow"
          rows="2"
          placeholder="输入消息，Enter 发送，Shift+Enter 换行"
          @keydown.enter.exact.prevent="send"
        ></textarea>
        <button :disabled="chat.sending || !input.trim()" @click="send">发送</button>
      </div>
    </div>
  </main>
</template>
