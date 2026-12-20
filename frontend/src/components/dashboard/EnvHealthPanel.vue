<template>
  <el-card shadow="never" class="env-panel">
    <template #header>
      <div class="panel-header">
        <span>环境监控健康</span>
        <span class="panel-hint">
          超过采集周期 {{ staleFactor }} 倍未成功采集判定为陈旧
        </span>
      </div>
    </template>
    <el-alert v-if="error" :title="`环境健康加载失败：${error}`" type="error" show-icon :closable="false" />
    <div v-loading="loading" class="env-body">
      <el-empty
        v-if="!loading && !error && environments.length === 0"
        description="暂无纳入监控的环境"
      />
      <div v-else class="env-grid">
        <el-card v-for="item in environments" :key="item.env" shadow="hover" class="env-card">
          <div class="env-head">
            <div>
              <div class="env-name">{{ envLabel(item.env) }}</div>
              <div class="env-count">{{ item.cluster_count }} 个集群 · {{ item.node_total }} 个节点</div>
            </div>
            <el-tag :color="healthColor(item.health)" effect="dark">
              {{ healthLabel(item.health) }}
            </el-tag>
          </div>
          <div class="env-metrics">
            <div class="metric">
              <span class="metric-label">监控中</span>
              <span class="metric-value">{{ formatNumber(item.monitored_nodes) }}</span>
            </div>
            <div class="metric">
              <span class="metric-label">采集正常</span>
              <span class="metric-value" style="color: #00b42a">{{ formatNumber(item.fresh_nodes) }}</span>
            </div>
            <div class="metric">
              <span class="metric-label">陈旧</span>
              <span class="metric-value" :style="{ color: item.stale_nodes ? '#ff7d00' : '#1d2129' }">
                {{ formatNumber(item.stale_nodes) }}
              </span>
            </div>
            <div class="metric">
              <span class="metric-label">从未采集</span>
              <span class="metric-value" :style="{ color: item.never_collected_nodes ? '#f53f3f' : '#1d2129' }">
                {{ formatNumber(item.never_collected_nodes) }}
              </span>
            </div>
            <div class="metric">
              <span class="metric-label">采集失败</span>
              <span class="metric-value" :style="{ color: item.collect_failed_nodes ? '#f53f3f' : '#1d2129' }">
                {{ formatNumber(item.collect_failed_nodes) }}
              </span>
            </div>
            <div class="metric">
              <span class="metric-label">24h 失败批次</span>
              <span class="metric-value" :style="{ color: item.collect_failed_24h ? '#ff7d00' : '#1d2129' }">
                {{ formatNumber(item.collect_failed_24h) }}
              </span>
            </div>
          </div>
          <div class="env-risks">
            <span class="risk-label">活跃风险</span>
            <el-tag
              v-for="severity in SEVERITY_ORDER"
              :key="severity"
              :color="SEVERITY_COLORS[severity]"
              effect="dark"
              class="risk-tag"
            >
              {{ severity }} {{ formatNumber(item.risks_by_severity?.[severity] ?? 0) }}
            </el-tag>
          </div>
          <div class="env-attention">
            <div class="attention-title">需关注节点（{{ item.attention_nodes.length }}）</div>
            <el-empty
              v-if="item.attention_nodes.length === 0"
              description="无异常节点"
              :image-size="48"
            />
            <ul v-else class="attention-list">
              <li
                v-for="node in item.attention_nodes"
                :key="node.node_id"
                class="attention-item"
                tabindex="0"
                role="button"
                @click="openNode(node.node_id)"
                @keydown.enter="openNode(node.node_id)"
              >
                <div class="attention-main">
                  <span class="attention-host">{{ node.hostname }}</span>
                  <span class="attention-ip">{{ node.ip }}</span>
                </div>
                <div class="attention-meta">
                  <el-tag :color="reasonColor(node.reason)" effect="dark" size="small">
                    {{ reasonLabel(node.reason) }}
                  </el-tag>
                  <span class="attention-time">{{ formatDateTime(node.last_collect_at) }}</span>
                </div>
              </li>
            </ul>
          </div>
        </el-card>
      </div>
    </div>
  </el-card>
</template>

<script setup>
import { useRouter } from 'vue-router'

import { formatDateTime, formatNumber, SEVERITY_COLORS, SEVERITY_ORDER } from '../../utils/format'

defineOptions({ name: 'EnvHealthPanel' })

defineProps({
  environments: {
    type: Array,
    default: () => [],
  },
  loading: {
    type: Boolean,
    default: false,
  },
  error: {
    type: String,
    default: '',
  },
  staleFactor: {
    type: Number,
    default: 3,
  },
})

const ENV_LABELS = { prod: '生产环境', staging: '预发布环境', test: '测试环境' }
const HEALTH_COLORS = {
  healthy: '#00b42a',
  warning: '#ff7d00',
  critical: '#f53f3f',
  unknown: '#86909c',
}
const HEALTH_LABELS = {
  healthy: '健康',
  warning: '预警',
  critical: '严重',
  unknown: '未知',
}
const REASON_LABELS = {
  never_collected: '从未采集',
  collect_failed: '采集失败',
  stale: '采集陈旧',
  risk: '活跃风险',
}

const router = useRouter()

function envLabel(env) {
  return ENV_LABELS[env] || env || '未知环境'
}

function healthColor(health) {
  return HEALTH_COLORS[health] || '#86909c'
}

function healthLabel(health) {
  return HEALTH_LABELS[health] || health
}

function reasonLabel(reason) {
  return REASON_LABELS[reason] || reason
}

function reasonColor(reason) {
  return reason === 'risk' ? '#ff7d00' : '#f53f3f'
}

function openNode(nodeId) {
  router.push({ path: `/nodes/${nodeId}` })
}
</script>

<style scoped>
.env-panel {
  margin-bottom: 16px;
}

.panel-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  font-weight: 600;
}

.panel-hint {
  font-size: 12px;
  font-weight: 400;
  color: #86909c;
}

.env-body {
  min-height: 120px;
}

.env-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(360px, 1fr));
  gap: 16px;
}

.env-card {
  display: flex;
  flex-direction: column;
}

.env-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}

.env-name {
  font-size: 16px;
  font-weight: 600;
  color: #1d2129;
}

.env-count {
  margin-top: 4px;
  font-size: 12px;
  color: #86909c;
}

.env-metrics {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 8px;
  margin-bottom: 12px;
}

.metric {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 8px;
  border: 1px solid #f2f3f5;
  border-radius: 4px;
}

.metric-label {
  font-size: 12px;
  color: #86909c;
}

.metric-value {
  font-size: 18px;
  font-weight: 600;
}

.env-risks {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-bottom: 12px;
}

.risk-label {
  font-size: 12px;
  color: #86909c;
}

.risk-tag {
  border: none;
}

.env-attention {
  border-top: 1px solid #f2f3f5;
  padding-top: 12px;
}

.attention-title {
  margin-bottom: 8px;
  font-size: 13px;
  font-weight: 600;
  color: #1d2129;
}

.attention-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 240px;
  overflow-y: auto;
}

.attention-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px;
  border: 1px solid #f2f3f5;
  border-radius: 4px;
  cursor: pointer;
}

.attention-item:focus-visible {
  outline: 2px solid #165dff;
  outline-offset: 2px;
}

.attention-main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.attention-host {
  font-size: 13px;
  color: #1d2129;
}

.attention-ip {
  font-size: 12px;
  color: #86909c;
}

.attention-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  white-space: nowrap;
}

.attention-time {
  font-size: 12px;
  color: #86909c;
}
</style>
