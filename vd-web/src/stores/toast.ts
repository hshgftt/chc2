import { defineStore } from 'pinia'

export interface Toast {
  id: number
  text: string
  kind: 'ok' | 'err'
}

let seq = 0

/** 全局轻提示：成功 2 秒自动消失，失败留 4 秒方便读原因。 */
export const useToastStore = defineStore('toast', {
  state: () => ({
    toasts: [] as Toast[],
  }),
  actions: {
    push(text: string, kind: Toast['kind'] = 'ok') {
      const id = ++seq
      this.toasts = [...this.toasts, { id, text, kind }]
      window.setTimeout(() => {
        this.toasts = this.toasts.filter((t) => t.id !== id)
      }, kind === 'ok' ? 2000 : 4000)
    },
    dismiss(id: number) {
      this.toasts = this.toasts.filter((t) => t.id !== id)
    },
  },
})