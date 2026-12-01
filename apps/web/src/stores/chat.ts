import { defineStore } from 'pinia'
import { ref, toRaw } from 'vue'
import {
  addLifeEvent,
  ApiError,
  confirmLifeEvent,
  deleteLifeEvent,
  listMessages,
  sendFeedback,
  sendMessage,
  type FeedbackInput,
  type LifeEvent,
  type Message,
  type ReplyMode,
} from '@/api'
import { replyModeOf } from '@/utils/messages'

/**
 * 对话中的一条消息。危机标记不单独存放，一律以 events.crisis 为准（见 utils/messages），
 * 这样历史消息和本轮消息的渲染逻辑一致。
 */
export interface ChatItem extends Message {
  replyMode?: ReplyMode
  candidates?: LifeEvent[]
  pending?: boolean
}

export const errMsg = (e: unknown) => (e instanceof ApiError ? e.message : '操作失败，请稍后重试。')

export const useChatStore = defineStore('chat', () => {
  const conversationId = ref('')
  const personaId = ref<string | null>(null)
  const items = ref<ChatItem[]>([])
  const sending = ref(false)
  const error = ref('')
  const aiLabel = ref('AI 生成')

  async function load(convId: string, persona: string | null) {
    conversationId.value = convId
    personaId.value = persona
    error.value = ''
    items.value = []
    try {
      items.value = (await listMessages(convId)).map((m) => ({
        ...m,
        replyMode: replyModeOf(m.events),
      }))
    } catch (e) {
      error.value = errMsg(e)
    }
  }

  /** 发送消息；失败时撤回临时消息并返回 false，便于调用方保留输入框内容 */
  async function send(text: string): Promise<boolean> {
    const content = text.trim()
    if (!content || sending.value) return false
    sending.value = true
    error.value = ''
    const tempId = `pending-${Date.now()}`
    items.value.push({
      id: tempId,
      conversation_id: conversationId.value,
      role: 'user',
      content,
      created_at: new Date().toISOString(),
      pending: true,
    })
    try {
      const res = await sendMessage(conversationId.value, content)
      items.value = items.value.filter((m) => m.id !== tempId)
      // 响应里的 crisis 与 events 理应一致；events 缺失时补写，保证只有一个判断来源
      const events = { ...res.assistant_message.events }
      if (res.crisis && events.crisis !== true) events.crisis = true
      items.value.push(res.user_message, {
        ...res.assistant_message,
        events,
        replyMode: res.reply_mode,
        candidates: res.candidates,
      })
      if (res.ai_label) aiLabel.value = res.ai_label
      return true
    } catch (e) {
      items.value = items.value.filter((m) => m.id !== tempId)
      error.value = errMsg(e)
      return false
    } finally {
      sending.value = false
    }
  }

  function removeCandidate(messageId: string, candidate: LifeEvent) {
    const item = items.value.find((m) => m.id === messageId)
    if (item?.candidates) item.candidates = item.candidates.filter((c) => toRaw(c) !== toRaw(candidate))
  }

  /** 确认候选：已入库的走 confirm 接口，否则新建为已确认事件 */
  async function acceptCandidate(messageId: string, candidate: LifeEvent) {
    if (candidate.id) {
      await confirmLifeEvent(candidate.id)
    } else {
      if (!personaId.value) {
        throw new ApiError(0, '缺少人物信息，请从人物档案页进入对话后再确认。')
      }
      await addLifeEvent(personaId.value, { ...candidate, confirmed: true })
    }
    removeCandidate(messageId, candidate)
  }

  async function dismissCandidate(messageId: string, candidate: LifeEvent) {
    if (candidate.id) await deleteLifeEvent(candidate.id)
    removeCandidate(messageId, candidate)
  }

  const feedback = (messageId: string, data: FeedbackInput) => sendFeedback(messageId, data)

  return {
    conversationId,
    personaId,
    items,
    sending,
    error,
    aiLabel,
    load,
    send,
    acceptCandidate,
    dismissCandidate,
    feedback,
  }
})
