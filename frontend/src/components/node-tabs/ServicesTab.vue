<template>
  <section v-loading="loading" class="services-tab">
    <div class="tab-toolbar">
      <div class="toolbar-left">
        <span v-if="summary" class="toolbar-caption">采集时间：{{ formatDateTime(summary.collected_at) }}</span>
        <span class="toolbar-hint">服务状态为只读采集，平台不执行启停操作；默认聚焦失败、启动中与异常的关键服务</span>
      </div>
      <div class="toolbar-right">
        <el-input
          v-model="keyword"
          size="small"
          clearable
          maxlength="128"
          placeholder="搜索服务名或描述"
          class="keyword-input"
          @keyup.enter="search"
          @clear="search"
        />
        <el-select v-model="view" size="small" class="view-select" @change="search">
          <el-option label="需关注" value="attention" />
          <el-option label="失败服务" value="failed" />
          <el-option label="关键服务" value="critical" />
          <el-option label="全部服务" value="all" />
        </el-select>
        <el-button size="small" type="primary" @click="search">查询</el-button>
        <el-button size="small" :loading="loading" @click="search">刷新</el-button>
      </div>
    </div>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" class="tab-alert" />

    <div v-if="summary" class="summary-grid">
      <div v-for="item in summaryCards" :key="item.key" class="summary-card">
        <span class="summary-label">{{ item.label }}</span>
        <span class="summary-value" :class="item.tone">{{ formatNumber(summary[item.key]) }}</span>
      </div>
    </div>

    <el-table :data="items" border stripe class="service-table">
      <template #empty>
        <el-empty v-if="isEmpty" :description="emptyText" :image-size="70" />
        <span v-else>{{ loading ? '加载中' : '加载失败' }}</span>
      </template>
      <el-table-column label="服务" min-width="230" show-overflow-tooltip>
        <template #default="{ row }">
          <div class="service-cell">
            <span class="service-display">
              {{ row.display_name || row.service_name || '—' }}
              <el-tag v-if="row.is_critical" type="warning" effect="plain" size="small" class="critical-tag">关键</el-tag>
            </span>
            <span
              v-if="row.service_name && row.display_name && row.display_name !== row.service_name"
              class="service-name"
            >
              {{ row.service_name }}
            </span>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="运行状态" width="110">
        <template #default="{ row }">
          <el-tag v-if="row.active_state" :type="activeStateType(row.active_state)" effect="light" size="small">
            {{ activeStateLabel(row.active_state) }}
          </el-tag>
          <span v-else>—</span>
        </template>
      </el-table-column>
      <el-table-column label="子状态" width="105">
        <template #default="{ row }">{{ subStateLabel(row.sub_state) }}</template>
      </el-table-column>
      <el-table-column label="关注原因" min-width="220" show-overflow-tooltip>
        <template #default="{ row }">
          <span :class="attentionClass(row)">{{ attentionReason(row) }}</span>
        </template>
      </el-table-column>
      <el-table-column label="重启" width="75" align="right">
        <template #default="{ row }">
          <span :class="row.restart_count > 0 ? 'warning-text' : ''">{{ row.restart_count ?? '—' }}</span>
        </template>
      </el-table-column>
      <el-table-column label="内存" width="105" align="right">
        <template #default="{ row }">{{ formatBytes(row.memory_bytes) }}</template>
      </el-table-column>
      <el-table-column label="CPU" width="85" align="right">
        <template #default="{ row }">{{ formatPercent(row.cpu_pct) }}</template>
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
import { computed, ref, watch } from 'vue'
import { listNodeServices } from '../../api/ops.js'
import { useQueryPage } from '../../composables/useQueryPage.js'
import { formatDateTime, formatBytes, formatNumber, formatPercent } from '../../utils/format.js'

const props = defineProps({ nodeId: { type: Number, required: true } })
const view = ref('attention')
const keyword = ref('')
const { items, summary, loading, error, isEmpty, page, pageSize, total, load, reset, changePage, changePageSize } = useQueryPage((params) => listNodeServices(props.nodeId, params))

