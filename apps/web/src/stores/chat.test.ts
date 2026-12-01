import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import * as api from '@/api'
import { isCrisisMessage } from '@/utils/messages'
import { useChatStore } from './chat'

vi.mock('@/api', async (orig) => ({
  ...(await orig<typeof import('@/api')>()),
  sendMessage: vi.fn(),
  listMessages: vi.fn(),
  confirmLifeEvent: vi.fn(),
  addLifeEvent: vi.fn(),
}))

const msg = (id: string, role: 'user' | 'assistant', content: string) => ({
  id,
  conversation_id: 'c1',
  role,
  content,
  created_at: '2026-01-01T00:00:00Z',
})

describe('chat store', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('发送成功后追加用户与人物消息，并保留候选与危机标记', async () => {
    vi.mocked(api.sendMessage).mockResolvedValue({
      user_message: msg('u1', 'user', '你好'),
      assistant_message: msg('a1', 'assistant', '嗯'),
      reply_mode: 'fact',
      candidates: [{ id: 'e1', summary: '1982年去了广州', source_type: 'conversation', confirmed: false }],
      crisis: false,
      ai_label: 'AI 生成',
    })
    const chat = useChatStore()
    chat.conversationId = 'c1'
    expect(await chat.send('你好')).toBe(true)
    expect(chat.items.map((m) => m.id)).toEqual(['u1', 'a1'])
    expect(chat.items[1].candidates).toHaveLength(1)
  })

  it('发送失败时撤回临时消息并给出错误', async () => {
    vi.mocked(api.sendMessage).mockRejectedValue(new api.ApiError(500, '模型服务不可用'))
    const chat = useChatStore()
    chat.conversationId = 'c1'
    expect(await chat.send('在吗')).toBe(false)
    expect(chat.items).toHaveLength(0)
    expect(chat.error).toBe('模型服务不可用')
  })

  it('确认候选：有 id 走 confirm 接口，无 id 则新建已确认事件', async () => {
    const chat = useChatStore()
    chat.personaId = 'p1'
    const withId = { id: 'e1', summary: 'x', source_type: 'conversation' as const, confirmed: false }
    const noId = { summary: 'y', source_type: 'conversation' as const, confirmed: false }
    chat.items = [{ ...msg('a1', 'assistant', 'hi'), candidates: [withId, noId] }]
    await chat.acceptCandidate('a1', withId)
    await chat.acceptCandidate('a1', noId)
    expect(api.confirmLifeEvent).toHaveBeenCalledWith('e1')
    expect(api.addLifeEvent).toHaveBeenCalledWith('p1', { ...noId, confirmed: true })
    expect(chat.items[0].candidates).toHaveLength(0)
  })

  it('刷新后加载历史消息：危机卡片来自消息的 events.crisis', async () => {
    vi.mocked(api.listMessages).mockResolvedValue([
      msg('u1', 'user', '我不想活了'),
      { ...msg('a1', 'assistant', '预设求助模板'), events: { reply_mode: 'fact', crisis: true } },
      { ...msg('a2', 'assistant', '普通回复'), events: { reply_mode: 'blank', crisis: false } },
    ])
    const chat = useChatStore()
    await chat.load('c1', 'p1')
    expect(chat.items.map((m) => isCrisisMessage(m))).toEqual([false, true, false])
    expect(chat.items[2].replyMode).toBe('blank')
  })

  it('本轮响应 crisis=true 但 events 缺失时补写到 events，只有一个判断来源', async () => {
    vi.mocked(api.sendMessage).mockResolvedValue({
      user_message: msg('u1', 'user', '不想活了'),
      assistant_message: msg('a1', 'assistant', '模板'),
      reply_mode: 'fact',
      candidates: [],
      crisis: true,
      ai_label: 'AI 生成',
    })
    const chat = useChatStore()
    chat.conversationId = 'c1'
    await chat.send('不想活了')
    expect(isCrisisMessage(chat.items[1])).toBe(true)
  })
})
