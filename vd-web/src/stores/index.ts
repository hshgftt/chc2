import { createPinia } from 'pinia'

/** 全局唯一 Pinia 实例：main.ts 安装，非组件模块（如 api/client）也能拿到同一份状态 */
export const pinia = createPinia()