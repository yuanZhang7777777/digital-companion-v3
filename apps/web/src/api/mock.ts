// 后端未启动时的内存 mock（npm run dev:mock），仅用于前端开发
import { ApiError } from './client'
import {
  CLEAR_DATA_PHRASE,
  MINOR_RELATIONS,
  type AgeGroup,
  type ConsentRecord,
  type ConsentSubject,
  type Conversation,
  type LifeEvent,
  type Message,
  type Persona,
  type PersonaVersion,
  type Trait,
} from './types'

type Body = Record<string, any>

/** 与后端一致的授权文案与版本号；版本变化时旧页面提交会被拒绝 */
export const MOCK_CONSENT_VERSION = '2026-11-v1'
const MOCK_CONSENT_TEXT =
  '我声明：被模拟者是在世的非公众人物，且本人已同意，或我已取得有权人的授权；' +
  '我不会用该人物形象冒充真人欺骗他人；我知道对话中的回复均由 AI 生成。'
const SUBJECT_TYPES: ConsentSubject[] = ['self', 'living_other', 'authorized_representative']
const CLOUD_KINDS = ['llm', 'tts', 'asr', 'embedding']

/** 可调的 mock 行为；测试里把 delay 设为 0 */
export const mockOptions = { delay: 80 }

const emptyDb = () => ({
  declared: false,
  configured: false,
  ageGroup: null as AgeGroup | null,
  emergencyContact: '',
  personas: [] as Persona[],
  traits: [] as Trait[],
  events: [] as LifeEvent[],
  consents: [] as ConsentRecord[],
  versions: [] as PersonaVersion[],
  conversations: [] as Conversation[],
  messages: [] as Message[],
  cloudConsents: [] as { provider_kind: string; host: string; data_categories: string[] }[],
})
let db = emptyDb()

/** 清空 mock 内存数据（仅测试用） */
export function resetMock() {
  db = emptyDb()
}
const isMinor = () => db.ageGroup === 'minor'
let seq = 0
const uid = () => `m${++seq}`
const now = () => new Date().toISOString()

function snapshot(p: Persona, reason: string) {
  p.version += 1
  db.versions.push({ id: uid(), persona_id: p.id, version: p.version, created_at: now(), reason })
}

function find<T extends { id?: string }>(list: T[], id: string, what: string): T {
  const item = list.find((x) => x.id === id)
  if (!item) throw new ApiError(404, `${what}不存在，可能已被删除。`)
  return item
}

/** 校验授权声明，错误提示与真实后端保持一致 */
function requireConsent(consent: unknown): Body {
  if (!consent || typeof consent !== 'object') {
    throw new ApiError(
      400,
      '创建人物需要先声明授权：请确认已取得被模拟者本人同意，或已获得有权人的授权。',
    )
  }
  const c = consent as Body
  if (!SUBJECT_TYPES.includes(c.subject_type)) {
    throw new ApiError(400, '授权类型不合法，请选择本人、在世的其他人或有权人授权。')
  }
  if (c.accepted_text_version !== MOCK_CONSENT_VERSION) {
    throw new ApiError(400, '授权文案版本不一致，请刷新页面后重新阅读并确认。')
  }
  if (c.not_public_figure_confirmed !== true) {
    throw new ApiError(400, '请确认该对象不是公众人物；本应用不支持模拟公众人物。')
  }
  return c
}

/** 未成年人模式只允许白名单关系 */
function ensureRelationAllowed(relation: unknown) {
  if (isMinor() && !(MINOR_RELATIONS as readonly string[]).includes(String(relation).trim())) {
    throw new ApiError(
      403,
      `未成年人模式下关系只能选择：${MINOR_RELATIONS.join('、')}，不能创建亲属或伴侣类人物。`,
    )
  }
}

