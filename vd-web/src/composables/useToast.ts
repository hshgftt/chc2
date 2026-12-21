import { useToastStore } from '@/stores/toast'

export type { Toast } from '@/stores/toast'

/** 兼容入口：全局轻提示状态在 Pinia 的 toast store 里，组件用 `const toast = useToast()` 即可 */
export const useToast = () => useToastStore()