import type { ConsentInput, ConsentSubject, ConsentText } from '@/api'

export const CONSENT_SUBJECT_LABELS: Record<ConsentSubject, string> = {
  self: '就是我本人',
  living_other: '在世的其他人，已取得本人同意',
  authorized_representative: '已取得有权人的授权',
}

export interface ConsentFormState {
  subject: ConsentSubject
  /** 已勾选授权声明 */
  agreed: boolean
  /** 已勾选“该对象不是公众人物” */
  notPublic: boolean
}

/** 只有文案已加载且两项都勾选才生成授权声明，否则返回 null（不允许提交） */
export function buildConsent(text: ConsentText | null, f: ConsentFormState): ConsentInput | null {
  if (!text || !text.version || !f.agreed || !f.notPublic) return null
  return {
    subject_type: f.subject,
    accepted_text_version: text.version,
    not_public_figure_confirmed: true,
  }
}
