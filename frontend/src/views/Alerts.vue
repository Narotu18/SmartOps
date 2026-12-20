<template>
  <div class="alerts-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">告警中心</h2>
        <p class="page-subtitle">集中查看风险告警与通知推送结果；未配置通知机器人时自动记录为站内告警；确认告警仅记录处理状态，不代表风险已恢复</p>
      </div>
    </div>

    <el-card shadow="never" class="filter-card">
      <el-form inline class="query-form" @submit.prevent="search">
        <el-form-item label="集群"><el-select v-model="filters.cluster_id" clearable filterable placeholder="全部集群"><el-option v-for="option in clusterOptions" :key="option.value" :label="option.label" :value="option.value" /></el-select></el-form-item>
        <el-form-item label="节点"><el-select v-model="filters.node_id" clearable filterable placeholder="全部节点"><el-option v-for="option in nodeOptions" :key="option.value" :label="option.label" :value="option.value" /></el-select></el-form-item>
        <el-form-item label="等级"><el-select v-model="filters.severity" clearable placeholder="全部等级"><el-option v-for="value in severities" :key="value" :value="value" :label="severityText(value)" /></el-select></el-form-item>
        <el-form-item label="推送状态"><el-select v-model="filters.push_status" clearable placeholder="全部状态"><el-option v-for="option in pushStatusOptions" :key="option.value" :label="option.label" :value="option.value" /></el-select></el-form-item>
        <el-form-item label="确认状态"><el-select v-model="filters.ack_status" clearable placeholder="全部状态"><el-option label="待确认" value="pending" /><el-option label="已确认" value="acked" /></el-select></el-form-item>
        <el-form-item label="通知方式"><el-select v-model="filters.channel" clearable placeholder="全部"><el-option v-for="option in channelOptions" :key="option.value" :label="option.label" :value="option.value" /></el-select></el-form-item>
        <el-form-item>
          <el-button type="primary" native-type="submit" :loading="loading">查询</el-button>
          <el-button @click="reset">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-alert v-if="error || actionError" :title="error || actionError" type="error" show-icon :closable="false" class="page-alert" />
    <el-alert v-if="retryResult" :type="retryResult.risk_exists ? 'warning' : 'success'" show-icon :closable="false" class="page-alert" :title="`重检结果：${retryResult.risk_exists ? '风险仍存在' : '风险未处于活动状态'}；事件 ${retryResult.risk_event_status}；评估 ${retryResult.evaluated_rules}，触发 ${retryResult.triggered_rules}。重检不重发通知。`" />

    <el-card shadow="never" class="table-card">
      <el-table v-loading="loading" :data="items" border stripe>
        <template #empty><el-empty description="暂无告警" /></template>
        <el-table-column label="等级" width="80">
          <template #default="{ row }">
            <span class="severity" :style="{ color: SEVERITY_COLORS[row.severity] || '#86909c' }">{{ severityText(row.severity) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="title" label="标题" min-width="200" show-overflow-tooltip />
        <el-table-column label="集群" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">{{ row.cluster_id ? (clusterNames[row.cluster_id] || `#${row.cluster_id}`) : '—' }}</template>
        </el-table-column>
        <el-table-column label="节点" min-width="140" show-overflow-tooltip>
          <template #default="{ row }">{{ row.node_id ? (nodeNames[row.node_id] || `#${row.node_id}`) : '—' }}</template>
        </el-table-column>
        <el-table-column label="管理 IP" min-width="140">
          <template #default="{ row }"><span class="mono-cell">{{ row.node_id ? (nodeIps[row.node_id] || '—') : '—' }}</span></template>
        </el-table-column>
        <el-table-column label="推送状态"><template #default="{ row }"><span class="push-status" :style="{ color: pushColors[row.push_status] || '#86909c' }">{{ labelOf(PUSH_STATUS_LABELS, row.push_status) }}</span></template></el-table-column>
        <el-table-column label="确认状态"><template #default="{ row }"><span class="ack-status" :style="{ color: ackColors[row.ack_status] || '#86909c' }">{{ labelOf(ACK_STATUS_LABELS, row.ack_status) }}</span></template></el-table-column>
        <el-table-column label="创建时间" min-width="180"><template #default="{ row }">{{ formatTime(row.created_at) }}</template></el-table-column>
        <el-table-column label="操作" min-width="300" fixed="right"><template #default="{ row }">
          <el-button link type="primary" :disabled="busy" @click="openDetail(row)">详情</el-button>
          <el-button link type="primary" :disabled="busy" @click="goAnalysis(row)">智能分析</el-button>
          <el-button link type="primary" :disabled="busy || !store.canOperate || row.ack_status === 'acked'" @click="openAck(row)">确认告警</el-button>
          <el-button link type="primary" :disabled="busy || !store.canOperate" @click="retry(row)">重新检测</el-button>
        </template></el-table-column>
      </el-table>
      <div class="pagination">
        <el-pagination v-model:current-page="page" v-model:page-size="pageSize" :page-sizes="[20, 50, 100]" :total="total" layout="total, sizes, prev, pager, next, jumper" @current-change="loadAlerts" @size-change="search" />
      </div>
    </el-card>

    <el-drawer v-model="detailOpen" title="告警详情（时间统一为 UTC）" size="65%">
      <el-alert v-if="detailError" :title="detailError" type="error" :closable="false" />
      <div v-loading="detailLoading">
        <el-descriptions v-if="detail" :column="1" border>
          <el-descriptions-item v-for="(value, key) in detail" :key="key" :label="key"><pre>{{ renderValue(key, value) }}</pre></el-descriptions-item>
        </el-descriptions>
        <el-empty v-else description="暂无详情" />
      </div>
    </el-drawer>
    <el-dialog v-model="ackOpen" title="确认告警（不代表风险已恢复）" width="520px" :close-on-click-modal="!busy" :before-close="closeAck">
      <el-input v-model="ackNote" type="textarea" maxlength="512" show-word-limit placeholder="确认备注" />
      <el-alert v-if="ackError" :title="ackError" type="error" :closable="false" />
      <template #footer><el-button :disabled="busy" @click="ackOpen = false">取消</el-button><el-button type="primary" :loading="busy" :disabled="!store.canOperate" @click="ack">提交确认</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { inject } from 'vue'
import { routerKey } from 'vue-router'
import { useAlerts } from '../composables/useAlerts.js'
const router = inject(routerKey, null)
import { formatTime, severities, labelOf } from '../utils/contracts.js'
import { SEVERITY_COLORS, SEVERITY_TEXT } from '../utils/format.js'
const { items, total, page, pageSize, loading, error, store, filters, detail, detailOpen, detailLoading, detailError, actionError, ackOpen, ackNote, ackError, busy, retryResult, clusterOptions, nodeOptions, clusterNames, nodeNames, nodeIps, loadAlerts, search, reset, openDetail, openAck, closeAck, ack, retry } = useAlerts()
function severityText(value) {
  return SEVERITY_TEXT[value] || value || '—'
}
function goAnalysis(row) {
  router?.push({ path: '/ai-analysis', query: { alert_id: row.id, auto: '1' } })
}
const CHANNEL_LABELS = { dingtalk: '钉钉', internal: '站内' }
const channelOptions = Object.entries(CHANNEL_LABELS).map(([value, label]) => ({ value, label }))
const PUSH_STATUS_LABELS = { pending: '待推送', success: '已推送', failed: '推送失败', retry: '待重试', suppressed: '已抑制', recorded: '已记录' }
const ACK_STATUS_LABELS = { pending: '待确认', acked: '已确认' }
const pushStatusOptions = Object.entries(PUSH_STATUS_LABELS).map(([value, label]) => ({ value, label }))
const pushColors = { pending: '#ff7d00', success: '#00b42a', failed: '#f53f3f', retry: '#ff7d00', suppressed: '#ff7d00', recorded: '#2f6fde' }
const ackColors = { pending: '#ff7d00', acked: '#00b42a' }
function renderValue(key, value) {
  if (key.endsWith('_at')) return formatTime(value)
  return value !== null && typeof value === 'object' ? JSON.stringify(value, null, 2) : value ?? '—'
}
</script>

<style scoped>
.alerts-page {
  padding: 20px;
  --el-color-success: #00b42a;
  --el-color-warning: #ff7d00;
  --el-color-danger: #f53f3f;
}

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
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
  color: #86909c;
  font-size: 13px;
}

.filter-card {
  margin-bottom: 16px;
}

.filter-card :deep(.el-form-item) {
  margin-bottom: 0;
}

.filter-card :deep(.el-select) {
  width: 150px;
}

.page-alert {
  margin-bottom: 16px;
}

.table-card {
  min-height: 320px;
}

.severity,
.push-status,
.ack-status {
  font-weight: 500;
}

.mono-cell {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  color: #4e5969;
}

.pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

pre {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  margin: 0;
}
</style>
