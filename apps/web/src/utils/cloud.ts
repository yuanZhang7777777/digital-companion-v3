// 云端同意：判断服务地址是否为本机，并生成需要逐项告知的发送目标
import type { CloudConsentInput } from '@/api'

/** 从服务地址取主机名；无法解析时原样返回（按云端处理，更保守） */
export function hostOf(url: string): string {
  const raw = url.trim()
  if (!raw) return ''
  try {
    return new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(raw) ? raw : `http://${raw}`).hostname
  } catch {
    return raw
  }
}

/** 本机地址：localhost、127.0.0.0/8、::1 */
export function isLocalHost(host: string): boolean {
  const h = host.toLowerCase().replace(/^\[|\]$/g, '')
  return h === 'localhost' || h === '::1' || /^127(\.\d{1,3}){3}$/.test(h)
}

/** 聊天与人物档案会发往云端的数据类别（供后端留存） */
export const LLM_DATA_CATEGORIES = ['chat_content', 'persona_profile']
export const EMBEDDING_DATA_CATEGORIES = ['persona_profile', 'life_events']

export interface CloudFormState {
  llm_provider: string
  llm_base_url: string
  embedding_provider: string
}

/**
 * 需要用户同意的云端发送目标。echo/hash 演示模式和本机地址不产生目标；
 * Embedding 复用 LLM 地址，所以非 hash 的 Embedding 会把档案文本发往同一主机。
 */
export function cloudTargets(form: CloudFormState): CloudConsentInput[] {
  if (form.llm_provider === 'echo') return []
  const host = hostOf(form.llm_base_url)
  if (!host || isLocalHost(host)) return []
  const targets: CloudConsentInput[] = [
    { provider_kind: 'llm', host, data_categories: LLM_DATA_CATEGORIES },
  ]
  if (form.embedding_provider !== 'hash') {
    targets.push({ provider_kind: 'embedding', host, data_categories: EMBEDDING_DATA_CATEGORIES })
  }
  return targets
}
