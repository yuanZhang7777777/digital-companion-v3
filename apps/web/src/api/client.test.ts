import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, del, extractDetail, request } from './client'

function mockFetch(status: number, body: unknown) {
  const fn = vi.fn().mockResolvedValue(
    new Response(body === null ? '' : JSON.stringify(body), { status }),
  )
  vi.stubGlobal('fetch', fn)
  return fn
}

afterEach(() => vi.unstubAllGlobals())

describe('api client', () => {
  it('成功时解析 JSON 并带上 /api 前缀与请求体', async () => {
    const fn = mockFetch(200, { ok: true })
    const res = await request<{ ok: boolean }>('POST', '/setup/config', { a: 1 })
    expect(res.ok).toBe(true)
    const [url, init] = fn.mock.calls[0]
    expect(url).toBe('/api/setup/config')
    expect(init.method).toBe('POST')
    expect(init.body).toBe('{"a":1}')
  })

  it('错误时抛出带后端 detail 的 ApiError', async () => {
    mockFetch(403, { detail: '未成年人模式下不能创建亲属类人物' })
    await expect(request('POST', '/personas/quick', {})).rejects.toMatchObject({
      status: 403,
      message: '未成年人模式下不能创建亲属类人物',
    })
  })

  it('网络不通时给出中文提示', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('fail')))
    const err = (await request('GET', '/health').catch((e: unknown) => e)) as ApiError
    expect(err).toBeInstanceOf(ApiError)
    expect(err.message).toContain('无法连接后端')
  })

  it('extractDetail 兼容校验错误数组', () => {
    expect(extractDetail({ detail: [{ msg: '必填' }, { msg: '太长' }] }, 'x')).toBe('必填；太长')
    expect(extractDetail(null, '默认')).toBe('默认')
  })

  it('DELETE 可携带确认短语请求体', async () => {
    const fn = mockFetch(200, { ok: true })
    await del('/data', { confirm: '清空全部数据' })
    const [url, init] = fn.mock.calls[0]
    expect(url).toBe('/api/data')
    expect(init.method).toBe('DELETE')
    expect(init.body).toBe('{"confirm":"清空全部数据"}')
  })
})
