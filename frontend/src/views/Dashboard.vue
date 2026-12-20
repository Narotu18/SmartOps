<template>
  <div class="dashboard-page">
    <div class="page-header">
      <div>
        <p class="page-subtitle">
          {{ userStore.displayName }}，数据生成时间：{{ formatDateTime(summary?.generated_at) }}
        </p>
      </div>
      <el-button type="primary" :loading="loading || clusterLoading || monitorLoading" @click="refreshAll">刷新数据</el-button>
    </div>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" class="page-alert">
      <template #default>
        <el-button link type="primary" @click="loadSummary">重试</el-button>
      </template>
    </el-alert>

    <div v-loading="loading" class="dashboard-body">
      <el-empty v-if="!loading && !error && !summary" description="暂无大盘数据" />
      <template v-else-if="summary">
        <el-row :gutter="16">
          <el-col v-for="card in assetCards" :key="card.key" :xs="24" :sm="12" :lg="6">
            <el-card shadow="hover" class="stat-card">
              <div class="stat-label">{{ card.label }}</div>
              <div class="stat-value" :style="{ color: card.color }">{{ card.value }}</div>
              <div v-if="card.extra" class="stat-extra">{{ card.extra }}</div>
            </el-card>
          </el-col>
        </el-row>

        <EnvHealthPanel
          :environments="monitorEnvironments"
          :loading="monitorLoading"
          :error="monitorError"
          :stale-factor="monitorStaleFactor"
        />

        <el-card shadow="never" class="cluster-section">
          <template #header>
            <div class="card-header">
              <span>集群资产与风险</span>
              <el-button link type="primary" :loading="clusterLoading" @click="loadClusters">刷新集群</el-button>
            </div>
          </template>
          <el-alert
            v-if="clusterError"
            :title="`集群卡片加载失败：${clusterError}`"
            type="error"
            show-icon
            :closable="false"
            class="cluster-alert"
          />
          <el-alert
            v-else-if="clusterFailedCount > 0"
            :title="`${clusterFailedCount} 个集群汇总加载失败，卡片仅展示基础信息`"
            type="warning"
            show-icon
            :closable="false"
            class="cluster-alert"
          />
          <div v-loading="clusterLoading" class="cluster-grid">
            <el-empty
              v-if="!clusterLoading && !clusterError && clusterCards.length === 0"
              description="暂无集群数据"
            />
            <el-card
              v-for="item in clusterCards"
              :key="item.cluster.id"
              shadow="hover"
              class="cluster-card"
              tabindex="0"
              role="button"
              @click="openClusterNodes(item.cluster.id)"
              @keydown.enter="openClusterNodes(item.cluster.id)"
            >
              <div class="cluster-head">
                <div>
                  <div class="cluster-name">{{ item.cluster.name }}</div>
                  <div class="cluster-code">{{ item.cluster.cluster_code }}</div>
                </div>
                <div class="cluster-tags">
                  <el-tag :color="envColor(item.cluster.env)" effect="dark">
                    {{ envLabel(item.cluster.env) }}
                  </el-tag>
                  <el-tag :color="item.cluster.status ? '#00b42a' : '#86909c'" effect="dark">
                    {{ item.cluster.status ? '启用' : '停用' }}
                  </el-tag>
                </div>
              </div>
              <el-descriptions
                v-if="item.summary"
                :column="2"
                size="small"
                border
                class="cluster-summary"
              >
                <el-descriptions-item label="节点总数">
                  {{ formatNumber(item.summary.total_nodes) }}
                </el-descriptions-item>
                <el-descriptions-item label="纳入采集">
                  {{ formatNumber(item.summary.monitored_nodes) }}
                </el-descriptions-item>
                <el-descriptions-item label="在线节点">
                  {{ formatNumber(item.summary.online_nodes) }}
                </el-descriptions-item>
                <el-descriptions-item label="离线节点">
                  {{ formatNumber(item.summary.offline_nodes) }}
                </el-descriptions-item>
                <el-descriptions-item label="未知状态">
                  {{ formatNumber(item.summary.unknown_nodes) }}
                </el-descriptions-item>
                <el-descriptions-item label="风险节点数">
                  {{ formatNumber(item.summary.risk_nodes) }}
                </el-descriptions-item>
                <el-descriptions-item label="活跃风险事件" :span="2">
                  {{ formatNumber(item.summary.active_risk_events) }}
                </el-descriptions-item>
              </el-descriptions>
              <el-alert
                v-else
                :title="`集群汇总加载失败：${item.error}`"
                type="warning"
                show-icon
                :closable="false"
              />
              <div class="cluster-footer">
                <span v-if="item.summary">
                  CPU {{ formatNumber(item.summary.cpu_cores_total) }} 核 · 内存
                  {{ formatKb(item.summary.mem_total_kb) }}
                </span>
                <span v-else>CPU / 内存汇总不可用</span>
                <span class="cluster-link">查看节点 →</span>
              </div>
            </el-card>
          </div>
        </el-card>

        <el-row :gutter="16" class="section-row">
          <el-col :xs="24" :lg="12">
            <el-card shadow="never">
              <template #header>
                <div class="card-header">
                  <span>风险态势</span>
                  <el-tag :color="summary.active_risk_events > 0 ? '#f53f3f' : '#00b42a'" effect="dark">
                    活跃风险 {{ formatNumber(summary.active_risk_events) }}
                  </el-tag>
                </div>
              </template>
              <el-descriptions :column="2" border>
                <el-descriptions-item label="风险节点数">{{ formatNumber(summary.risk_nodes) }}</el-descriptions-item>
                <el-descriptions-item label="活跃风险事件">{{ formatNumber(summary.active_risk_events) }}</el-descriptions-item>
              </el-descriptions>
              <div class="severity-list">
                <div v-for="item in severityStats" :key="item.severity" class="severity-item">
                  <span class="severity-dot" :style="{ backgroundColor: item.color }"></span>
                  <span class="severity-label">{{ item.label }}</span>
                  <span class="severity-value" :style="{ color: item.color }">{{ formatNumber(item.count) }}</span>
                </div>
              </div>
            </el-card>
          </el-col>

          <el-col :xs="24" :lg="12">
            <el-card shadow="never">
              <template #header>
                <div class="card-header">
                  <span>告警与采集</span>
                  <el-tag :color="summary.collect_failed_last_24h > 0 ? '#f53f3f' : '#00b42a'" effect="dark">
                    采集失败 {{ formatNumber(summary.collect_failed_last_24h) }}
                  </el-tag>
                </div>
              </template>
              <el-descriptions :column="2" border>
                <el-descriptions-item label="待处理告警">{{ formatNumber(summary.alerts_pending) }}</el-descriptions-item>
                <el-descriptions-item label="近24小时告警">{{ formatNumber(summary.alerts_last_24h) }}</el-descriptions-item>
                <el-descriptions-item label="近24小时采集">{{ formatNumber(summary.collect_runs_last_24h) }}</el-descriptions-item>
                <el-descriptions-item label="近24小时失败">{{ formatNumber(summary.collect_failed_last_24h) }}</el-descriptions-item>
                <el-descriptions-item label="最近采集时间" :span="2">{{ formatDateTime(summary.last_collect_at) }}</el-descriptions-item>
              </el-descriptions>
            </el-card>
          </el-col>
        </el-row>
      </template>
    </div>
  </div>
