import type { AgeGroup, Declaration } from '@/api'

export interface DeclarationForm {
  age_group: AgeGroup
  agreed: boolean
  emergency_contact: string
}

/** 生成年龄声明请求体；不满足条件时返回中文错误，不发请求 */
export function buildDeclaration(
  f: DeclarationForm,
  opts: { confirmDowngrade?: boolean } = {},
): { ok: true; value: Declaration } | { ok: false; error: string } {
  if (!f.agreed) return { ok: false, error: '请先阅读并同意用户协议。' }
  if (f.age_group === 'minor') {
    const contact = f.emergency_contact.trim()
    if (!contact) {
      return { ok: false, error: '未成年人需要填写紧急联系人（监护人或可信任的成年人）。' }
    }
    return { ok: true, value: { age_group: 'minor', agreed: true, emergency_contact: contact } }
  }
  const value: Declaration = { age_group: 'adult', agreed: true }
  if (opts.confirmDowngrade) value.confirm_downgrade = true
  return { ok: true, value }
}
