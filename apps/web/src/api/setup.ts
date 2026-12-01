import { get, post } from './client'
import type {
  CloudConsentInput,
  ConsentText,
  Declaration,
  Hardware,
  HealthReport,
  ProviderHealth,
  ProviderKind,
  ProviderLists,
  SetupConfig,
  SetupStatus,
} from './types'

export const getHealth = () => get<HealthReport>('/health')
export const getSetupStatus = () => get<SetupStatus>('/setup/status')
export const getHardware = () => get<Hardware>('/setup/hardware')
export const getProviders = () => get<ProviderLists>('/setup/providers')

/** 保存配置；响应中的 api_key 会被后端替换为 "***" */
export const saveConfig = (config: SetupConfig) =>
  post<SetupConfig>('/setup/config', config)

export const testProvider = (kind: ProviderKind, name: string, config?: SetupConfig) =>
  post<ProviderHealth>('/setup/test-provider', { kind, name, config })

export const submitDeclaration = (declaration: Declaration) =>
  post<unknown>('/setup/declaration', declaration)

/** 授权文案与版本号（创建人物时由前端展示，版本号随 consent 回传） */
export const getConsentText = () => get<ConsentText>('/setup/consent-text')

/** 选择非本机的云端地址后，逐项记录同意 */
export const submitCloudConsent = (input: CloudConsentInput) =>
  post<unknown>('/setup/cloud-consent', input)