</template>

<script setup>
defineOptions({ name: 'OpsDashboard' })
import { computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'

import { getDashboardSummary, getMonitorHealth, listClusters } from '../api/ops'
import request from '../utils/request.js'
import { useAsyncResource } from '../composables/useAsyncResource'
import { useUserStore } from '../stores/user'
import EnvHealthPanel from '../components/dashboard/EnvHealthPanel.vue'
import {
  formatDateTime,
  formatKb,
  formatNumber,
  SEVERITY_COLORS,
  SEVERITY_LABELS,
  SEVERITY_ORDER,
} from '../utils/format'

const ENV_LABELS = { prod: '生产', staging: '预发布', test: '测试' }
const ENV_COLORS = { prod: '#f53f3f', staging: '#ff7d00', test: '#86909c' }

const router = useRouter()
const userStore = useUserStore()
const { data: summary, loading, error, load } = useAsyncResource(getDashboardSummary)
const {
  data: clusterCardsData,
  loading: clusterLoading,
  error: clusterError,
  load: loadClusters,
} = useAsyncResource(loadClusterCards)
const {
  data: monitorHealth,
  loading: monitorLoading,
  error: monitorError,
  load: loadMonitorHealth,
} = useAsyncResource(getMonitorHealth)

const monitorEnvironments = computed(() =>
  Array.isArray(monitorHealth.value?.environments) ? monitorHealth.value.environments : [],
)
const monitorStaleFactor = computed(() => monitorHealth.value?.stale_factor ?? 3)

const assetCards = computed(() => {
  const data = summary.value
  if (!data) return []
  return [
    {
      key: 'clusters_total',
      label: '集群总数',
      value: formatNumber(data.clusters_total),
      color: '#1d2129',
    },
    {
      key: 'nodes_total',
      label: '节点总数',
      value: formatNumber(data.nodes_total),
      color: '#1d2129',
      extra: `在线 ${formatNumber(data.online_nodes)} · 离线 ${formatNumber(data.offline_nodes)} · 未知 ${formatNumber(data.unknown_nodes)}`,
    },
    {
      key: 'online_nodes',
      label: '在线节点',
      value: formatNumber(data.online_nodes),
      color: '#00b42a',
    },
    {
      key: 'offline_nodes',
      label: '离线节点',
      value: formatNumber(data.offline_nodes),
      color: '#f53f3f',
    },
    {
      key: 'unknown_nodes',
      label: '未知状态节点',
      value: formatNumber(data.unknown_nodes),
      color: '#ff7d00',
    },
    {
      key: 'monitored_nodes',
      label: '纳入采集节点',
      value: formatNumber(data.monitored_nodes),
      color: '#1d2129',
    },
    {
      key: 'cpu_cores_total',
      label: 'CPU 核数合计',
      value: formatNumber(data.cpu_cores_total),
      color: '#1d2129',
    },
    {
      key: 'mem_total_kb',
      label: '内存总量合计',
      value: formatKb(data.mem_total_kb),
      color: '#1d2129',
    },
  ]
})

const clusterCards = computed(() =>
  Array.isArray(clusterCardsData.value) ? clusterCardsData.value : [],
)
const clusterFailedCount = computed(
  () => clusterCards.value.filter((item) => !item.summary).length,
)

async function loadClusterCards() {
  const firstPage = await listClusters({ page: 1, page_size: 100 })
  const clusters = [...(firstPage?.items || [])]
  for (let page = 2; (page - 1) * 100 < firstPage.total; page += 1) {
    const result = await listClusters({ page, page_size: 100 })
    clusters.push(...result.items)
  }
  return Promise.all(
    clusters.map(async (cluster) => {
      try {
        const clusterSummary = await request.get(`/clusters/${cluster.id}/summary`)
        return { cluster, summary: clusterSummary, error: '' }
      } catch (err) {
        return {
          cluster,
          summary: null,
          error: err instanceof Error ? err.message : String(err),
        }
      }
    }),
  )
}

function envLabel(env) {
  return ENV_LABELS[env] || env || '未知'
}

function envColor(env) {
  return ENV_COLORS[env] || '#86909c'
}

function openClusterNodes(clusterId) {
  router.push({ path: '/nodes', query: { cluster_id: clusterId } })
}

function refreshAll() {
  return Promise.all([loadSummary(), loadMonitorHealth(), loadClusters()])
}

const severityStats = computed(() =>
  SEVERITY_ORDER.map((severity) => ({
    severity,
    label: SEVERITY_LABELS[severity],
    color: SEVERITY_COLORS[severity],
    count: summary.value?.risks_by_severity?.[severity] ?? 0,
  })),
)

function loadSummary() {
  return load()
}

onMounted(refreshAll)
</script>

<style scoped>
.dashboard-page {
  padding: 20px;
}

.page-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}

