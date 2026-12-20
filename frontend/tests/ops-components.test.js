import { beforeEach, describe, expect, it, vi } from 'vitest'
import { reactive } from 'vue'
import { mount, flushPromises } from '@vue/test-utils'
import ElementPlus from 'element-plus'
import { createPinia } from 'pinia'
import Dashboard from '../src/views/Dashboard.vue'
import Nodes from '../src/views/Nodes.vue'
import OverviewTab from '../src/components/node-tabs/OverviewTab.vue'
import MetricsTab from '../src/components/node-tabs/MetricsTab.vue'
import RaidTab from '../src/components/node-tabs/RaidTab.vue'
import ServicesTab from '../src/components/node-tabs/ServicesTab.vue'
import KernelEventsTab from '../src/components/node-tabs/KernelEventsTab.vue'
import CollectRunsTab from '../src/components/node-tabs/CollectRunsTab.vue'
import RiskEventsTab from '../src/components/node-tabs/RiskEventsTab.vue'
import * as api from '../src/api/ops.js'
import request from '../src/utils/request.js'
import NodeRiskIndicators from '../src/components/nodes/NodeRiskIndicators.vue'

vi.mock('../src/api/ops.js', () => ({
  getDashboardSummary: vi.fn(), getMonitorHealth: vi.fn(), listClusters: vi.fn(), listNodes: vi.fn(),
  getNodeOverview: vi.fn(), getNodeMetrics: vi.fn(), getNodeRaid: vi.fn(),
  listNodeServices: vi.fn(), listNodeKernelEvents: vi.fn(), listNodeCollectRuns: vi.fn(), listNodeRiskEvents: vi.fn(),
  listNodeCollectRunItems: vi.fn(), listNodeIpmiEvents: vi.fn(), getCollectPreview: vi.fn(), getCollectCatalog: vi.fn(),
  listCollectPolicies: vi.fn(), createCollectPolicy: vi.fn(), updateCollectPolicy: vi.fn(),
  ensureDefaultCollectPolicy: vi.fn(), listCustomCollectItems: vi.fn(), createCustomCollectItem: vi.fn(),
  updateCustomCollectItem: vi.fn(), deleteCustomCollectItem: vi.fn(), getCollectScheduler: vi.fn(),
  updateBuiltinCollectItem: vi.fn(), resetBuiltinCollectItem: vi.fn(),
  batchUpdateNodes: vi.fn(), batchCollectNodes: vi.fn(), listNodeCustomOutputs: vi.fn(),
}))
const navigation = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn(), route: null }))
vi.mock('vue-router', () => ({
  useRouter: () => ({ push: navigation.push, replace: navigation.replace }),
  useRoute: () => navigation.route,
}))
vi.mock('../src/utils/request.js', () => ({ default: { get: vi.fn() } }))
const global = () => ({ plugins: [ElementPlus, createPinia()] })

beforeEach(() => {
  vi.resetAllMocks()
  navigation.route = reactive({ query: {} })
  navigation.replace.mockImplementation(({ query }) => {
    navigation.route.query = query
    return Promise.resolve()
  })
  api.listClusters.mockResolvedValue({ items: [], total: 0 })
  api.listNodes.mockResolvedValue({ items: [], total: 0 })
  api.getMonitorHealth.mockResolvedValue({ environments: [], stale_factor: 3, attention_limit: 10 })
  api.getCollectScheduler.mockResolvedValue({ enabled: false, tick_sec: 15 })
})

describe('页面基础渲染', () => {
  it('大盘空态', async () => {
    api.getDashboardSummary.mockResolvedValue(null)
    const wrapper = mount(Dashboard, { global: global() })
    await flushPromises()
    expect(wrapper.find('.el-empty').exists()).toBe(true)
    wrapper.unmount()
  })
  it('节点列表使用真实分页契约', async () => {
    api.listClusters.mockResolvedValue({ items: [], total: 0 })
    api.listNodes.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 20 })
    const wrapper = mount(Nodes, { global: global() })
    await flushPromises()
    expect(api.listNodes).toHaveBeenLastCalledWith({ page: 1, page_size: 20 })
    expect(wrapper.text()).toContain('暂无节点数据')
    wrapper.unmount()
  })
})

