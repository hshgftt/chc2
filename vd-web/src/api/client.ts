/** 极简 API 客户端：一个 fetch 包装，统一错误提示与假登录头。
 *
 *  不用 axios 的理由：这里只需要 get/put/post/patch，fetch 足够；
 *  真需要拦截器（token 刷新、并发去重）时再加，不要提前抽象。
 */

import { pinia } from '@/stores'
import { useAuthStore } from '@/stores/auth'

const BASE = '/api/v1'

export class ApiError extends Error {
  status: number
  detail: unknown
  constructor(status: number, detail: unknown) {
    super(typeof detail === 'string' ? detail : `请求失败（${status}）`)
    this.status = status
    this.detail = detail
  }
}

/** 开发期假登录：后端用 X-User-Id 认人，接 OIDC 后换成 Authorization 即可 */
const userId = () => useAuthStore(pinia).userId

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    method,
    headers: {
      'Content-Type': 'application/json',
      'X-User-Id': userId(),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  })

  if (!res.ok) {
    let detail: unknown = res.statusText
    try {
      detail = (await res.json()).detail ?? detail
    } catch {
      /* 后端 500 时可能不是 JSON */
    }
    throw new ApiError(res.status, detail)
  }
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

export const api = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, body),
  put: <T>(path: string, body?: unknown) => request<T>('PUT', path, body),
  patch: <T>(path: string, body?: unknown) => request<T>('PATCH', path, body),
  del: <T>(path: string) => request<T>('DELETE', path),
}