.page-title {
  margin: 0;
  font-size: 20px;
  font-weight: 600;
  color: #1d2129;
}

.page-subtitle {
  margin: 6px 0 0;
  font-size: 13px;
  color: #86909c;
}

.page-alert {
  margin-bottom: 16px;
}

.dashboard-body {
  min-height: 200px;
}

.stat-card {
  margin-bottom: 16px;
}

.stat-label {
  font-size: 13px;
  color: #86909c;
}

.stat-value {
  margin-top: 8px;
  font-size: 28px;
  font-weight: 600;
  line-height: 1.3;
}

.stat-extra {
  margin-top: 6px;
  font-size: 12px;
  color: #86909c;
}

.cluster-section {
  margin-bottom: 16px;
}

.cluster-alert {
  margin-bottom: 12px;
}

.cluster-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: 16px;
  min-height: 160px;
}

.cluster-card {
  cursor: pointer;
}

.cluster-card:focus-visible {
  outline: 2px solid #165dff;
  outline-offset: 2px;
}

.cluster-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.cluster-name {
  font-size: 16px;
  font-weight: 600;
  color: #1d2129;
}

.cluster-code {
  margin-top: 4px;
  font-size: 12px;
  color: #86909c;
}

.cluster-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.cluster-summary {
  margin-bottom: 12px;
}

.cluster-footer {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  font-size: 12px;
  color: #4e5969;
}

.cluster-link {
  color: #165dff;
  white-space: nowrap;
}

.section-row {
  margin-top: 4px;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-weight: 600;
}

.severity-list {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 16px;
}

.severity-item {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border: 1px solid #e5e6eb;
  border-radius: 4px;
}

.severity-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.severity-label {
  font-size: 13px;
  color: #4e5969;
}

.severity-value {
  font-size: 16px;
  font-weight: 600;
}
</style>
