import { describe, expect, it } from 'vitest'
import { cloudTargets, hostOf, isLocalHost } from './cloud'

describe('云端同意目标', () => {
  it('本机地址与 echo 演示模式不需要云端同意', () => {
    const base = { embedding_provider: 'hash' }
    const cloudUrl = 'https://api.x.com/v1'
    expect(cloudTargets({ ...base, llm_provider: 'echo', llm_base_url: cloudUrl })).toEqual([])
    for (const url of [
      'http://127.0.0.1:11434/v1',
      'http://localhost:11434/v1',
      'http://[::1]:8000/v1',
    ]) {
      expect(cloudTargets({ ...base, llm_provider: 'openai_compat', llm_base_url: url })).toEqual([])
    }
  })

  it('非本机地址产生 LLM 目标，向量模型非 hash 时再加 Embedding', () => {
    const llm = { llm_provider: 'openai_compat', llm_base_url: 'https://api.deepseek.com/v1' }
    const only = cloudTargets({ ...llm, embedding_provider: 'hash' })
    expect(only).toHaveLength(1)
    expect(only[0]).toMatchObject({ provider_kind: 'llm', host: 'api.deepseek.com' })
    expect(only[0].data_categories).toContain('persona_profile')
    const both = cloudTargets({ ...llm, embedding_provider: 'openai_compat' })
    expect(both.map((t) => t.provider_kind)).toEqual(['llm', 'embedding'])
  })

  it('主机名解析：缺协议、带端口；仿冒本机的域名按云端处理', () => {
    expect(hostOf('api.example.com/v1')).toBe('api.example.com')
    expect(hostOf('https://api.example.com:8443/v1')).toBe('api.example.com')
    expect(isLocalHost('127.0.0.1')).toBe(true)
    expect(isLocalHost('127.evil.com')).toBe(false)
    expect(isLocalHost('localhost.evil.com')).toBe(false)
    expect(
      cloudTargets({ llm_provider: 'openai_compat', llm_base_url: '', embedding_provider: 'hash' }),
    ).toEqual([])
  })
})
