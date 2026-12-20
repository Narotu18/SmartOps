<template>
  <section v-loading="loading" class="ipmi-tab">
    <div class="tab-toolbar">
      <div class="toolbar-left">
        <span class="toolbar-caption">仅保留模板配置窗口内的硬件事件，超出窗口的历史记录不入库并自动清理</span>
        <el-select v-model="window" clearable placeholder="按模板保留窗口" class="window-select" @change="refresh">
          <el-option v-for="option in WINDOW_OPTIONS" :key="option.value" :label="option.label" :value="option.value" />
        </el-select>
        <el-tag v-if="data?.retention_minutes" type="info" effect="plain">保留策略：{{ formatMinutes(data.retention_minutes) }}</el-tag>
      </div>
      <div class="toolbar-right">
        <span v-if="data?.summary?.collected_at" class="toolbar-caption">最近采集：{{ formatDateTime(data.summary.collected_at) }}</span>
        <el-button :loading="loading" @click="refresh">刷新</el-button>
      </div>
    </div>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" class="tab-alert" />

    <template v-if="data">
      <div class="summary-grid">
        <div class="summary-card">
          <span class="summary-label">窗口内硬件事件</span>
          <span class="summary-value">{{ formatNumber(data.summary.total) }}</span>
          <span class="summary-sub">{{ formatMinutes(data.window_minutes) }}</span>
        </div>
        <div class="summary-card summary-wide">
          <span class="summary-label">严重级别分布</span>
          <div class="chip-list">
            <el-tag
              v-for="(count, severity) in data.summary.by_severity"
              :key="severity"
              :color="SEVERITY_COLORS[severity] || '#86909c'"
              effect="dark"
              class="solid-tag"
            >
              {{ severityLabel(severity) }} {{ formatNumber(count) }}
            </el-tag>
            <span v-if="!Object.keys(data.summary.by_severity || {}).length" class="empty-hint">窗口内暂无事件</span>
          </div>
        </div>
        <div class="summary-card summary-wide">
          <span class="summary-label">硬件类别分布</span>
          <div class="chip-list">
            <el-tag
              v-for="(count, category) in data.summary.by_category"
              :key="category"
              type="info"
              effect="plain"
            >
              {{ categoryLabel(category) }} {{ formatNumber(count) }}
            </el-tag>
            <span v-if="!Object.keys(data.summary.by_category || {}).length" class="empty-hint">窗口内暂无事件</span>
          </div>
        </div>
      </div>

      <el-table :data="data.items" border stripe>
        <template #empty>
          <el-empty v-if="!loading" description="当前时间窗口内暂无硬件事件" :image-size="70" />
        </template>
        <el-table-column label="事件时间" min-width="170">
          <template #default="{ row }">{{ row.event_time ? formatDateTime(row.event_time) : (row.event_time_text || '—') }}</template>
        </el-table-column>
        <el-table-column label="严重级别" width="110">
          <template #default="{ row }">
            <el-tag
              :color="SEVERITY_COLORS[row.severity] || '#86909c'"
              effect="dark"
              class="solid-tag"
              size="small"
            >
              {{ severityLabel(row.severity) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="硬件类别" width="110">
          <template #default="{ row }">{{ categoryLabel(row.category) }}</template>
        </el-table-column>
        <el-table-column label="传感器" min-width="170" show-overflow-tooltip>
          <template #default="{ row }">{{ row.sensor || '—' }}</template>
        </el-table-column>
        <el-table-column label="事件描述" min-width="220" show-overflow-tooltip>
          <template #default="{ row }">{{ row.event_type || '—' }}</template>
        </el-table-column>
        <el-table-column label="原始记录" min-width="260" show-overflow-tooltip>
          <template #default="{ row }"><span class="raw-line">{{ row.raw_line }}</span></template>
        </el-table-column>
      </el-table>
    </template>
    <el-empty v-else-if="!loading && !error" description="暂无 IPMI 硬件事件" :image-size="70" />
  </section>
</template>

<script setup>
import { ref, watch } from 'vue'
import { listNodeIpmiEvents } from '../../api/ops.js'
import { useAsyncResource } from '../../composables/useAsyncResource.js'
import { formatDateTime, formatNumber, SEVERITY_COLORS, SEVERITY_LABELS } from '../../utils/format.js'

const props = defineProps({ nodeId: { type: Number, required: true } })
const window = ref('')
const { data, loading, error, load, reset } = useAsyncResource(listNodeIpmiEvents)

const WINDOW_OPTIONS = [
  { value: '5m', label: '近 5 分钟' },
  { value: '1h', label: '近 1 小时' },
  { value: '1d', label: '近 1 天' },
  { value: '1w', label: '近 1 周' },
  { value: '1mo', label: '近 1 月' },
]

const CATEGORY_LABELS = {
  memory: '内存',
  power: '电源',
  thermal: '温度与风扇',
  cpu: 'CPU',
  storage: '存储',
  network: '网络',
  other: '其他',
}

function categoryLabel(category) {
  if (!category) return '其他'
  return CATEGORY_LABELS[category] || category
}

function severityLabel(severity) {
  if (!severity || severity === 'unclassified') return '未分级'
  return SEVERITY_LABELS[severity] || severity
}

function formatMinutes(minutes) {
  const value = Number(minutes)
  if (!Number.isFinite(value) || value <= 0) return '—'
  if (value < 60) return `近 ${value} 分钟`
  if (value < 1440) return `近 ${Number((value / 60).toFixed(1))} 小时`
  if (value < 10080) return `近 ${Number((value / 1440).toFixed(1))} 天`
  if (value < 43200) return `近 ${Number((value / 10080).toFixed(1))} 周`
  return `近 ${Number((value / 43200).toFixed(1))} 月`
}

function refresh() {
  const params = window.value ? { window: window.value } : undefined
  return load(props.nodeId, params)
}

watch(
  () => props.nodeId,
  () => {
    reset()
    refresh()
  },
  { immediate: true },
)
</script>

<style scoped>
.ipmi-tab {
  min-height: 260px;
}

.tab-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 14px;
}

.toolbar-left,
.toolbar-right {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}

.toolbar-caption {
  color: #86909c;
  font-size: 13px;
}

.window-select {
  width: 150px;
}

.tab-alert {
  margin-bottom: 14px;
}

.summary-grid {
  display: grid;
  grid-template-columns: 180px repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}

.summary-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px 14px;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  background: #fafbfc;
}

.summary-label {
  color: #86909c;
  font-size: 12px;
}

.summary-value {
  color: #1d2129;
  font-size: 22px;
  font-weight: 600;
  line-height: 1.1;
}

.summary-sub {
  color: #86909c;
  font-size: 12px;
}

.chip-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.empty-hint {
  color: #86909c;
  font-size: 12px;
}

.solid-tag {
  border: none;
  color: #fff;
}

.raw-line {
  color: #4e5969;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
}

@media (max-width: 900px) {
  .summary-grid {
    grid-template-columns: 1fr;
  }
}
</style>
