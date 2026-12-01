// 与后端 REST 契约一致的类型定义

export type SourceType =
  | 'user_told'
  | 'chat_log'
  | 'audio_transcript'
  | 'photo'
  | 'llm_inferred'
  | 'conversation'

export type TraitKind =
  | 'behavior'
  | 'value'
  | 'preference'
  | 'boundary'
  | 'never_say'
  | 'catchphrase'

export type ConsentSubject = 'self' | 'living_other' | 'authorized_representative'
export type ReplyMode = 'fact' | 'inferred' | 'blank'
export type SetupMode = 'cloud' | 'local' | 'demo'
export type ProviderKind = 'llm' | 'tts' | 'asr' | 'embedding'

export interface Persona {
  id: string
  name: string
  relation_to_user: string
  call_user_as: string
  birth_year?: number | null
  hometown?: string | null
  occupation?: string | null
  dialect?: string | null
  avatar_path?: string | null
  voice_id?: string | null
  status: 'draft' | 'active' | 'archived'
  version: number
  created_at: string
  updated_at: string
}

export type PersonaPatch = Partial<
  Pick<
    Persona,
    'name' | 'relation_to_user' | 'call_user_as' | 'birth_year' | 'hometown' | 'occupation' | 'dialect'
  >
>

/** 创建人物时随请求提交的授权声明（文案版本号由后端 consent-text 提供） */
export interface ConsentInput {
  subject_type: ConsentSubject
  accepted_text_version: string
  not_public_figure_confirmed: boolean
}

/** GET /setup/consent-text：授权文案由前端展示，版本号随授权一并回传 */
export interface ConsentText {
  version: string
  text: string
}

export interface QuickPersonaInput {
  name: string
  relation_to_user: string
  call_user_as: string
  tags: string[]
  catchphrase?: string
  consent: ConsentInput
}

/** 未成年人模式下关系字段只允许这些值 */
export const MINOR_RELATIONS = ['朋友', '老师', '同学', '虚构角色'] as const

export interface Trait {
  id: string
  persona_id: string
  kind: TraitKind
  text: string
  source_type: SourceType
  confirmed: boolean
}

export interface LifeEvent {
  id?: string
  persona_id?: string
  when_text?: string | null
  year_from?: number | null
  year_to?: number | null
  place?: string | null
  people?: string[]
  summary: string
  emotion?: string | null
  importance?: number
  source_type: SourceType
  source_ref?: string | null
  confidence?: number
  confirmed: boolean
}

export type LifeEventInput = Omit<LifeEvent, 'id' | 'persona_id'>

export interface ConsentRecord {
  id: string
  persona_id: string
  subject_type: ConsentSubject
  statement_text: string
  accepted_text_version?: string | null
  evidence_path?: string | null
  recorded_at: string
  revoked_at?: string | null
}

export interface PersonaVersion {
  id: string
  persona_id: string
  version: number
  created_at: string
  reason?: string | null
}

export interface Conversation {
  id: string
  persona_id: string
  user_id: string
  title?: string | null
  summary?: string | null
  created_at: string
}

export interface Message {
  id: string
  conversation_id: string
  role: 'user' | 'assistant' | 'system'
  content: string
  emotion?: string | null
  events?: MessageEvents | null
  created_at: string
}

/** 助手消息的元信息（后端持久化在 message.events，历史消息同样带有） */
export interface MessageEvents {
  reply_mode?: ReplyMode
  crisis?: boolean
  [key: string]: unknown
}

export interface SendMessageResult {
  user_message: Message
  assistant_message: Message
  reply_mode: ReplyMode
  candidates: LifeEvent[]
  crisis: boolean
  ai_label: string
}

/** “记错了”要纠正的对象：人物的经历，还是关于用户的事实 */
export type FeedbackTarget = 'persona_event' | 'user_fact'

export type FeedbackInput =
  | { kind: 'not_like_him'; note?: string }
  | { kind: 'wrong_fact'; target: FeedbackTarget; correct_text?: string }

export interface ProviderRequires {
  gpu: boolean
  network: boolean
  license_note?: string
}

export interface ProviderInfo {
  name: string
  requires: ProviderRequires
}

export interface ProviderHealth {
  ok: boolean
  detail: string
  latency_ms: number | null
}

export interface HealthItem extends ProviderHealth {
  name: string
  requires: ProviderRequires
}

export type HealthReport = Record<string, HealthItem>

export type AgeGroup = 'adult' | 'minor'

export interface SetupStatus {
  configured: boolean
  declaration_done: boolean
  mode: SetupMode
  /** 当前年龄声明；未声明时为空 */
  age_group?: AgeGroup | null
  minor_mode?: boolean
}

export interface Hardware {
  gpu: string | null
  vram_gb: number | null
  cpu_cores: number
  ram_gb: number
  recommended_mode: SetupMode
}

export type ProviderLists = Record<ProviderKind, ProviderInfo[]>

export interface SetupConfig {
  llm_provider?: string
  llm_base_url?: string
  llm_api_key?: string
  llm_model?: string
  tts_provider?: string
  asr_provider?: string
  embedding_provider?: string
  data_dir?: string
}

export interface Declaration {
  age_group: AgeGroup
  agreed: boolean
  /** 未成年人必填 */
  emergency_contact?: string
  /** 已声明为未成年人后改回成人时必须为 true（二次确认） */
  confirm_downgrade?: boolean
}

/** POST /setup/cloud-consent：逐项记录发往第三方的数据类别 */
export interface CloudConsentInput {
  provider_kind: ProviderKind
  host: string
  data_categories: string[]
}

/** DELETE /data 需要的确认短语 */
export const CLEAR_DATA_PHRASE = '清空全部数据'

export interface ClearDataInput {
  confirm: string
}
