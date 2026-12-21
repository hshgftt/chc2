import { createRouter, createWebHistory } from 'vue-router'

/**
 * 路由与《最新需求说明》的目录树一一对应：
 *   车型看板            /dashboard
 *   平台开发 → 平台 → 8 页 /platform/:platformId/:pageKey
 *   车型开发 → 项目 → 开发策划 / 目标定义
 */
export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/dashboard' },
    { path: '/dashboard', name: 'dashboard', component: () => import('@/views/DashboardView.vue') },
    {
      path: '/platform/:platformId/:pageKey',
      name: 'platform-page',
      component: () => import('@/views/PlatformPageView.vue'),
      props: true,
    },
    {
      path: '/p/:projectId/planning',
      name: 'planning',
      component: () => import('@/views/PlanningView.vue'),
      props: true,
    },
    {
      path: '/s/:subId/target',
      name: 'target',
      component: () => import('@/views/TargetDefinitionView.vue'),
      props: true,
    },
    { path: '/projects', name: 'projects', component: () => import('@/views/ProjectListView.vue') },
    { path: '/approvals', name: 'approvals', component: () => import('@/views/ApprovalsView.vue') },
    { path: '/s/:subId/modules', name: 'modules', component: () => import('@/views/PlatformModulesView.vue'), props: true },
    { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
  ],
})