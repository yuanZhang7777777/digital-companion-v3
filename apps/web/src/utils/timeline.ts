import type { LifeEvent, SourceType } from '@/api'

/** 按 year_from 升序，缺失年份的排最后 */
export function sortTimeline(events: LifeEvent[]): LifeEvent[] {
  const key = (e: LifeEvent) => e.year_from ?? e.year_to ?? Number.POSITIVE_INFINITY
  return [...events].sort((a, b) => key(a) - key(b))
}

export const SOURCE_LABELS: Record<SourceType, string> = {
  user_told: '用户讲述',
  chat_log: '聊天记录',
  audio_transcript: '录音转写',
  photo: '照片',
  llm_inferred: '模型推断',
  conversation: '对话中提到',
}
