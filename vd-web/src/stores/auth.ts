import { defineStore } from 'pinia'

const STORAGE_KEY = 'vd.userId'

function readStored(): string {
  try {
    return window.localStorage.getItem(STORAGE_KEY) ?? '10000'
  } catch {
    return '10000'
  }
}

/** 开发期假登录：后端用 X-User-Id 认人，接 OIDC 后换成 token 即可（只改 api/client 与这里） */
export const useAuthStore = defineStore('auth', {
  state: () => ({
    userId: readStored(),
  }),
  actions: {
    setUser(id: string) {
      this.userId = id
      try {
        window.localStorage.setItem(STORAGE_KEY, id)
      } catch {
        /* 隐私模式忽略 */
      }
    },
  },
})