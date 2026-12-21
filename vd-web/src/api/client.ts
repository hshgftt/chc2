/** 极简 API 客户端：一个 fetch 包装，统一错误提示与假登录头。
 *
 *  不用 axios 的理由：这里只需要 get/put/post/patch/delete，fetch 足够；
 *  真需要拦截器（token 刷新、并发去重）时再加，不要提前抽象。
 */

import { pinia } from '@/stores'
import { useAuthStore } from '@/stores/auth'
import type { ConflictItem } from './types'

const BASE = '/api/v1'

export class ApiError extends Error {
  status: number
  detail: unknown
  /** 后端业务错误码，如 FORBIDDEN / REVISION_LOCKED / STALE_VERSION / SELF_APPROVAL_FORBIDDEN */
  code: string | null
  /** 409 STALE_VERSION 的冲突明细 */
  conflicts: ConflictItem[]
  /** 响应体原始 JSON（可能含 extra 字段） */
  body: Record<string, unknown> | null
  constructor(status: number, detail: unknown, body: Record<string, unknown> | null = null) {
    super(typeof detail === 'string' ? detail : `请求失败（${status}）`)
    this.status = status
    this.detail = detail
    this.body = body
    this.code = typeof body?.code === 'string' ? (body.code as string) : null
    this.conflicts = Array.isArray(body?.conflicts) ? (body.conflicts as ConflictItem[]) : []
  }
}

export const isApiError = (e: unknown): e is ApiError => e instanceof ApiError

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
    let parsed: Record<string, unknown> | null = null
    try {
      const json = await res.json()
      if (json && typeof json === 'object') {
        parsed = json as Record<string, unknown>
        detail = (json as { detail?: unknown }).detail ?? detail
      }
    } catch {
      /* 后端 500 时可能不是 JSON */
    }
    throw new ApiError(res.status, detail, parsed)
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