describe('大盘集群卡片', () => {
  const summary = { clusters_total: 2, nodes_total: 3, risk_nodes: 1, active_risk_events: 9 }
  const cluster = { id: 7, name: '生产集群', cluster_code: 'prod-7', env: 'prod', status: true }
  const clusterSummary = {
    cluster_id: 7, total_nodes: 3, online_nodes: 2, offline_nodes: 1, unknown_nodes: 0,
    monitored_nodes: 3, risk_nodes: 1, active_risk_events: 9, cpu_cores_total: 24,
    mem_total_kb: 1048576,
  }

  it('按集群汇总区分节点数、风险节点数、事件数并支持点击及键盘跳转', async () => {
    api.getDashboardSummary.mockResolvedValue(summary)
    api.listClusters.mockResolvedValue({ items: [cluster], total: 1 })
    request.get.mockResolvedValue(clusterSummary)
    const wrapper = mount(Dashboard, { global: global() })
    await flushPromises()
    expect(request.get).toHaveBeenCalledWith('/clusters/7/summary')
    const card = wrapper.get('.cluster-card')
    const values = card.findAll('.el-descriptions__content').map((cell) => cell.text())
    expect(values).toEqual(['3', '3', '2', '1', '0', '1', '9'])
    expect(card.text()).toContain('生产集群')
    await card.trigger('click')
    expect(navigation.push).toHaveBeenLastCalledWith({ path: '/nodes', query: { cluster_id: 7 } })
    await card.trigger('keydown.enter')
    expect(navigation.push).toHaveBeenCalledTimes(2)
    wrapper.unmount()
  })

  it('汇总局部失败不伪造零值且保留其他集群及跳转', async () => {
    api.getDashboardSummary.mockResolvedValue(summary)
    api.listClusters.mockResolvedValue({ items: [cluster, { ...cluster, id: 8, name: '测试集群' }], total: 2 })
    request.get.mockImplementation((url) => url.includes('/7/')
      ? Promise.reject(new Error('汇总不可用')) : Promise.resolve(clusterSummary))
    const wrapper = mount(Dashboard, { global: global() })
    await flushPromises()
    const cards = wrapper.findAll('.cluster-card')
    expect(cards).toHaveLength(2)
    expect(cards[0].text()).toContain('汇总不可用')
    expect(cards[0].find('.cluster-summary').exists()).toBe(false)
    expect(cards[1].find('.cluster-summary').exists()).toBe(true)
    await cards[0].trigger('click')
    expect(navigation.push).toHaveBeenLastCalledWith({ path: '/nodes', query: { cluster_id: 7 } })
    wrapper.unmount()
  })

  it('读取全部集群分页，列表失败可单独重试', async () => {
    api.getDashboardSummary.mockResolvedValue(summary)
    api.listClusters.mockRejectedValueOnce(new Error('列表不可用'))
      .mockResolvedValueOnce({ items: [cluster], total: 101 })
      .mockResolvedValueOnce({ items: [{ ...cluster, id: 8 }], total: 101 })
    request.get.mockResolvedValue(clusterSummary)
    const wrapper = mount(Dashboard, { global: global() })
    await flushPromises()
    expect(wrapper.text()).toContain('集群卡片加载失败：列表不可用')
    await wrapper.get('.cluster-section button').trigger('click')
    await flushPromises()
    expect(api.listClusters).toHaveBeenLastCalledWith({ page: 2, page_size: 100 })
    expect(wrapper.findAll('.cluster-card')).toHaveLength(2)
    wrapper.unmount()
  })

  it('无集群使用空态', async () => {
    api.getDashboardSummary.mockResolvedValue(summary)
    const wrapper = mount(Dashboard, { global: global() })
    await flushPromises()
    expect(wrapper.get('.cluster-section').text()).toContain('暂无集群数据')
    wrapper.unmount()
  })
})

