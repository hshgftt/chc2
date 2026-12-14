import { ref } from 'vue'

export interface Toast {
  id: number
  text: string
  kind: 'ok' | 'err'
}

export const toasts = ref<Toast[]>([])
let seq = 0

/** 全局轻提示：成功 2 秒自动消失，失败留 4 秒方便读原因。 */
export function useToast() {
  function push(text: string, kind: Toast['kind'] = 'ok') {
    const id = ++seq
    toasts.value = [...toasts.value, { id, text, kind }]
    window.setTimeout(() => {
      toasts.value = toasts.value.filter((t) => t.id !== id)
    }, kind === 'ok' ? 2000 : 4000)
  }
  return { toasts, push }
}