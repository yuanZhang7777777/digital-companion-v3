import { get, post } from './client'
import type { FeedbackInput, Message, SendMessageResult } from './types'

export const listMessages = (conversationId: string) =>
  get<Message[]>(`/conversations/${conversationId}/messages`)
export const sendMessage = (conversationId: string, content: string) =>
  post<SendMessageResult>(`/conversations/${conversationId}/messages`, { content })
export const sendFeedback = (messageId: string, feedback: FeedbackInput) =>
  post<unknown>(`/messages/${messageId}/feedback`, feedback)