function createPersona(b: Body): Persona {
  if (!db.declared) {
    throw new ApiError(403, '请先在设置里完成年龄与用户协议声明，再创建人物。')
  }
  const consent = requireConsent(b.consent)
  ensureRelationAllowed(b.relation_to_user)
  const p: Persona = {
    id: uid(),
    name: b.name,
    relation_to_user: b.relation_to_user,
    call_user_as: b.call_user_as,
    status: 'active',
    version: 0,
    created_at: now(),
    updated_at: now(),
  }
  db.personas.push(p)
  for (const tag of (b.tags ?? []) as string[]) {
    db.traits.push({
      id: uid(),
      persona_id: p.id,
      kind: 'behavior',
      text: tag,
      source_type: 'user_told',
      confirmed: true,
    })
  }
  if (b.catchphrase) {
    db.traits.push({
      id: uid(),
      persona_id: p.id,
      kind: 'catchphrase',
      text: b.catchphrase,
      source_type: 'user_told',
      confirmed: true,
    })
  }
  db.consents.push({
    id: uid(),
    persona_id: p.id,
    subject_type: consent.subject_type,
    statement_text: MOCK_CONSENT_TEXT,
    accepted_text_version: consent.accepted_text_version,
    recorded_at: now(),
  })
  snapshot(p, '快速创建')
  return p
}

function reply(convId: string, text: string) {
  const user: Message = {
    id: uid(),
    conversation_id: convId,
    role: 'user',
    content: text,
    created_at: now(),
  }
  const crisis = /不想活|自杀|伤害自己|想死|kill myself/i.test(text)
  const personal = /那年|小时候|当年|以前|年轻时/.test(text)
  const asst: Message = {
    id: uid(),
    conversation_id: convId,
    role: 'assistant',
    content: crisis
      ? '我很担心你。请联系身边可信任的人，或拨打 12356 心理援助热线；情况紧急请拨打 120 / 110。'
      : personal
        ? '这个我记不清了，你再给我讲讲？'
        : `（演示回复）我听到了：${text}`,
    // 与后端一致：元信息持久化在 events 中，历史消息同样带有 crisis
    events: { reply_mode: personal ? 'blank' : 'fact', crisis },
    created_at: now(),
  }
  db.messages.push(user, asst)
  const hasYear = /\d{4}年/.test(text)
  const candidates: LifeEvent[] = hasYear
    ? [{ id: uid(), summary: text.slice(0, 40), source_type: 'conversation', confirmed: false }]
    : []
  const personaId = db.conversations.find((c) => c.id === convId)?.persona_id
  for (const c of candidates) db.events.push({ ...c, persona_id: personaId })
  return {
    user_message: user,
    assistant_message: asst,
    reply_mode: personal ? 'blank' : 'fact',
    candidates,
    crisis,
    ai_label: 'AI 生成',
  }
}

/** “记错了”必须明确纠正对象；纠正人物经历只生成待确认的候选 */
function feedback(messageId: string, b: Body) {
  const msg = find(db.messages, messageId, '消息')
  if (msg.role !== 'assistant') throw new ApiError(400, '只能对人物的回复提交反馈。')
  if (b.kind === 'not_like_him') return { ok: true, kind: b.kind }
  if (b.kind !== 'wrong_fact') throw new ApiError(400, '反馈类型不合法。')
  if (b.target !== 'persona_event' && b.target !== 'user_fact') {
    throw new ApiError(400, '请选择要纠正的是人物的经历，还是关于你的事实。')
  }
  const text = String(b.correct_text ?? '').trim()
  if (b.target === 'persona_event' && text) {
    const conv = find(db.conversations, msg.conversation_id, '对话')
    const e: LifeEvent = {
      id: uid(),
      persona_id: conv.persona_id,
      summary: text,
      source_type: 'user_told',
      confidence: 0.5,
      confirmed: false,
    }
    db.events.push(e)
    return { ok: true, kind: b.kind, created: { type: 'life_event', id: e.id } }
  }
  return { ok: true, kind: b.kind, created: text ? { type: 'memory_fact' } : null }
}

