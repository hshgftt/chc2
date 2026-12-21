import { defineStore } from 'pinia'
import { api } from '@/api/client'
import type { NotificationItem } from '@/api/types'

/**
 * 通知中心（Pinia）：站内信落库即送达（后端 status=sent），未读 = read_at 为空。
 * 页头铃铛读这里的 unread；App 定时刷新（60s）并在打开面板时再刷一次。
 */
export const useNotifyStore = defineStore('notify', {
  state: () => ({
    items: [] as NotificationItem[],
    unread: 0,
    loading: false,
    loaded: false,
  }),
  actions: {
    async load(unreadOnly = false): Promise<void> {
      this.loading = true
      try {
        const qs = unreadOnly ? '?unread=true&limit=100' : '?limit=60'
        const res = await api.get<{ items: NotificationItem[]; unread: number }>(`/notifications${qs}`)
        this.items = res.items
        this.unread = res.unread
        this.loaded = true
      } catch {
        /* 通知失败不挡主流程 */
      } finally {
        this.loading = false
      }
    },
    async markRead(id: string): Promise<void> {
      const row = this.items.find((n) => n.id === id)
      if (row && !row.read_at) {
        await api.post(`/notifications/${id}/read`)
        row.read_at = new Date().toISOString()
        this.unread = Math.max(0, this.unread - 1)
      }
    },
    async markAllRead(): Promise<void> {
      if (!this.unread) return
      await api.post('/notifications/read-all')
      for (const row of this.items) if (!row.read_at) row.read_at = new Date().toISOString()
      this.unread = 0
    },
    reset() {
      this.items = []
      this.unread = 0
      this.loaded = false
    },
  },
})