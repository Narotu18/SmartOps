import { createRouter, createWebHistory } from 'vue-router'
import { readSession } from '../utils/session.js'
import { setUnauthorizedHandler } from '../utils/request.js'

const routes = [
  {
    path: '/login',
    name: 'login',
    component: () => import('../views/Login.vue'),
    meta: { public: true, title: '登录' },
  },
  {
    path: '/',
    component: () => import('../layouts/AppLayout.vue'),
    children: [
      { path: '', redirect: '/dashboard' },
      {
        path: 'dashboard',
        name: 'dashboard',
        component: () => import('../views/Dashboard.vue'),
        meta: { title: '概览' },
      },
      {
        path: 'clusters',
        name: 'clusters',
        component: () => import('../views/Clusters.vue'),
        meta: { title: '集群管理' },
      },
      {
        path: 'nodes',
        name: 'nodes',
        component: () => import('../views/Nodes.vue'),
        meta: { title: '节点管理' },
      },
      {
        path: 'nodes/:id(\\d+)',
        name: 'node-detail',
        component: () => import('../views/NodeDetail.vue'),
        meta: { title: '节点详情' },
      },
      {
        path: 'collect-policies',
        name: 'collect-policies',
        component: () => import('../views/CollectPolicies.vue'),
        meta: { title: '采集模板' },
      },
      {
        path: 'alerts',
        name: 'alerts',
        component: () => import('../views/Alerts.vue'),
        meta: { title: '告警管理' },
      },
      {
        path: 'risk-rules',
        name: 'risk-rules',
        component: () => import('../views/RiskRules.vue'),
        meta: { title: '风险规则' },
      },
      {
        path: 'ai-analysis',
        name: 'ai-analysis',
        component: () => import('../views/AiAnalysis.vue'),
        meta: { title: '智能分析' },
      },
      {
        path: 'ai-knowledge',
        name: 'ai-knowledge',
        component: () => import('../views/AiKnowledge.vue'),
        meta: { title: '知识库' },
      },
      {
        path: 'ai-settings',
        name: 'ai-settings',
        component: () => import('../views/AiSettings.vue'),
        meta: { title: '模型配置' },
      },
      {
        path: 'system-settings',
        name: 'system-settings',
        component: () => import('../views/SystemSettings.vue'),
        meta: { title: '系统设置' },
      },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/dashboard' },
]

const router = createRouter({ history: createWebHistory(), routes })

router.beforeEach((to) => {
  const authenticated = Boolean(readSession())
  if (!to.meta.public && !authenticated) {
    return { path: '/login', query: { redirect: to.fullPath } }
  }
  if (to.path === '/login' && authenticated) {
    return { path: '/dashboard' }
  }
  return true
})

router.afterEach((to) => {
  document.title = to.meta.title ? `${to.meta.title} · SmartOps` : 'SmartOps'
})

setUnauthorizedHandler(() => {
  const current = router.currentRoute.value
  if (current.path !== '/login') {
    void router.replace({ path: '/login', query: { redirect: current.fullPath } })
  }
})

export default router