describe('环境监控健康面板', () => {
  it('展示环境健康统计并支持跳转异常节点', async () => {
    api.getDashboardSummary.mockResolvedValue({
      clusters_total: 1,
      nodes_total: 2,
      online_nodes: 0,
      offline_nodes: 0,
      unknown_nodes: 2,
      monitored_nodes: 2,
      risk_nodes: 0,
      active_risk_events: 0,
      risks_by_severity: { P0: 0, P1: 0, P2: 0, P3: 0 },
      collect_failed_last_24h: 0,
    })
    api.getMonitorHealth.mockResolvedValue({
      generated_at: '2026-11-30T00:00:00Z',
      stale_factor: 3,
      attention_limit: 10,
      environments: [
        {
          env: 'prod',
          cluster_count: 1,
          node_total: 2,
          monitored_nodes: 2,
          fresh_nodes: 1,
          stale_nodes: 0,
          never_collected_nodes: 1,
          collect_failed_nodes: 0,
          collect_failed_24h: 0,
          risk_nodes: 0,
          risks_by_severity: { P0: 0, P1: 0, P2: 0, P3: 0 },
          health: 'critical',
          attention_nodes: [
            {
              node_id: 11,
              hostname: 'node-11',
              ip: '192.0.2.11',
              cluster_id: 1,
              cluster_code: 'c1',
              cluster_name: 'c1',
              reason: 'never_collected',
              max_severity: null,
              last_collect_at: null,
              last_collect_status: null,
            },
          ],
        },
      ],
    })
    const wrapper = mount(Dashboard, { global: global() })
    await flushPromises()
    expect(wrapper.text()).toContain('生产环境')
    expect(wrapper.text()).toContain('从未采集')
    const item = wrapper.get('.attention-item')
    expect(item.text()).toContain('node-11')
    await item.trigger('click')
    expect(navigation.push).toHaveBeenLastCalledWith({ path: '/nodes/11' })
    wrapper.unmount()
  })
})

describe('节点路由筛选', () => {
  it('首次请求使用路由 cluster_id，翻页、刷新保留筛选，路由变化返回第一页', async () => {
    navigation.route.query = { cluster_id: '7' }
    api.listNodes.mockResolvedValue({ items: [], total: 55 })
    const wrapper = mount(Nodes, { global: global() })
    await flushPromises()
    expect(api.listNodes).toHaveBeenLastCalledWith({ cluster_id: 7, page: 1, page_size: 20 })
    const pagination = wrapper.findComponent({ name: 'ElPagination' })
    pagination.vm.$emit('current-change', 2)
    await flushPromises()
    expect(api.listNodes).toHaveBeenLastCalledWith({ cluster_id: 7, page: 2, page_size: 20 })
    await wrapper.get('.page-header button').trigger('click')
    await flushPromises()
    expect(api.listNodes).toHaveBeenLastCalledWith({ cluster_id: 7, page: 2, page_size: 20 })
    navigation.route.query = { cluster_id: '8' }
    await flushPromises()
    expect(api.listNodes).toHaveBeenLastCalledWith({ cluster_id: 8, page: 1, page_size: 20 })
    pagination.vm.$emit('size-change', 50)
    await flushPromises()
    expect(api.listNodes).toHaveBeenLastCalledWith({ cluster_id: 8, page: 1, page_size: 50 })
    navigation.route.query = {}
    await flushPromises()
    expect(api.listNodes).toHaveBeenLastCalledWith({ page: 1, page_size: 50 })
    wrapper.unmount()
  })

  it.each(['bad', '0', '-1', '1.5'])('无效 cluster_id %s 不传给后端', async (clusterId) => {
    navigation.route.query = { cluster_id: clusterId }
    const wrapper = mount(Nodes, { global: global() })
    await flushPromises()
    expect(api.listNodes).toHaveBeenLastCalledWith({ page: 1, page_size: 20 })
    wrapper.unmount()
  })

  it('查询及重置同步集群 query，保留其他 query 和 false 筛选', async () => {
    navigation.route.query = { cluster_id: '7', source: 'dashboard' }
    const wrapper = mount(Nodes, { global: global() })
    await flushPromises()
    const selects = wrapper.findAllComponents({ name: 'ElSelect' })
    selects[0].vm.$emit('update:modelValue', 8)
    selects[2].vm.$emit('update:modelValue', false)
    const buttons = wrapper.findAll('.filter-card button')
    await buttons.find((button) => button.text() === '查询').trigger('click')
    await flushPromises()
    expect(navigation.replace).toHaveBeenLastCalledWith({ query: { cluster_id: '8', source: 'dashboard' } })
    expect(api.listNodes).toHaveBeenLastCalledWith({ cluster_id: 8, monitor_enabled: false, page: 1, page_size: 20 })
    await buttons.find((button) => button.text() === '重置').trigger('click')
    await flushPromises()
    expect(navigation.replace).toHaveBeenLastCalledWith({ query: { source: 'dashboard' } })
    expect(api.listNodes).toHaveBeenLastCalledWith({ page: 1, page_size: 20 })
    wrapper.unmount()
  })

  it('表格读取独立总览指标且保留节点详情入口', async () => {
    api.listNodes.mockResolvedValue({ items: [{ id: 3, cluster_id: 7, hostname: 'node-3', status: 'online' }], total: 1 })
    api.getNodeOverview.mockResolvedValue({ latest_metrics: null, risks: { active_risk_events: 0 } })
    const wrapper = mount(Nodes, { global: global() })
    await flushPromises()
    expect(api.getNodeOverview).toHaveBeenCalledWith(3)
    expect(wrapper.findComponent(NodeRiskIndicators).exists()).toBe(true)
    await wrapper.findAll('button').find((button) => button.text() === '详情').trigger('click')
    expect(navigation.push).toHaveBeenLastCalledWith('/nodes/3')
    wrapper.unmount()
  })
})

