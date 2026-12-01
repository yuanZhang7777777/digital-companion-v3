import { beforeEach, describe, expect, it } from 'vitest'
import { ApiError } from './client'
import { MOCK_CONSENT_VERSION, mockOptions, mockRequest, resetMock } from './mock'
import { CLEAR_DATA_PHRASE, MINOR_RELATIONS } from './types'

mockOptions.delay = 0

const consent = {
  subject_type: 'living_other',
  accepted_text_version: MOCK_CONSENT_VERSION,
  not_public_figure_confirmed: true,
}
const persona = (relation: string, c: unknown = consent) => ({
  name: '小林',
  relation_to_user: relation,
  call_user_as: '小明',
  tags: ['温柔'],
  consent: c,
})
const call = (method: string, path: string, body?: unknown) => mockRequest(method, path, body)
const declare = (body: Record<string, unknown>) => call('POST', '/setup/declaration', body)
const rejection = async (p: Promise<unknown>) => (await p.catch((e: unknown) => e)) as ApiError

async function adult() {
  await declare({ age_group: 'adult', agreed: true })
}

beforeEach(() => resetMock())

describe('mock 强制校验授权声明（与真实后端一致）', () => {
  it('quick 请求体缺少 consent 时返回 400 中文提示', async () => {
    await adult()
    const { consent: _drop, ...noConsent } = persona('朋友')
    const err = await rejection(call('POST', '/personas/quick', noConsent))
    expect(err).toBeInstanceOf(ApiError)
    expect(err.status).toBe(400)
    expect(err.message).toContain('创建人物需要先声明授权')
  })

  it.each([
    ['授权类型不合法', { ...consent, subject_type: 'friend' }],
    ['授权文案版本不一致', { ...consent, accepted_text_version: 'old' }],
    ['未确认不是公众人物', { ...consent, not_public_figure_confirmed: false }],
    ['缺少不是公众人物字段', { subject_type: 'self', accepted_text_version: MOCK_CONSENT_VERSION }],
  ])('consent 不合法被拒绝：%s', async (_name, bad) => {
    await adult()
    const err = await rejection(call('POST', '/personas/quick', persona('朋友', bad)))
    expect(err.status).toBe(400)
  })

  it('consent 完整时创建成功，并随人物写入授权记录', async () => {
    await adult()
    const p = (await call('POST', '/personas/quick', persona('朋友'))) as { id: string }
    const records = (await call('GET', `/personas/${p.id}/consent`)) as { subject_type: string }[]
    expect(records).toHaveLength(1)
    expect(records[0].subject_type).toBe('living_other')
  })

  it('未完成年龄声明时不能创建人物', async () => {
    const err = await rejection(call('POST', '/personas/quick', persona('朋友')))
    expect(err.status).toBe(403)
  })

  it('GET /setup/consent-text 返回版本与文案', async () => {
    const t = (await call('GET', '/setup/consent-text')) as { version: string; text: string }
    expect(t.version).toBe(MOCK_CONSENT_VERSION)
    expect(t.text.length).toBeGreaterThan(10)
  })
})

describe('未成年人声明与关系白名单', () => {
  const minor = { age_group: 'minor', agreed: true, emergency_contact: '王老师 13800000000' }

  it('声明为未成年人必须填写紧急联系人', async () => {
    const err = await rejection(declare({ age_group: 'minor', agreed: true }))
    expect(err.status).toBe(400)
    expect(err.message).toContain('紧急联系人')
    await declare(minor)
    const status = (await call('GET', '/setup/status')) as { age_group: string; minor_mode: boolean }
    expect(status).toMatchObject({ age_group: 'minor', minor_mode: true })
  })

  it('minor 下只允许白名单关系，亲属与伴侣类写法一律被拒', async () => {
    await declare(minor)
    for (const r of ['妈妈', '妈', 'mama', 'm o m', '男友', '外婆', '自由文本']) {
      expect((await rejection(call('POST', '/personas/quick', persona(r)))).status, r).toBe(403)
    }
    for (const r of MINOR_RELATIONS) {
      await expect(call('POST', '/personas/quick', persona(r))).resolves.toBeTruthy()
    }
  })

  it('minor 下 PATCH 关系同样受白名单限制', async () => {
    await declare(minor)
    const p = (await call('POST', '/personas/quick', persona('朋友'))) as { id: string }
    const err = await rejection(call('PATCH', `/personas/${p.id}`, { relation_to_user: '妈妈' }))
    expect(err.status).toBe(403)
  })

  it('已声明 minor 后直接改回成人被拒，带 confirm_downgrade 才可以', async () => {
    await declare(minor)
    const err = await rejection(declare({ age_group: 'adult', agreed: true }))
    expect(err.status).toBe(403)
    await declare({ age_group: 'adult', agreed: true, confirm_downgrade: true })
    const status = (await call('GET', '/setup/status')) as { minor_mode: boolean }
    expect(status.minor_mode).toBe(false)
  })
})