export async function mockRequest(method: string, path: string, body?: unknown): Promise<unknown> {
  if (mockOptions.delay > 0) await new Promise((r) => setTimeout(r, mockOptions.delay))
  const b = (body ?? {}) as Body
  const route = `${method} ${path}`
  const m = (re: RegExp) => route.match(re)
  let x: RegExpMatchArray | null

  if (route === 'GET /health') {
    const ok = {
      name: 'stub',
      ok: true,
      detail: 'mock',
      latency_ms: 1,
      requires: { gpu: false, network: false },
    }
    return { llm: ok, tts: ok, asr: ok, embedding: ok }
  }
  if (route === 'GET /setup/status') {
    return {
      configured: db.configured,
      declaration_done: db.declared,
      mode: 'demo',
      age_group: db.ageGroup,
      minor_mode: isMinor(),
    }
  }
  if (route === 'GET /setup/consent-text') {
    return { version: MOCK_CONSENT_VERSION, text: MOCK_CONSENT_TEXT }
  }
  if (route === 'POST /setup/cloud-consent') {
    const categories = b.data_categories
    if (!CLOUD_KINDS.includes(b.provider_kind) || !String(b.host ?? '').trim()) {
      throw new ApiError(400, '云端同意需要提供服务类型和服务商域名。')
    }
    if (!Array.isArray(categories) || categories.length === 0) {
      throw new ApiError(400, '请至少说明发送给云端的数据类别。')
    }
    db.cloudConsents.push({
      provider_kind: b.provider_kind,
      host: String(b.host).trim(),
      data_categories: categories,
    })
    return { ok: true }
  }
  if (route === 'GET /data/export') {
    return {
      exported_at: now(),
      personas: db.personas,
      traits: db.traits,
      life_events: db.events,
      consents: db.consents,
      conversations: db.conversations,
      messages: db.messages,
    }
  }
  if (route === 'DELETE /data') {
    if (b.confirm !== CLEAR_DATA_PHRASE) {
      throw new ApiError(400, `确认短语不正确，请输入“${CLEAR_DATA_PHRASE}”。`)
    }
    resetMock()
    return { ok: true }
  }
  if (route === 'GET /setup/hardware') {
    return { gpu: null, vram_gb: null, cpu_cores: 8, ram_gb: 16, recommended_mode: 'cloud' }
  }
  if (route === 'GET /setup/providers') {
    const mk = (name: string, network: boolean) => ({
      name,
      requires: { gpu: false, network, license_note: '' },
    })
    return {
      llm: [mk('echo', false), mk('openai_compat', true)],
      tts: [mk('stub', false)],
      asr: [mk('stub', false)],
      embedding: [mk('hash', false)],
    }
  }
  if (route === 'POST /setup/config') {
    db.configured = true
    return { ...b, llm_api_key: b.llm_api_key ? '***' : '' }
  }
  if (route === 'POST /setup/test-provider') {
    if (b.name === 'openai_compat' && !b.config?.llm_api_key) {
      return { ok: false, detail: '缺少 API Key，请在上方填写后重试。', latency_ms: null }
    }
    return { ok: true, detail: '连接正常', latency_ms: 12 }
  }
  if (route === 'POST /setup/declaration') {
    if (b.age_group !== 'adult' && b.age_group !== 'minor') {
      throw new ApiError(400, '请选择年龄声明：已满 18 岁，或未满 18 岁。')
    }
    if (!b.agreed) throw new ApiError(400, '请先阅读并同意用户协议。')
    if (b.age_group === 'minor' && !String(b.emergency_contact ?? '').trim()) {
      throw new ApiError(400, '未成年人需要填写紧急联系人（监护人或可信任的成年人）。')
    }
    if (b.age_group === 'adult' && isMinor() && b.confirm_downgrade !== true) {
      throw new ApiError(
        403,
        '已声明为未成年人，不能直接改回成人。如确属误填，请使用“修改年龄声明”并再次确认。',
      )
    }
    db.declared = true
    db.ageGroup = b.age_group
    if (b.age_group === 'minor') db.emergencyContact = String(b.emergency_contact).trim()
    return { declaration_done: true, age_group: db.ageGroup, minor_mode: isMinor() }
  }
  if (route === 'GET /personas') return db.personas
  if (route === 'POST /personas/quick') return createPersona(b)
  if (route === 'POST /personas') return createPersona({ ...b, tags: [] })
  if ((x = m(/^(GET|PATCH|DELETE) \/personas\/([^/]+)$/))) {
    const p = find(db.personas, x[2], '人物')
    if (x[1] === 'PATCH') {
      if (b.relation_to_user !== undefined) ensureRelationAllowed(b.relation_to_user)
      Object.assign(p, b, { updated_at: now() })
      snapshot(p, '编辑基本信息')
    }
    if (x[1] === 'DELETE') db.personas = db.personas.filter((q) => q.id !== p.id)
    return p
  }
  if ((x = m(/^GET \/personas\/([^/]+)\/traits$/))) {
    return db.traits.filter((t) => t.persona_id === x![1])
  }
  if ((x = m(/^POST \/personas\/([^/]+)\/traits$/))) {
    const t: Trait = {
      id: uid(),
      persona_id: x[1],
      kind: b.kind,
      text: b.text,
      source_type: 'user_told',
      confirmed: true,
    }
    db.traits.push(t)
    return t
  }
  if ((x = m(/^DELETE \/traits\/([^/]+)$/))) {
    db.traits = db.traits.filter((t) => t.id !== x![1])
    return { ok: true }
  }
  if ((x = m(/^GET \/personas\/([^/]+)\/life-events$/))) {
    return db.events.filter((e) => e.persona_id === x![1])
  }
  if ((x = m(/^POST \/personas\/([^/]+)\/life-events$/))) {
    const e = { ...b, id: uid(), persona_id: x[1] } as LifeEvent
    db.events.push(e)
    return e
  }
  if ((x = m(/^(PATCH|DELETE) \/life-events\/([^/]+)$/))) {
    const e = find(db.events, x[2], '经历')
    if (x[1] === 'DELETE') db.events = db.events.filter((q) => q.id !== e.id)
    else Object.assign(e, b)
    return e
  }
  if ((x = m(/^POST \/life-events\/([^/]+)\/confirm$/))) {
    const e = find(db.events, x[1], '经历')
    e.confirmed = true
    return e
  }
  if ((x = m(/^GET \/personas\/([^/]+)\/consent$/))) {
    return db.consents.filter((c) => c.persona_id === x![1])
  }
  if ((x = m(/^POST \/personas\/([^/]+)\/consent$/))) {
    const consent = requireConsent(b)
    const c: ConsentRecord = {
      id: uid(),
      persona_id: x[1],
      subject_type: consent.subject_type,
      statement_text: MOCK_CONSENT_TEXT,
      accepted_text_version: consent.accepted_text_version,
      recorded_at: now(),
    }
    db.consents.push(c)
    return c
  }
  if ((x = m(/^POST \/consent\/([^/]+)\/revoke$/))) {
    const c = find(db.consents, x[1], '授权记录')
    c.revoked_at = now()
    return c
  }
  if ((x = m(/^GET \/personas\/([^/]+)\/versions$/))) {
    return db.versions.filter((v) => v.persona_id === x![1])
  }
  if ((x = m(/^POST \/personas\/([^/]+)\/versions\/(\d+)\/rollback$/))) {
    const p = find(db.personas, x[1], '人物')
    snapshot(p, `回滚到版本 ${x[2]}`)
    return p
  }
  if ((x = m(/^POST \/personas\/([^/]+)\/conversations$/))) {
    const c: Conversation = { id: uid(), persona_id: x[1], user_id: 'local', created_at: now() }
    db.conversations.push(c)
    return c
  }
  if ((x = m(/^GET \/personas\/([^/]+)\/conversations$/))) {
    return db.conversations.filter((c) => c.persona_id === x![1])
  }
  if ((x = m(/^GET \/conversations\/([^/]+)\/messages$/))) {
    return db.messages.filter((q) => q.conversation_id === x![1])
  }
  if ((x = m(/^POST \/conversations\/([^/]+)\/messages$/))) return reply(x[1], String(b.content))
  if ((x = m(/^POST \/messages\/([^/]+)\/feedback$/))) return feedback(x[1], b)

  throw new ApiError(404, `mock 未实现该接口：${method} ${path}`)
}