describe('节点风险指标真实快照', () => {
  it('CPU 从 idle 计算、内存取 used_pct、磁盘取最大文件系统，并展示后端风险级别', async () => {
    api.getNodeOverview.mockResolvedValue({
      latest_metrics: {
        cpu: { idle_pct: '72.25' }, memory: { used_pct: '0' },
        filesystems: [{ mount_point: '/', used_pct: '25' }, { mount_point: '/data', used_pct: '95.10' }],
        disk_io: [{ util_pct: '100' }],
      },
      risks: { active_risk_events: 5, risks_by_severity: { P1: 2, P2: 3 } },
    })
    const wrapper = mount(NodeRiskIndicators, { props: { nodeId: 3 }, global: global() })
    await flushPromises()
    expect(wrapper.text()).toContain('27.75%')
    expect(wrapper.text()).toContain('0.00%')
    expect(wrapper.text()).toContain('95.10%')
    expect(wrapper.text()).not.toContain('100.00%')
    expect(wrapper.find('[title="最高文件系统使用率：/data"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('活跃风险事件5')
    expect(wrapper.text()).toContain('P1 2')
    expect(wrapper.text()).toContain('P2 3')
    wrapper.unmount()
  })

  it('缺失快照不当零值，失败显示错误，切换节点清除旧指标并保护竞态', async () => {
    let resolveOld
    api.getNodeOverview.mockImplementationOnce(() => new Promise((resolve) => { resolveOld = resolve }))
      .mockResolvedValueOnce({ latest_metrics: { cpu: { idle_pct: null, user_pct: '10' }, memory: null, filesystems: [] } })
      .mockRejectedValueOnce(new Error('总览不可用'))
    const wrapper = mount(NodeRiskIndicators, { props: { nodeId: 1 }, global: global() })
    expect(wrapper.text()).toContain('加载中')
    await wrapper.setProps({ nodeId: 2 })
    await flushPromises()
    expect(wrapper.findAll('.risk-value').slice(0, 3).map((item) => item.text())).toEqual(['—', '—', '—'])
    resolveOld({ latest_metrics: { cpu: { idle_pct: '0' } } })
    await flushPromises()
    expect(wrapper.text()).not.toContain('100.00%')
    await wrapper.setProps({ nodeId: 3 })
    await flushPromises()
    expect(wrapper.get('[title="总览不可用"]').text()).toBe('获取失败')
    wrapper.unmount()
  })
})

describe('七个 Tab 的空态与错误态', () => {
  const cases = [
    [OverviewTab, 'getNodeOverview', null],
    [MetricsTab, 'getNodeMetrics', { cpu: [], memory: [], disk_io: [], network: [] }],
    [RaidTab, 'getNodeRaid', { health: 'unknown', controllers: [] }],
    [ServicesTab, 'listNodeServices', { items: [], total: 0 }],
    [KernelEventsTab, 'listNodeKernelEvents', { items: [], total: 0 }],
    [CollectRunsTab, 'listNodeCollectRuns', { items: [], total: 0 }],
    [RiskEventsTab, 'listNodeRiskEvents', { items: [], total: 0 }],
  ]
  it.each(cases)('%s 加载成功后显示 el-empty', async (component, method, response) => {
    api[method].mockResolvedValue(response)
    const wrapper = mount(component, { props: { nodeId: 8 }, global: global() })
    await flushPromises()
    expect(api[method].mock.calls.at(-1)[0]).toBe(8)
    expect(wrapper.find('.el-empty').exists()).toBe(true)
    wrapper.unmount()
  })
  it.each(cases)('%s 请求失败显示明确错误', async (component, method) => {
    api[method].mockRejectedValue(new Error('服务不可用'))
    const wrapper = mount(component, { props: { nodeId: 8 }, global: global() })
    await flushPromises()
    expect(wrapper.find('.el-alert').text()).toContain('服务不可用')
    wrapper.unmount()
  })
})

describe('节点新增入口与刷新', () => {
  it('权限、集群回填、创建反馈及分页刷新', async () => {
    const { saveSession, clearSession } = await import('../src/utils/session.js')
    const { default: NodeCreateDialog } = await import('../src/components/nodes/NodeCreateDialog.vue')
    const { ElMessage } = await import('element-plus')
    const message = vi.spyOn(ElMessage, 'success').mockImplementation(() => ({ close: vi.fn() }))
    const wrapper = mount(Nodes, { global: { ...global(), stubs: { NodeCreateDialog: true } } })
    try {
      await flushPromises()
      const add = wrapper.findAll('.page-header button').find((item) => item.text() === '新增节点')
      expect(add.attributes('disabled')).toBeDefined()
      saveSession({ access_token: 'test-token', expires_at: new Date(Date.now() + 60000).toISOString(), user: { id: 12, username: 'test', role: 'operator' } })
      navigation.route.query = { cluster_id: '7' }
      api.listClusters.mockResolvedValue({ items: [{ id: 7, name: '生产集群', cluster_code: 'prod-7' }], total: 1 })
      api.listNodes.mockResolvedValue({ items: [], total: 55 })
      await flushPromises()
      await wrapper.get('.page-header button').trigger('click')
      await flushPromises()
      wrapper.findComponent({ name: 'ElPagination' }).vm.$emit('current-change', 2)
      await flushPromises()
      await add.trigger('click')
      const dialog = wrapper.findComponent(NodeCreateDialog)
      expect(dialog.props('modelValue')).toBe(true)
      expect(dialog.props('initialClusterId')).toBe(7)
      expect(dialog.props('clusters')).toHaveLength(1)
      const clusterCalls = api.listClusters.mock.calls.length
      dialog.vm.$emit('update:modelValue', false)
      dialog.vm.$emit('created', { id: 9 })
      await flushPromises()
      expect(dialog.props('modelValue')).toBe(false)
      expect(message).toHaveBeenCalledWith(expect.stringContaining('机器资产已保存'))
      expect(api.listNodes).toHaveBeenLastCalledWith({ cluster_id: 7, page: 2, page_size: 20 })
      expect(api.listClusters).toHaveBeenCalledTimes(clusterCalls + 1)
      dialog.vm.$emit('cluster-created', { id: 8 })
      await flushPromises()
      expect(api.listClusters).toHaveBeenCalledTimes(clusterCalls + 2)
    } finally { wrapper.unmount(); clearSession(); message.mockRestore() }
  })
})
