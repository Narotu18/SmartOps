export const navigationGroups = [
  {
    title: '资源管理',
    items: [
      { path: '/dashboard', title: '概览', icon: 'dashboard' },
      { path: '/clusters', title: '集群管理', icon: 'clusters' },
      { path: '/nodes', title: '节点管理', icon: 'nodes' },
    ],
  },
  {
    title: '监控中心',
    items: [
      { path: '/collect-policies', title: '采集模板', icon: 'template' },
      { path: '/alerts', title: '告警管理', icon: 'alerts' },
      { path: '/risk-rules', title: '风险规则', icon: 'rules' },
    ],
  },
  {
    title: '智能助手',
    items: [
      { path: '/ai-analysis', title: '智能分析', icon: 'analysis' },
      { path: '/ai-knowledge', title: '知识库', icon: 'knowledge' },
      { path: '/ai-settings', title: '模型配置', icon: 'models' },
    ],
  },
  {
    title: '系统',
    items: [
      { path: '/system-settings', title: '系统设置', icon: 'settings' },
    ],
  },
]

export const navigation = navigationGroups.flatMap((group) => group.items)

export function safeRedirect(value) {
  return typeof value === 'string' && /^\/(?!\/)/.test(value) && !value.includes('\\') && !value.startsWith('/login')
    ? value
    : '/dashboard'
}
