import { defineStore } from 'pinia'
import { api } from '@/api/client'
import type { Permissions, ScopeType, UserAccount } from '@/api/types'

const STORAGE_KEY = 'vd.userId'

function readStored(): string {
  try {
    return window.localStorage.getItem(STORAGE_KEY) ?? '10000'
  } catch {
    return '10000'
  }
}

/**
 * 假登录 + 权限缓存（Pinia）。
 * - userId 存工号（employee_no），请求头 X-User-Id 原样带给后端；
 * - users：GET /users 一次加载，页头切换用户用；
 * - permissions：按 scope_type:scope_id 缓存 GET /permissions 结果，页面据此决定能不能编辑/提交/审批。
 *   切换用户时清空缓存，避免看到上一个人的权限。
 */
export const useAuthStore = defineStore('auth', {
  state: () => ({
    userId: readStored(),
    users: [] as UserAccount[],
    permissions: {} as Record<string, Permissions>,
    loadingPerm: {} as Record<string, boolean>,
  }),
  getters: {
    currentUser(s): UserAccount | null {
      return s.users.find((u) => u.employee_no === s.userId) ?? null
    },
    /** 当前用户的 id（切换用户后用于判断审批单是否本人提交等） */
    currentUserId(s): string {
      return s.users.find((u) => u.employee_no === s.userId)?.id ?? ''
    },
    isAdmin(s): boolean {
      // 优先看当前用户自己加载到的权限结果；还没拉过权限时用 /users 里的 is_admin 兜底
      const self = Object.values(s.permissions).find((p) => p.employee_no === s.userId)
      if (self) return self.is_admin
      return s.users.find((u) => u.employee_no === s.userId)?.is_admin ?? false
    },
  },
  actions: {
    setUser(id: string) {
      if (this.userId === id) return
      this.userId = id
      this.permissions = {}
      try {
        window.localStorage.setItem(STORAGE_KEY, id)
      } catch {
        /* 隐私模式忽略 */
      }
    },
    async loadUsers(force = false): Promise<UserAccount[]> {
      if (!this.users.length || force) this.users = await api.get<UserAccount[]>('/users')
      return this.users
    },
    /** 取某作用域下当前用户的权限（缓存；force=true 强制刷新） */
    async loadPermissions(scopeType: ScopeType, scopeId: string, force = false): Promise<Permissions | null> {
      if (!scopeId) return null
      const key = `${scopeType}:${scopeId}`
      if (!force && this.permissions[key]) return this.permissions[key]
      if (this.loadingPerm[key]) {
        // 并发去重：等同一个请求回来后再读缓存
        for (let i = 0; i < 40 && this.loadingPerm[key]; i += 1) {
          await new Promise((r) => setTimeout(r, 25))
        }
        return this.permissions[key] ?? null
      }
      this.loadingPerm = { ...this.loadingPerm, [key]: true }
      try {
        const perm = await api.get<Permissions>(
          `/permissions?scope_type=${encodeURIComponent(scopeType)}&scope_id=${encodeURIComponent(scopeId)}`,
        )
        this.permissions = { ...this.permissions, [key]: perm }
        return perm
      } catch {
        return null
      } finally {
        const next = { ...this.loadingPerm }
        delete next[key]
        this.loadingPerm = next
      }
    },
    permOf(scopeType: ScopeType, scopeId: string): Permissions | null {
      return this.permissions[`${scopeType}:${scopeId}`] ?? null
    },
    clearPermissions() {
      this.permissions = {}
    },
  },
})