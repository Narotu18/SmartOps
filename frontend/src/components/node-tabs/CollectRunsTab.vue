<template>
  <section v-loading="loading" class="collect-tab">
    <div class="filter-bar">
      <el-form inline class="tab-form" @submit.prevent="search">
        <el-form-item label="状态">
          <el-select v-model="filters.status" clearable placeholder="全部状态">
            <el-option v-for="(label, value) in COLLECT_STATUS_LABELS" :key="value" :value="value" :label="label" />
          </el-select>
        </el-form-item>
        <el-form-item label="触发方式">
          <el-select v-model="filters.trigger_type" clearable placeholder="全部方式">
            <el-option value="schedule" label="定时采集" />
            <el-option value="manual" label="手动采集" />
          </el-select>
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

    <el-table :data="items" border stripe @expand-change="handleExpand">
      <template #empty>
        <el-empty v-if="isEmpty" description="暂无采集记录" :image-size="70" />
        <span v-else>{{ loading ? '加载中' : '加载失败' }}</span>
      </template>
      <el-table-column type="expand" width="44">
        <template #default="{ row }">
          <div class="run-items-panel">
            <div class="run-items-title">本次执行的采集项与只读命令</div>
            <div v-if="expandState[row.id]?.loading" class="run-items-hint">正在加载采集明细…</div>
            <div v-else-if="expandState[row.id]?.error" class="run-items-error">{{ expandState[row.id].error }}</div>
            <el-empty v-else-if="!expandState[row.id]?.items?.length" description="该批次没有采集明细" :image-size="50" />
            <div v-else class="run-items-list">
              <div v-for="item in expandState[row.id].items" :key="item.id" class="run-item">
                <div class="run-item-head">
                  <span class="run-item-label">{{ item.label || item.command_key }}</span>
                  <el-tag :type="item.parse_status === 'success' ? 'success' : 'danger'" effect="light" size="small">
                    {{ item.parse_status === 'success' ? '成功' : '失败' }}
                  </el-tag>
                  <span v-if="item.exit_code !== null && item.exit_code !== undefined" class="run-item-meta">退出码 {{ item.exit_code }}</span>
                  <span v-if="item.duration_ms !== null && item.duration_ms !== undefined" class="run-item-meta">耗时 {{ item.duration_ms }} ms</span>
                  <span v-if="item.output_truncated" class="run-item-error">输出被截断</span>
                </div>
                <code class="run-item-command">{{ item.command_text }}</code>
                <div v-if="item.parse_error" class="run-item-error">{{ item.parse_error }}</div>
              </div>
            </div>
          </div>
        </template>
      </el-table-column>
      <el-table-column :label="labels.started_at" min-width="165">
        <template #default="{ row }">{{ formatDateTime(row.started_at) }}</template>
      </el-table-column>
      <el-table-column :label="labels.status" width="110">
        <template #default="{ row }">
          <el-tag
            :color="COLLECT_STATUS_COLORS[row.status] || '#86909c'"
            effect="dark"
            class="solid-tag"
            size="small"
          >
            {{ COLLECT_STATUS_LABELS[row.status] || row.status || '—' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column :label="labels.trigger_type" width="110">
        <template #default="{ row }">{{ triggerLabel(row.trigger_type) }}</template>
      </el-table-column>
      <el-table-column :label="labels.duration_ms" width="110" align="right">
        <template #default="{ row }">{{ formatDuration(row.duration_ms) }}</template>
      </el-table-column>
      <el-table-column :label="labels.items_total" width="140" align="right">
        <template #default="{ row }">
          <span :class="row.items_failed > 0 ? 'error-text' : ''">
            {{ formatNumber(row.items_success) }} / {{ formatNumber(row.items_total) }}
          </span>
        </template>
      </el-table-column>
      <el-table-column :label="labels.error_msg" min-width="230" show-overflow-tooltip>
        <template #default="{ row }">
          <span v-if="row.error_code" class="mono-cell">{{ row.error_code }} </span>{{ row.error_msg || (row.status === 'success' ? '—' : '无错误详情') }}
        </template>
      </el-table-column>
      <el-table-column :label="labels.run_uuid" min-width="210" show-overflow-tooltip>
        <template #default="{ row }"><span class="mono-cell">{{ row.run_uuid }}</span></template>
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
import { reactive } from 'vue'
import { listNodeCollectRuns, listNodeCollectRunItems } from '../../api/ops.js'
import { useNodeEventPage } from '../../composables/useNodeEventPage.js'
import { formatDateTime, formatNumber, COLLECT_STATUS_COLORS, COLLECT_STATUS_LABELS } from '../../utils/format.js'

const props = defineProps({ nodeId: { type: Number, required: true } })
const labels = Object.fromEntries([
  ['status', '状态'],
  ['trigger_type', '触发方式'],
  ['started_at', '开始时间'],
  ['duration_ms', '耗时'],
  ['items_total', '采集项 成功/总数'],
  ['error_msg', '结果说明'],
  ['run_uuid', '批次 UUID'],
])
const { filters, range, validationError, items, loading, error, isEmpty, page, pageSize, total, search, clearFilters, refresh, changePage, changePageSize } = useNodeEventPage(props, listNodeCollectRuns, { status: '', trigger_type: '' })

const TRIGGER_LABELS = { schedule: '定时采集', manual: '手动采集' }
const expandState = reactive({})

async function handleExpand(row, expandedRows) {
  const expanded = Array.isArray(expandedRows) ? expandedRows.some((item) => item.id === row.id) : Boolean(expandedRows)
  if (!expanded || expandState[row.id]?.items || expandState[row.id]?.loading) return
  expandState[row.id] = { loading: true, error: '', items: [] }
  try {
    const result = await listNodeCollectRunItems(props.nodeId, row.id)
    expandState[row.id] = { loading: false, error: '', items: result?.items || [] }
  } catch (reason) {
    expandState[row.id] = { loading: false, error: reason?.response?.data?.detail || reason?.message || '采集明细加载失败', items: [] }
  }
}

function triggerLabel(value) {
  if (value === null || value === undefined || value === '') return '—'
  return TRIGGER_LABELS[value] || value
}

function formatDuration(value) {
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) return '—'
  if (parsed >= 1000) return `${(parsed / 1000).toFixed(2)} s`
  return `${parsed} ms`
}
</script>

<style scoped>
.collect-tab {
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

.solid-tag {
  border: none;
  color: #fff;
}

.error-text {
  color: #f53f3f;
}

.pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

.run-items-panel {
  padding: 10px 16px;
  background: #f7f8fa;
}

.run-items-title {
  margin-bottom: 8px;
  color: #4e5969;
  font-size: 13px;
  font-weight: 600;
}

.run-items-hint {
  color: #86909c;
  font-size: 12px;
}

.run-items-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.run-item {
  padding: 8px 10px;
  border: 1px solid #e5e6eb;
  border-radius: 6px;
  background: #fff;
}

.run-item-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 6px;
}

.run-item-label {
  color: #1d2129;
  font-size: 13px;
  font-weight: 500;
}

.run-item-meta {
  color: #86909c;
  font-size: 12px;
}

.run-item-command {
  display: block;
  padding: 4px 8px;
  border-radius: 4px;
  background: #f2f3f5;
  color: #4e5969;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.run-item-error,
.run-items-error {
  margin-top: 6px;
  color: #f53f3f;
  font-size: 12px;
}
</style>
