<template>
  <section v-loading="loading" class="kernel-tab">
    <div class="filter-bar">
      <el-form inline class="tab-form" @submit.prevent="search">
        <el-form-item label="时间窗口">
          <el-select v-model="filters.window" clearable placeholder="按模板保留窗口">
            <el-option v-for="option in WINDOW_OPTIONS" :key="option.value" :label="option.label" :value="option.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="严重级别">
          <el-select v-model="filters.severity" clearable placeholder="全部级别">
            <el-option v-for="level in SEVERITY_ORDER" :key="level" :value="level" :label="severityLabel(level)" />
          </el-select>
        </el-form-item>
        <el-form-item label="类别">
          <el-select v-model="filters.category" clearable placeholder="全部类别">
            <el-option v-for="option in categoryOptions" :key="option.value" :label="option.label" :value="option.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="自定义时间">
          <el-date-picker v-model="range" type="datetimerange" range-separator="至" start-placeholder="开始时间" end-placeholder="结束时间" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="search">查询</el-button>
          <el-button @click="clearFilters">重置</el-button>
          <el-button :loading="loading" @click="refresh">刷新</el-button>
        </el-form-item>
      </el-form>
      <div class="filter-hint">
        仅记录对系统运行有风险的内核日志，普通信息类日志不采集；选择自定义时间范围时优先按范围查询
      </div>
    </div>

    <el-alert v-if="error || validationError" :title="error || validationError" type="error" show-icon :closable="false" class="tab-alert" />

    <section v-if="summary" class="panel summary-panel">
      <div class="summary-main">
        <div class="summary-block">
          <span class="summary-label">风险事件总数</span>
          <span class="summary-value">{{ formatNumber(summary.total) }}</span>
        </div>
        <div class="summary-block">
          <span class="summary-label">最近事件时间</span>
          <span class="summary-text">{{ formatDateTime(summary.last_event_at) }}</span>
        </div>
        <div class="summary-block summary-wide">
          <span class="summary-label">级别分布</span>
          <div class="chip-list">
            <el-tag
              v-for="(count, level) in summary.by_severity"
              :key="level"
              :color="SEVERITY_COLORS[level] || '#86909c'"
              effect="dark"
              class="solid-tag"
            >
              {{ severityLabel(level) }} {{ formatNumber(count) }}
            </el-tag>
            <span v-if="!Object.keys(summary.by_severity || {}).length" class="empty-hint">暂无风险事件</span>
          </div>
        </div>
        <div class="summary-block summary-wide">
          <span class="summary-label">类别分布</span>
          <div class="chip-list">
            <el-tag
              v-for="(count, category) in summary.by_category"
              :key="category"
              type="info"
              effect="plain"
            >
              {{ kernelCategoryLabel(category) }} {{ formatNumber(count) }}
            </el-tag>
            <span v-if="!Object.keys(summary.by_category || {}).length" class="empty-hint">暂无风险事件</span>
          </div>
        </div>
      </div>
    </section>

    <el-table :data="items" border stripe>
      <template #empty>
        <el-empty v-if="isEmpty" description="当前时间范围内暂无内核风险事件" :image-size="70" />
        <span v-else>{{ loading ? '加载中' : '加载失败' }}</span>
      </template>
      <el-table-column label="事件时间" min-width="165">
        <template #default="{ row }">{{ formatDateTime(row.event_time || row.collected_at) }}</template>
      </el-table-column>
      <el-table-column label="严重级别" width="105">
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
      <el-table-column label="风险类型" min-width="190">
        <template #default="{ row }">
          <div class="risk-title">{{ row.risk_title || kernelCategoryLabel(row.category) }}</div>
          <div class="risk-code">{{ row.normalized_code || '—' }}</div>
        </template>
      </el-table-column>
      <el-table-column label="影响与建议" min-width="340">
        <template #default="{ row }">
          <div class="impact-line">{{ row.risk_impact || '内核检测到异常，请结合原始日志判断影响范围' }}</div>
          <div class="advice-line">{{ row.risk_advice || '登录节点查看完整内核日志与硬件状态，必要时联系运维处理' }}</div>
        </template>
      </el-table-column>
      <el-table-column label="原始日志" min-width="280" show-overflow-tooltip>
        <template #default="{ row }"><span class="raw-line">{{ row.raw_line || '—' }}</span></template>
      </el-table-column>
      <el-table-column label="次数" width="75" align="right">
        <template #default="{ row }">{{ formatNumber(row.occurrence_count) }}</template>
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
import { listNodeKernelEvents } from '../../api/ops.js'
import { useNodeEventPage } from '../../composables/useNodeEventPage.js'
import { formatDateTime, formatNumber, SEVERITY_ORDER, SEVERITY_COLORS, SEVERITY_LABELS } from '../../utils/format.js'

