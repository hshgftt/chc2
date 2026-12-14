import { reactive } from 'vue'

/** 目录树加载到的名字缓存：只为了面包屑能显示人话，不参与业务 */
export const navNames = reactive<{
  platforms: Record<string, string>
  projects: Record<string, string>
  subs: Record<string, string>
}>({ platforms: {}, projects: {}, subs: {} })

export const PLATFORM_PAGES = [
  { key: 'platform-basic', label: '基本信息' },
  { key: 'platform-target', label: '平台目标' },
  { key: 'platform-system-parts', label: '系统&零部件性能目标' },
  { key: 'platform-sim-basic', label: '基础性能仿真设计' },
  { key: 'platform-sim-ext', label: '拓展性能仿真设计' },
  { key: 'platform-virtual-tuning', label: '虚拟调校' },
  { key: 'platform-real-vehicle', label: '实车验证' },
  { key: 'platform-docs', label: '体系文件' },
]

export const pageLabel = (key: string) => PLATFORM_PAGES.find((p) => p.key === key)?.label ?? '页面'