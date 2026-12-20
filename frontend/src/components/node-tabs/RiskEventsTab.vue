<template>
  <section v-loading="loading" class="risk-events-tab">
    <div class="filter-bar">
      <el-form inline class="tab-form" @submit.prevent="search">
        <el-form-item label="状态">
          <el-select v-model="filters.status" clearable placeholder="全部状态">
            <el-option v-for="(label, value) in RISK_STATUS_LABELS" :key="value" :value="value" :label="label" />
          </el-select>
        </el-form-item>
        <el-form-item label="告警级别">
          <el-select v-model="filters.severity" clearable placeholder="全部级别">
            <el-option v-for="level in SEVERITY_ORDER" :key="level" :value="level" :label="severityLabel(level)" />
          </el-select>
        </el-form-item>
        <el-form-item label="规则编号">
          <el-input-number v-model="filters.rule_id" :min="1" :precision="0" />
        </el-form-item>
        <el-form-item label="时间">
          <el-date-picker v-model="range" type="datetimerange" range-separator="至" start-placeholder="开始时间" end-placeholder="结束时间" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="search">查询</el-button>
          <el-button @click="clearFilters">重置</el-button>
          <el-button :loading="loading" @click="refresh">刷新</el-button>
        </el-form-item>
      </el-form>
    </div>

    <el-alert v-if="error || validationError" :title="error || validationError" type="error" show-icon :closable="false" class="tab-alert" />

    <el-table :data="items" border stripe>
      <template #empty>
        <el-empty v-if="isEmpty" description="暂无风险事件" :image-size="70" />
        <span v-else>{{ loading ? '加载中' : '加载失败' }}</span>
      </template>
      <el-table-column type="expand" width="44">
        <template #default="{ row }">
          <div class="evidence-panel">
            <div class="evidence-title">证据详情</div>
            <pre>{{ prettyJson(row.evidence_json) }}</pre>
          </div>
        </template>
      </el-table-column>
      <el-table-column :label="labels.severity" width="90">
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
      <el-table-column :label="labels.status" width="90">
        <template #default="{ row }">
          <el-tag
            :color="RISK_STATUS_COLORS[row.status] || '#86909c'"
            effect="dark"
            class="solid-tag"
            size="small"
          >
            {{ RISK_STATUS_LABELS[row.status] || row.status || '—' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column :label="labels.rule_name" min-width="220" show-overflow-tooltip>
        <template #default="{ row }">
          <div class="cell-primary">{{ row.rule_name || row.rule_code || '—' }}</div>
          <div class="cell-sub">{{ row.rule_code || '—' }}</div>
        </template>
      </el-table-column>
      <el-table-column :label="labels.metric_label" min-width="170" show-overflow-tooltip>
        <template #default="{ row }">
          <div class="cell-primary">{{ row.metric_label || row.metric_code || '—' }}</div>
          <div class="cell-sub">{{ row.metric_code || '—' }}</div>
        </template>
      </el-table-column>
      <el-table-column :label="labels.dimension_label" min-width="190" show-overflow-tooltip>
        <template #default="{ row }">
          <span v-if="row.dimension_label" class="object-type">{{ row.dimension_label }}</span>
          <span>{{ row.dimension || '全局' }}</span>
        </template>
      </el-table-column>
      <el-table-column :label="labels.current_value" min-width="170">
        <template #default="{ row }">{{ currentDisplay(row) }}</template>
      </el-table-column>
      <el-table-column :label="labels.trigger_count" width="90" align="right">
        <template #default="{ row }">{{ row.trigger_count ?? '—' }}</template>
      </el-table-column>
      <el-table-column :label="labels.last_triggered_at" min-width="165">
        <template #default="{ row }">{{ formatDateTime(row.last_triggered_at) }}</template>
      </el-table-column>
      <el-table-column :label="labels.event_no" min-width="170" show-overflow-tooltip>
        <template #default="{ row }"><span class="mono-cell">{{ row.event_no }}</span></template>
      </el-table-column>
    </el-table>

    <div class="pagination">
      <el-pagination
        :current-page="page"
        :page-size="pageSize"
        :page-sizes="[10, 20, 50, 100]"
        :total="total"
        layout="total, sizes, prev, pager, next, jumper"
        @current-change="changePage"
        @size-change="changePageSize"
      />
    </div>
  </section>
</template>

<script setup>
import { listNodeRiskEvents } from '../../api/ops.js'
import { useNodeEventPage } from '../../composables/useNodeEventPage.js'
import { formatDateTime, SEVERITY_ORDER, SEVERITY_COLORS, SEVERITY_TEXT, RISK_STATUS_COLORS, RISK_STATUS_LABELS } from '../../utils/format.js'

const props = defineProps({ nodeId: { type: Number, required: true } })
const labels = Object.fromEntries([
  ['severity', '级别'],
  ['status', '状态'],
  ['event_no', '事件编号'],
  ['rule_name', '规则'],
  ['metric_label', '检测指标'],
  ['dimension_label', '监测对象'],
  ['current_value', '当前值 / 状态'],
  ['trigger_count', '触发次数'],
  ['last_triggered_at', '最近触发'],
])
const STATE_TEXT = {
  failed: '运行失败',
  activating: '启动中',
  active: '运行中',
  inactive: '未运行',
  deactivating: '停止中',
  up: '已连接',
  down: '未连接',
  unknown: '未知',
}
const { filters, range, validationError, items, loading, error, isEmpty, page, pageSize, total, search, clearFilters, refresh, changePage, changePageSize } = useNodeEventPage(props, listNodeRiskEvents, { status: '', severity: '', rule_id: undefined })

function isBlankKey(value) {
  return value === null || value === undefined || value === '' || value === 'None' || value === 'null'
}

function severityLabel(value) {
  if (isBlankKey(value)) return '未分级'
  return SEVERITY_TEXT[value] || value
}

function formatMetricValue(value, unit) {
  if (isBlankKey(value)) return '—'
  if (!unit || unit === 'count') return String(value)
  return `${value} ${unit}`
}

function currentDisplay(row) {
  if (!isBlankKey(row.current_value)) {
    const current = formatMetricValue(row.current_value, row.metric_unit)
    if (!isBlankKey(row.baseline_value)) {
      return `当前 ${current} / 基线 ${formatMetricValue(row.baseline_value, row.metric_unit)}`
    }
    return current
  }
  const evidence = row.evidence_json || {}
  const state = !isBlankKey(evidence.current_state) ? evidence.current_state : evidence.currentState
  if (!isBlankKey(state)) return STATE_TEXT[state] || String(state)
  return '—'
}

function prettyJson(value) {
  if (value === null || value === undefined) return '—'
  if (typeof value === 'string') return value
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}
</script>

<style scoped>
.risk-events-tab {
  min-height: 260px;
}

.filter-bar {
  margin-bottom: 16px;
  padding: 14px 16px 0;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  background: #fafbfc;
}

.tab-form :deep(.el-form-item) {
  margin-bottom: 14px;
}

.tab-form :deep(.el-select) {
  width: 150px;
}

.tab-alert {
  margin-bottom: 16px;
}

.mono-cell {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  color: #4e5969;
}

.sub-text {
  color: #86909c;
  font-size: 12px;
}

.cell-primary {
  color: #1d2129;
  font-size: 13px;
  line-height: 1.45;
}

.cell-sub {
  margin-top: 1px;
  color: #86909c;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 11px;
  line-height: 1.4;
}

.object-type {
  display: inline-block;
  margin-right: 6px;
  padding: 1px 5px;
  border-radius: 3px;
  background: #f2f3f5;
  color: #4e5969;
  font-size: 11px;
}

.solid-tag {
  border: none;
  color: #fff;
}

.evidence-panel {
  padding: 8px 16px;
  background: #f7f8fa;
}

.evidence-title {
  margin-bottom: 8px;
  color: #4e5969;
  font-size: 13px;
  font-weight: 600;
}

.evidence-panel pre {
  margin: 0;
  color: #1d2129;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  line-height: 18px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}
</style>