describe('云端同意', () => {
  it('缺少主机或数据类别时 400，完整时记录', async () => {
    const bad = { provider_kind: 'llm', host: '', data_categories: ['chat_content'] }
    expect((await rejection(call('POST', '/setup/cloud-consent', bad))).status).toBe(400)
    const none = { provider_kind: 'llm', host: 'api.deepseek.com', data_categories: [] }
    expect((await rejection(call('POST', '/setup/cloud-consent', none))).status).toBe(400)
    await expect(
      call('POST', '/setup/cloud-consent', { ...none, data_categories: ['chat_content'] }),
    ).resolves.toEqual({ ok: true })
  })
})

describe('对话、危机与反馈', () => {
  async function chatWith() {
    await adult()
    const p = (await call('POST', '/personas/quick', persona('朋友'))) as { id: string }
    const conv = (await call('POST', `/personas/${p.id}/conversations`)) as { id: string }
    return { pid: p.id, cid: conv.id }
  }
  const sayTo = async (cid: string, content: string) =>
    (await call('POST', `/conversations/${cid}/messages`, { content })) as {
      assistant_message: { id: string }
    }

  it('危机标记写入 events.crisis，历史消息同样可读到', async () => {
    const { cid } = await chatWith()
    await sayTo(cid, '我不想活了')
    const msgs = (await call('GET', `/conversations/${cid}/messages`)) as {
      role: string
      events?: { crisis?: boolean }
    }[]
    expect(msgs.find((m) => m.role === 'assistant')?.events?.crisis).toBe(true)
  })

  it('“记错了”不选择纠正对象时 400', async () => {
    const { cid } = await chatWith()
    const id = (await sayTo(cid, '你好')).assistant_message.id
    const err = await rejection(
      call('POST', `/messages/${id}/feedback`, { kind: 'wrong_fact', correct_text: '在哈尔滨' }),
    )
    expect(err.status).toBe(400)
    expect(err.message).toContain('人物的经历')
  })

  it('纠正人物经历生成待确认候选；纠正用户事实不生成经历', async () => {
    const { pid, cid } = await chatWith()
    const id = (await sayTo(cid, '你二十岁那年在哪')).assistant_message.id
    await call('POST', `/messages/${id}/feedback`, {
      kind: 'wrong_fact',
      target: 'user_fact',
      correct_text: '我住在北京',
    })
    expect(await call('GET', `/personas/${pid}/life-events`)).toHaveLength(0)
    await call('POST', `/messages/${id}/feedback`, {
      kind: 'wrong_fact',
      target: 'persona_event',
      correct_text: '其实我二十岁在哈尔滨当工人',
    })
    const events = (await call('GET', `/personas/${pid}/life-events`)) as { confirmed: boolean }[]
    expect(events).toHaveLength(1)
    expect(events[0].confirmed).toBe(false)
  })
})

describe('数据导出与清空', () => {
  it('导出包含人物；清空需要确认短语', async () => {
    await adult()
    await call('POST', '/personas/quick', persona('朋友'))
    const data = (await call('GET', '/data/export')) as { personas: unknown[] }
    expect(data.personas).toHaveLength(1)

    expect((await rejection(call('DELETE', '/data', { confirm: '清空' }))).status).toBe(400)
    expect(await call('GET', '/personas')).toHaveLength(1)
    await call('DELETE', '/data', { confirm: CLEAR_DATA_PHRASE })
    expect(await call('GET', '/personas')).toHaveLength(0)
  })
})