const ACTIVE_STATE_LABELS = {
  active: '运行中',
  inactive: '未运行',
  failed: '失败',
  activating: '启动中',
  deactivating: '停止中',
  reloading: '重载中',
  refreshing: '刷新中',
  maintenance: '维护中',
}
const ACTIVE_STATE_TYPES = {
  active: 'success',
  failed: 'danger',
  inactive: 'info',
  activating: 'warning',
  deactivating: 'warning',
  reloading: 'warning',
  refreshing: 'warning',
  maintenance: 'warning',
}
const SUB_STATE_LABELS = {
  running: '运行中',
  dead: '已停止',
  exited: '已退出',
  waiting: '等待中',
  start: '启动中',
  'start-pre': '启动前',
  'start-post': '启动后',
  'auto-restart': '自动重启',
  'auto-restart-queued': '排队重启',
  listening: '监听中',
  plugged: '已接入',
  mounted: '已挂载',
  failed: '失败',
  'stop-sigterm': '正在停止',
  'stop-sigkill': '强制停止',
  condition: '条件等待',
  'oom-kill': '内存溢出终止',
}

function stateLabel(map, value) {
  if (value === null || value === undefined || value === '') return '—'
  return map[value] || value
}

function activeStateLabel(value) {
  return stateLabel(ACTIVE_STATE_LABELS, value)
}

function activeStateType(value) {
  return ACTIVE_STATE_TYPES[value] || 'warning'
}

function subStateLabel(value) {
  return stateLabel(SUB_STATE_LABELS, value)
}

function attentionReason(row) {
  const state = String(row.active_state || '').toLowerCase()
  if (state === 'failed') return '服务运行失败，请登录节点查看启动日志与依赖'
  if (state === 'activating') return '服务正在启动或自动重启，可能存在崩溃循环'
  if (row.is_critical && state !== 'active') return '关键服务未运行，可能影响核心业务'
  if (row.is_critical) return '关键服务运行正常'
  return '服务运行正常'
}

function attentionClass(row) {
  const state = String(row.active_state || '').toLowerCase()
  if (state === 'failed' || (row.is_critical && state !== 'active')) return 'error-text'
  if (state === 'activating') return 'warning-text'
  return 'muted-text'
}

const emptyText = computed(() => {
  if (keyword.value.trim()) return '未找到匹配的服务'
  if (view.value === 'attention') return '当前没有需要关注的服务，核心服务运行正常'
  return '当前筛选条件下暂无服务'
})

const summaryCards = computed(() => [
  {
    key: 'attention',
    label: '需关注',
    tone: (summary.value?.attention || 0) > 0 ? 'error-text' : 'success-text',
  },
  { key: 'failed', label: '运行失败', tone: (summary.value?.failed || 0) > 0 ? 'error-text' : '' },
  {
    key: 'critical_not_running',
    label: '关键服务异常',
    tone: (summary.value?.critical_not_running || 0) > 0 ? 'error-text' : 'success-text',
  },
  { key: 'critical_total', label: '关键服务', tone: '' },
  { key: 'running', label: '运行中', tone: 'success-text' },
  { key: 'total', label: '服务总数', tone: 'muted-text' },
])

function currentFilters() {
  return { view: view.value, keyword: keyword.value.trim() }
}

function search() {
  return load(1, currentFilters())
}

watch(
  () => props.nodeId,
  () => {
    reset()
    search()
  },
  { immediate: true },
)
</script>

<style scoped>
.services-tab {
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
  color: #4e5969;
  font-size: 13px;
}

.toolbar-hint {
  color: #86909c;
  font-size: 12px;
}

.keyword-input {
  width: 190px;
}

.view-select {
  width: 120px;
}

.tab-alert {
  margin-bottom: 14px;
}

.summary-grid {
  display: grid;
  grid-template-columns: repeat(6, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}

.summary-card {
  display: flex;
  flex-direction: column;
  gap: 6px;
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

.service-table {
  width: 100%;
}

.service-cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.service-display {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: #1d2129;
  font-size: 13px;
  font-weight: 500;
}

.critical-tag {
  height: 18px;
  padding: 0 5px;
  line-height: 16px;
}

.service-name {
  overflow: hidden;
  color: #86909c;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

.success-text {
  color: #00b42a;
}

.warning-text {
  color: #ff7d00;
}

.error-text {
  color: #f53f3f;
  font-weight: 500;
}

.muted-text {
  color: #4e5969;
}

@media (max-width: 1200px) {
  .summary-grid {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (max-width: 720px) {
  .summary-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
