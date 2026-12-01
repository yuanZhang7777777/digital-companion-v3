// 统一的 HTTP 封装：错误统一转为带中文提示的 ApiError

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

type Method = 'GET' | 'POST' | 'PATCH' | 'DELETE'

/** 从后端 {"detail": ...} 中取出可读文本 */
export function extractDetail(data: unknown, fallback: string): string {
  if (data && typeof data === 'object' && 'detail' in data) {
    const detail = (data as { detail: unknown }).detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) {
      return detail
        .map((d) => (d && typeof d === 'object' && 'msg' in d ? String(d.msg) : String(d)))
        .join('；')
    }
  }
  return fallback
}

export async function request<T>(method: Method, path: string, body?: unknown): Promise<T> {
  if (import.meta.env.VITE_USE_MOCK === '1') {
    const { mockRequest } = await import('./mock')
    return mockRequest(method, path, body) as Promise<T>
  }

  let res: Response
  try {
    res = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError(0, '无法连接后端服务，请确认后端已启动（默认端口 8000）后重试。')
  }

  const text = await res.text()
  let data: unknown = null
  if (text) {
    try {
      data = JSON.parse(text)
    } catch {
      data = null
    }
  }
  if (!res.ok) {
    throw new ApiError(res.status, extractDetail(data, `请求失败（${res.status}），请稍后重试。`))
  }
  return data as T
}

export const get = <T>(path: string) => request<T>('GET', path)
export const post = <T>(path: string, body?: unknown) => request<T>('POST', path, body ?? {})
export const patch = <T>(path: string, body: unknown) => request<T>('PATCH', path, body)
export const del = <T>(path: string, body?: unknown) => request<T>('DELETE', path, body)
