import type { Message, MessageEvents, ReplyMode } from '@/api'

/** 以消息自带的 events 为准判断危机卡片，历史消息刷新后同样可见 */
export function isCrisisMessage(m: Pick<Message, 'role' | 'events'>): boolean {
  return m.role === 'assistant' && m.events?.crisis === true
}

export function replyModeOf(events: MessageEvents | null | undefined): ReplyMode | undefined {
  const mode = events?.reply_mode
  return mode === 'fact' || mode === 'inferred' || mode === 'blank' ? mode : undefined
}
