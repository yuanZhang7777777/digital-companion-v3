import { describe, expect, it } from 'vitest'
import { buildConsent } from './consent'
import { buildDeclaration } from './declaration'
import { isCrisisMessage } from './messages'

const text = { version: 'v1', text: '授权文案' }

describe('授权声明只有展示文案并勾选两项后才生成', () => {
  const ok = { subject: 'self' as const, agreed: true, notPublic: true }
  it('文案未加载、任一项未勾选都返回 null', () => {
    expect(buildConsent(null, ok)).toBeNull()
    expect(buildConsent(text, { ...ok, agreed: false })).toBeNull()
    expect(buildConsent(text, { ...ok, notPublic: false })).toBeNull()
  })
  it('完整时带上文案版本号与不是公众人物确认', () => {
    expect(buildConsent(text, ok)).toEqual({
      subject_type: 'self',
      accepted_text_version: 'v1',
      not_public_figure_confirmed: true,
    })
  })
})

describe('年龄声明', () => {
  const base = { age_group: 'minor' as const, agreed: true, emergency_contact: '' }
  it('未成年人没有紧急联系人时不生成请求', () => {
    expect(buildDeclaration(base)).toMatchObject({ ok: false })
    expect(buildDeclaration({ ...base, emergency_contact: ' 王老师 138 ' })).toEqual({
      ok: true,
      value: { age_group: 'minor', agreed: true, emergency_contact: '王老师 138' },
    })
  })
  it('只有二次确认入口才带 confirm_downgrade', () => {
    const adult = { age_group: 'adult' as const, agreed: true, emergency_contact: '' }
    expect(buildDeclaration(adult)).toEqual({
      ok: true,
      value: { age_group: 'adult', agreed: true },
    })
    expect(buildDeclaration(adult, { confirmDowngrade: true })).toMatchObject({
      value: { confirm_downgrade: true },
    })
  })
})

describe('危机卡片以消息 events 为准', () => {
  it('仅助手消息且 events.crisis 为 true 时显示', () => {
    expect(isCrisisMessage({ role: 'assistant', events: { crisis: true } })).toBe(true)
    expect(isCrisisMessage({ role: 'assistant', events: { crisis: false } })).toBe(false)
    expect(isCrisisMessage({ role: 'assistant', events: null })).toBe(false)
    expect(isCrisisMessage({ role: 'user', events: { crisis: true } })).toBe(false)
  })
})