const props = defineProps({ nodeId: { type: Number, required: true } })

const WINDOW_OPTIONS = [
  { value: '1h', label: '近 1 小时' },
  { value: '1d', label: '近 1 天' },
  { value: '1w', label: '近 1 周' },
  { value: '1mo', label: '近 1 月' },
]

const CATEGORY_OPTIONS = [
  { value: 'MCE', label: '机器检查' },
  { value: 'KERNEL', label: '内核严重异常' },
  { value: 'CPU', label: 'CPU' },
  { value: 'OOM', label: '内存耗尽' },
  { value: 'EDAC', label: '内存纠错' },
  { value: 'EXT4', label: '文件系统' },
  { value: 'IO_ERROR', label: '磁盘 IO 错误' },
  { value: 'STORAGE', label: '存储设备' },
  { value: 'RAID', label: 'RAID' },
  { value: 'NIC', label: '网卡' },
  { value: 'PCI', label: 'PCIe' },
  { value: 'THERMAL', label: '温度与散热' },
  { value: 'MEMORY', label: '内存分配' },
  { value: 'USB', label: 'USB 设备' },
]
const categoryOptions = CATEGORY_OPTIONS

const { filters, range, validationError, items, summary, loading, error, isEmpty, page, pageSize, total, search, clearFilters, refresh, changePage, changePageSize } = useNodeEventPage(props, listNodeKernelEvents, { severity: '', category: '', window: '' })

const KERNEL_CATEGORY_LABELS = {
  MCE: '机器检查',
  KERNEL: '内核严重异常',
  EDAC: '内存纠错',
  OOM: '内存耗尽',
  EXT4: '文件系统',
  IO_ERROR: '磁盘 IO 错误',
  STORAGE: '存储设备',
  RAID: 'RAID',
  NIC: '网卡',
  PCI: 'PCIe',
  USB: 'USB 设备',
  THERMAL: '温度与散热',
  MEMORY: '内存分配',
  CPU: 'CPU 锁定与阻塞',
  OTHER: '其他',
}

function isBlankKey(value) {
  return value === null || value === undefined || value === '' || value === 'None' || value === 'null'
}

function severityLabel(value) {
  if (isBlankKey(value)) return '未分级'
  return SEVERITY_LABELS[value] || value
}

function kernelCategoryLabel(category) {
  if (isBlankKey(category)) return '未分类'
  const key = String(category)
  return KERNEL_CATEGORY_LABELS[key] || KERNEL_CATEGORY_LABELS[key.toUpperCase()] || key
}
</script>

<style scoped>
.kernel-tab {
  min-height: 260px;
}

.filter-bar {
  margin-bottom: 16px;
  padding: 14px 16px 10px;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  background: #fafbfc;
}

.tab-form :deep(.el-form-item) {
  margin-bottom: 10px;
}

.tab-form :deep(.el-select) {
  width: 170px;
}

.filter-hint {
  margin-bottom: 10px;
  color: #86909c;
  font-size: 12px;
  line-height: 1.55;
}

.tab-alert {
  margin-bottom: 16px;
}

.summary-panel {
  margin-bottom: 16px;
  padding: 14px 16px;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  background: #fff;
}

.summary-main {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px 24px;
}

.summary-block {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.summary-label {
  color: #86909c;
  font-size: 12px;
}

.summary-value {
  color: #1d2129;
  font-size: 24px;
  font-weight: 600;
  line-height: 1.1;
}

.summary-text {
  color: #1d2129;
  font-size: 14px;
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

.risk-title {
  color: #1d2129;
  font-size: 13px;
  font-weight: 500;
}

.risk-code {
  margin-top: 2px;
  color: #86909c;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 11px;
}

.raw-line {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  color: #4e5969;
}

.impact-line {
  color: #4e5969;
  font-size: 12px;
  line-height: 1.5;
}

.advice-line {
  margin-top: 2px;
  color: #86909c;
  font-size: 12px;
  line-height: 1.5;
}

.solid-tag {
  border: none;
  color: #fff;
}

.pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

@media (max-width: 900px) {
  .summary-main {
    grid-template-columns: 1fr;
  }
}
</style>
