<template>
  <div class="node-risk-indicators">
    <span v-if="loading" class="risk-placeholder">加载中…</span>
    <span v-else-if="error" class="risk-placeholder" :title="error">获取失败</span>
    <template v-else>
      <div class="risk-metrics">
        <span
          v-for="metric in metrics"
          :key="metric.key"
          class="risk-metric"
          :title="metric.title"
        >
          <span class="risk-label">{{ metric.label }}</span>
          <span class="risk-value" :style="{ color: metric.color }">{{ metric.display }}</span>
        </span>
      </div>
      <div class="risk-summary">
        <span class="risk-events">
          <span class="risk-label">活跃风险事件</span>
          <span class="risk-value">{{ formatNumber(overview?.risks?.active_risk_events) }}</span>
        </span>
        <el-tag
          v-for="severity in severities"
          :key="severity"
          :color="SEVERITY_COLORS[severity]"
          effect="dark"
          size="small"
        >
          {{ severity }} {{ formatNumber(overview?.risks?.risks_by_severity?.[severity]) }}
        </el-tag>
      </div>
    </template>
  </div>
</template>

<script setup>
import { computed, watch } from 'vue'

import { getNodeOverview } from '../../api/ops.js'
import { useAsyncResource } from '../../composables/useAsyncResource.js'
import { formatNumber, formatPercent, SEVERITY_COLORS, SEVERITY_ORDER } from '../../utils/format.js'

const props = defineProps({ nodeId: { type: Number, required: true } })

const { data: overview, loading, error, load, reset } = useAsyncResource(getNodeOverview)

const severities = computed(() =>
  SEVERITY_ORDER.filter((severity) => overview.value?.risks?.risks_by_severity?.[severity] > 0),
)

function toNumber(value) {
  if (value === null || value === undefined || value === '') return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

function clampPercent(value) {
  return Math.min(100, Math.max(0, value))
}

function riskColor(value) {
  if (value === null) return '#86909c'
  if (value >= 85) return '#f53f3f'
  if (value >= 70) return '#ff7d00'
  return '#1d2129'
}

function cpuUsage(cpu) {
  if (!cpu) return null
  const idle = toNumber(cpu.idle_pct)
  return idle === null ? null : clampPercent(100 - idle)
}

function diskUsage(filesystems) {
  if (!Array.isArray(filesystems)) return null
  let highest = null
  for (const filesystem of filesystems) {
    const used = toNumber(filesystem?.used_pct)
    if (used === null) continue
    if (highest === null || used > highest.used) {
      highest = { used, mountPoint: filesystem?.mount_point || '' }
    }
  }
  return highest
}

const metrics = computed(() => {
  const latest = overview.value?.latest_metrics
  const cpu = cpuUsage(latest?.cpu)
  const memory = toNumber(latest?.memory?.used_pct)
  const disk = diskUsage(latest?.filesystems)
  const diskPct = disk ? disk.used : null
  return [
    {
      key: 'cpu',
      label: 'CPU',
      display: formatPercent(cpu),
      color: riskColor(cpu),
      title: cpu === null ? '暂无 CPU 指标' : 'CPU 使用率（100 - 空闲率）',
    },
    {
      key: 'memory',
      label: '内存',
      display: formatPercent(memory),
      color: riskColor(memory),
      title: memory === null ? '暂无内存指标' : '内存使用率',
    },
    {
      key: 'disk',
      label: '磁盘',
      display: formatPercent(diskPct),
      color: riskColor(diskPct),
      title:
        diskPct === null
          ? '暂无文件系统指标'
          : `最高文件系统使用率：${disk.mountPoint || '未知挂载点'}`,
    },
  ]
})

watch(
  () => props.nodeId,
  () => {
    reset()
    load(props.nodeId)
  },
  { immediate: true },
)
</script>

<style scoped>
.node-risk-indicators {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.risk-metrics,
.risk-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.risk-metric {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  padding: 2px 8px;
  border-radius: 4px;
  background: #f7f8fa;
  white-space: nowrap;
}

.risk-events {
  display: inline-flex;
  align-items: baseline;
  gap: 4px;
  white-space: nowrap;
}

.risk-label {
  font-size: 12px;
  color: #86909c;
}

.risk-value {
  font-size: 12px;
  font-weight: 600;
}

.risk-placeholder {
  font-size: 12px;
  color: #86909c;
}
</style>
