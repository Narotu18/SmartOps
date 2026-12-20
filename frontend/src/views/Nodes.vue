<template>
  <div class="nodes-page">
    <div class="page-header">
      <h2 class="page-title">节点资产</h2>
      <div>
        <el-button :loading="loading || clustersLoading" @click="refreshAll">刷新</el-button>
        <el-button type="primary" :disabled="!store.canOperate" @click="openCreate">新增节点</el-button>
      </div>
    </div>

    <el-card shadow="never" class="filter-card">
      <el-form :inline="true" :model="filters" @submit.prevent="handleSearch">
        <el-form-item label="集群">
          <el-select
            v-model="filters.cluster_id"
            placeholder="全部集群"
            clearable
            filterable
            :loading="clustersLoading"
            class="cluster-select"
          >
            <el-option
              v-for="cluster in clusters"
              :key="cluster.id"
              :label="`${cluster.name}（${cluster.cluster_code}）`"
              :value="cluster.id"
            />
          </el-select>
        </el-form-item>
        <el-form-item label="节点状态">
          <el-select v-model="filters.status" placeholder="全部状态" clearable class="status-select">
            <el-option label="在线" value="online" />
            <el-option label="离线" value="offline" />
            <el-option label="故障" value="fault" />
            <el-option label="未采集" value="uncollected" />
          </el-select>
        </el-form-item>
        <el-form-item label="定时采集">
          <el-select v-model="filters.monitor_enabled" placeholder="全部" clearable class="monitor-select">
            <el-option label="已开启" :value="true" />
            <el-option label="已关闭" :value="false" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="handleSearch">查询</el-button>
          <el-button @click="handleReset">重置</el-button>
        </el-form-item>
      </el-form>
      <el-alert
        v-if="clustersError"
        :title="`集群列表加载失败：${clustersError}`"
        type="warning"
        show-icon
        :closable="false"
      />
    </el-card>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" class="page-alert">
      <template #default>
        <el-button link type="primary" @click="refresh">重试</el-button>
      </template>
    </el-alert>

    <el-card shadow="never" class="table-card">
      <div v-if="selectedNodes.length" class="batch-bar">
        <span class="batch-count">已选 {{ selectedNodes.length }} 台节点</span>
        <el-button size="small" :disabled="!store.canOperate || batchBusy" @click="batchSetSchedule(true)">批量开启定时采集</el-button>
        <el-button size="small" :disabled="!store.canOperate || batchBusy" @click="batchSetSchedule(false)">批量关闭定时采集</el-button>
        <el-button size="small" :disabled="!store.canOperate || batchBusy" @click="openBatchPolicy">批量设置采集模板</el-button>
        <el-button size="small" type="primary" :loading="batchCollecting" :disabled="!store.canOperate || batchBusy" @click="batchCollect">批量手动采集</el-button>
        <el-button link size="small" @click="clearSelection">清空选择</el-button>
        <span class="batch-note">批量操作都会二次确认；手动采集不受定时开关影响，模板或集群停用的节点会被跳过并提示</span>
      </div>
      <el-table ref="tableRef" v-loading="loading" :data="items" border stripe @selection-change="handleSelectionChange">
        <el-table-column type="selection" width="46" />
        <el-table-column label="集群" min-width="150" show-overflow-tooltip>
          <template #default="{ row }">{{ clusterName(row.cluster_id) }}</template>
        </el-table-column>
        <el-table-column label="主机名" min-width="150" show-overflow-tooltip>
          <template #default="{ row }"><span class="hostname-cell">{{ row.hostname }}</span></template>
        </el-table-column>
        <el-table-column label="IP" min-width="140">
          <template #default="{ row }"><span class="mono-cell">{{ row.ip }}</span></template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag
              :color="NODE_STATUS_COLORS[row.status] || '#86909c'"
              effect="dark"
              class="status-tag"
            >
              {{ NODE_STATUS_LABELS[row.status] || row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="定时采集" width="100">
          <template #default="{ row }">
            <el-tag :color="row.monitor_enabled ? '#00b42a' : '#86909c'" effect="dark" class="status-tag">
              {{ row.monitor_enabled ? '已开启' : '已关闭' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="CPU / 内存 / 磁盘风险" min-width="260">
          <template #default="{ row }">
            <NodeRiskIndicators :node-id="row.id" />
          </template>
        </el-table-column>
        <el-table-column label="最近采集" min-width="235">
          <template #default="{ row }">
            <div class="last-collect-cell">
              <span>{{ formatDateTime(row.last_collect_at) }}</span>
              <el-tag
                v-if="collectingNodes[row.id]"
                color="#ff7d00"
                effect="dark"
                class="status-tag"
              >
                采集中
              </el-tag>
              <el-tag
                v-else-if="row.last_collect_status"
                :color="COLLECT_STATUS_COLORS[row.last_collect_status] || '#86909c'"
                effect="dark"
                class="status-tag"
              >
                {{ COLLECT_STATUS_LABELS[row.last_collect_status] || row.last_collect_status }}
              </el-tag>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="150" fixed="right" align="center">
          <template #default="{ row }">
            <el-button link type="primary" @click="openDetail(row)">详情</el-button>
            <el-dropdown
              trigger="click"
              class="row-actions-dropdown"
              @command="(command) => openAction(row, command)"
            >
              <el-button link type="primary" :disabled="actionVisible">更多操作</el-button>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item
                    v-for="action in nodeActions"
                    :key="action.key"
                    :command="action.key"
                    :disabled="!store.canOperate || actionVisible || (action.key === 'collect' && !!collectingNodes[row.id])"
                    :divided="action.key === 'delete'"
                    :class="{ 'danger-action': action.key === 'delete' }"
                  >
                    {{ action.label }}
                  </el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </template>
        </el-table-column>
      </el-table>

      <el-empty v-if="isEmpty" description="暂无节点数据" />

      <div v-if="total > 0" class="pagination">
        <el-pagination
          :current-page="page"
          :page-size="pageSize"
          :page-sizes="[10, 20, 50, 100]"
          :total="total"
          layout="total, sizes, prev, pager, next, jumper"
          @current-change="handlePageChange"
          @size-change="handlePageSizeChange"
        />
      </div>
    </el-card>
    <el-dialog v-model="batchPolicyVisible" title="批量设置采集模板" width="min(460px, 92vw)">
      <el-alert type="info" :closable="false" show-icon class="dialog-alert" :title="`将为已选的 ${selectedNodes.length} 台节点统一设置采集模板；不选择表示清空绑定，按模板作用域自动匹配`" />
      <el-form label-position="top">
        <el-form-item label="采集模板">
          <el-select v-model="batchPolicyId" clearable placeholder="不绑定（按作用域自动匹配）" :loading="policiesLoading" style="width: 100%">
            <el-option
              v-for="policy in policies"
              :key="policy.id"
              :label="`${policy.name}（${scopeLabel(policy)}）${policy.enabled ? '' : '（已停用，不可选择）'}`"
              :value="policy.id"
              :disabled="!policy.enabled"
            />
          </el-select>
          <div class="dialog-hint">停用的模板不可选择；不绑定表示清空节点单独绑定，让节点按“节点模板 → 集群模板 → 区域模板 → 全局模板”自动匹配</div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button :disabled="batchBusy" @click="batchPolicyVisible = false">取消</el-button>
        <el-button type="primary" :loading="batchBusy" @click="saveBatchPolicy">保存设置</el-button>
      </template>
    </el-dialog>
    <el-dialog v-model="nodePolicyVisible" title="节点采集设置" width="min(560px, 94vw)" :close-on-click-modal="!nodePolicySaving">
      <el-alert v-if="nodeCollectError" :title="nodeCollectError" type="error" show-icon :closable="false" class="dialog-alert" />
      <div class="node-collect-head">
        <span class="node-collect-name">{{ nodeCollect.hostname }}</span>
        <span class="node-collect-ip">{{ nodeCollect.ip }}</span>
      </div>
      <el-alert v-if="nodeCurrentPolicyDisabled" type="warning" show-icon :closable="false" class="dialog-alert" title="当前节点单独绑定的模板已停用，不能继续使用；请改选启用模板或清空绑定改为自动匹配。" />
      <el-form label-position="top">
        <el-form-item label="采集模板">
          <el-select v-model="nodeCollect.collect_policy_id" clearable :loading="policiesLoading" placeholder="不单独绑定（按作用域自动匹配）" style="width: 100%">
            <el-option
              v-for="policy in policies"
              :key="policy.id"
              :label="`${policy.name}（${scopeLabel(policy)}）${policy.enabled ? '' : '（已停用，不可选择）'}`"
              :value="policy.id"
              :disabled="!policy.enabled"
            />
          </el-select>
          <div v-if="nodeEffectivePreview" class="dialog-hint">
            当前实际生效：{{ nodeEffectivePreview.policy_name }}（{{ nodeEffectivePreview.policy_scope_label || '按作用域匹配' }}，版本 {{ nodeEffectivePreview.policy_version || '—' }}）
          </div>
        </el-form-item>
        <el-form-item label="开启定时采集">
          <el-switch v-model="nodeCollect.monitor_enabled" />
          <span class="dialog-hint inline-hint">关闭后只停止定时采集，仍然可以手动采集</span>
        </el-form-item>
        <el-form-item label="采集周期（秒）">
          <el-input-number v-model="nodeCollect.collect_interval_sec" :min="60" :max="3600" :step="60" />
          <span class="dialog-hint inline-hint">未显式绑定模板时作为节点兜底周期；绑定模板后以模板周期为准</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button :disabled="nodePolicySaving" @click="nodePolicyVisible = false">取消</el-button>
        <el-button type="primary" :loading="nodePolicySaving" @click="saveNodeCollectSettings">保存设置</el-button>
      </template>
    </el-dialog>
    <NodeActionDialog v-model="actionVisible" :node="selectedNode" :action="selectedAction" :clusters="clusters" @changed="handleNodeChanged" @collect-request="handleCollectRequested" />
    <NodeCreateDialog
      v-model="createVisible"
      :clusters="clusters"
      :initial-cluster-id="filters.cluster_id"
      @created="handleCreated"
      @cluster-created="loadClusters"
    />
  </div>
</template>

<script setup>
defineOptions({ name: 'OpsNodes' })
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox, ElNotification } from 'element-plus'
import { useUserStore } from '../stores/user.js'
import NodeCreateDialog from '../components/nodes/NodeCreateDialog.vue'
import NodeActionDialog from '../components/nodes/NodeActionDialog.vue'

import {
  batchCollectNodes,
  batchUpdateNodes,
  getCollectPreview,
  listClusters,
  listCollectPolicies,
  listNodeCollectRunItems,
  listNodes,
} from '../api/ops'
import NodeRiskIndicators from '../components/nodes/NodeRiskIndicators.vue'
import { collectNode } from '../api/node-actions.js'
import { useAsyncResource } from '../composables/useAsyncResource'
import { useQueryPage } from '../composables/useQueryPage'
import {
  COLLECT_STATUS_COLORS,
  COLLECT_STATUS_LABELS,
  formatDateTime,
  NODE_STATUS_COLORS,
  NODE_STATUS_LABELS,
} from '../utils/format'
import { errorText } from '../utils/contracts.js'

const route = useRoute()
const router = useRouter()
const store = useUserStore()
const createVisible = ref(false)
const actionVisible = ref(false)
const selectedNode = ref(null)
const selectedAction = ref('edit')
const tableRef = ref(null)
const selectedNodes = ref([])
const batchBusy = ref(false)
const batchCollecting = ref(false)
const collectingNodes = ref({})
let nodesAlive = true
const batchPolicyVisible = ref(false)
const batchPolicyId = ref(null)
const policies = ref([])
const policiesLoading = ref(false)
const nodePolicyVisible = ref(false)
const nodePolicySaving = ref(false)
const nodeCollectError = ref('')
const nodeEffectivePreview = ref(null)
const nodeCurrentPolicyDisabled = ref(false)
const nodeCollect = reactive({
  node_id: null,
  hostname: '',
  ip: '',
  collect_policy_id: null,
  monitor_enabled: true,
  collect_interval_sec: 300,
})

function handleSelectionChange(rows) {
  selectedNodes.value = Array.isArray(rows) ? rows : []
}

function clearSelection() {
  selectedNodes.value = []
  tableRef.value?.clearSelection?.()
}

function scopeLabel(policy) {
  if (policy.scope_label) return policy.scope_label
  if (policy.scope_type === 'global') return '全局'
  if (policy.scope_type === 'region') return `区域：${policy.scope_region || '未命名'}`
  if (policy.scope_type === 'cluster') return `集群 #${policy.scope_id}`
  if (policy.scope_type === 'node') return `节点 #${policy.scope_id}`
  return policy.scope_type || '未知范围'
}

async function ensurePolicies() {
  if (policies.value.length) return
  policiesLoading.value = true
  try {
    policies.value = await listCollectPolicies()
  } finally {
    policiesLoading.value = false
  }
}

async function openNodeCollectSettings(node) {
  if (!store.canOperate || !node) return
  nodeCollectError.value = ''
  nodeEffectivePreview.value = null
  nodeCollect.node_id = node.id
  nodeCollect.hostname = node.hostname
  nodeCollect.ip = node.ip
  nodeCollect.monitor_enabled = Boolean(node.monitor_enabled)
  nodeCollect.collect_interval_sec = Number(node.collect_interval_sec) || 300
  nodeCollect.collect_policy_id = node.collect_policy_id ?? null
  nodeCurrentPolicyDisabled.value = false
  nodePolicyVisible.value = true
  try {
    await ensurePolicies()
    const bound = policies.value.find((policy) => policy.id === node.collect_policy_id)
    if (bound && !bound.enabled) {
      nodeCurrentPolicyDisabled.value = true
      nodeCollect.collect_policy_id = null
    }
  } catch (reason) {
    nodeCollectError.value = errorText(reason)
  }
  try {
    nodeEffectivePreview.value = await getCollectPreview(node.id)
  } catch {
    nodeEffectivePreview.value = null
  }
}

async function saveNodeCollectSettings() {
  if (!store.canOperate || nodePolicySaving.value || !nodeCollect.node_id) return
  nodeCollectError.value = ''
  const interval = Number(nodeCollect.collect_interval_sec)
  if (!Number.isInteger(interval) || interval < 60 || interval > 3600) {
    nodeCollectError.value = '采集周期必须是 60 到 3600 秒之间的整数'
    return
  }
  const selected = policies.value.find((policy) => policy.id === nodeCollect.collect_policy_id)
  if (selected && !selected.enabled) {
    nodeCollectError.value = '已停用的模板不可选择，请选择启用模板或清空绑定'
    return
  }
  try {
    await ElMessageBox.confirm(
      `将修改节点“${nodeCollect.hostname}”的采集设置${selected ? `，绑定模板：“${selected.name}”` : '，改为按区域/集群/全局模板自动匹配'}，${nodeCollect.monitor_enabled ? '开启' : '关闭'}定时采集，确定保存吗？`,
      '确认修改节点采集设置',
      { type: 'warning', confirmButtonText: '确认保存', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  nodePolicySaving.value = true
  try {
    await batchUpdateNodes({
      node_ids: [nodeCollect.node_id],
      collect_policy_id: nodeCollect.collect_policy_id ?? null,
      monitor_enabled: Boolean(nodeCollect.monitor_enabled),
      collect_interval_sec: interval,
    })
    ElMessage.success('节点采集设置已保存')
    nodePolicyVisible.value = false
    await refresh()
  } catch (reason) {
    nodeCollectError.value = errorText(reason)
  } finally {
    nodePolicySaving.value = false
  }
}

async function batchSetSchedule(enabled) {
  if (!store.canOperate || batchBusy.value || !selectedNodes.value.length) return
  const label = enabled ? '开启' : '关闭'
  try {
    await ElMessageBox.confirm(
      `将为已选的 ${selectedNodes.value.length} 台节点${label}定时采集，手动采集不受影响，确定继续吗？`,
      `批量${label}定时采集`,
      { type: 'warning', confirmButtonText: '确认', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  batchBusy.value = true
  try {
    const result = await batchUpdateNodes({
      node_ids: selectedNodes.value.map((node) => node.id),
      monitor_enabled: enabled,
    })
    ElMessage.success(`已为 ${result.updated} 台节点${label}定时采集`)
    clearSelection()
    await refresh()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    batchBusy.value = false
  }
}

async function openBatchPolicy() {
  if (!store.canOperate || batchBusy.value || !selectedNodes.value.length) return
  batchPolicyId.value = null
  batchPolicyVisible.value = true
  policiesLoading.value = true
  try {
    policies.value = await listCollectPolicies()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    policiesLoading.value = false
  }
}

async function saveBatchPolicy() {
  if (batchBusy.value) return
  const selected = policies.value.find((policy) => policy.id === batchPolicyId.value)
  if (selected && !selected.enabled) {
    ElMessage.error('已停用的模板不可选择，请选择启用模板或清空绑定')
    return
  }
  try {
    await ElMessageBox.confirm(
      selected
        ? `将把已选的 ${selectedNodes.value.length} 台节点统一单独绑定模板“${selected.name}”；保存后这些节点会优先使用该模板，确定继续吗？`
        : `将清空已选的 ${selectedNodes.value.length} 台节点的单独模板绑定，改为按区域/集群/全局模板自动匹配，确定继续吗？`,
      '确认批量设置采集模板',
      { type: 'warning', confirmButtonText: '确认设置', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  batchBusy.value = true
  try {
    const result = await batchUpdateNodes({
      node_ids: selectedNodes.value.map((node) => node.id),
      collect_policy_id: batchPolicyId.value ?? null,
    })
    ElMessage.success(`已更新 ${result.updated} 台节点的采集模板`)
    batchPolicyVisible.value = false
    clearSelection()
    await refresh()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    batchBusy.value = false
  }
}

async function batchCollect() {
  if (!store.canOperate || batchBusy.value || batchCollecting.value || !selectedNodes.value.length) return
  try {
    await ElMessageBox.confirm(
      `将对已选的 ${selectedNodes.value.length} 台节点立即执行手动采集，期间可继续操作页面，耗时取决于节点数量与命令超时，确定继续吗？`,
      '批量手动采集',
      { type: 'warning', confirmButtonText: '开始采集', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  batchCollecting.value = true
  try {
    const result = await batchCollectNodes({
      node_ids: selectedNodes.value.map((node) => node.id),
    })
    const summary = `批量采集完成：成功 ${result.success} 台，失败 ${result.failed} 台`
    if (result.failed) {
      const firstError = (result.results || []).find((item) => item.status === 'failed')?.error
      ElMessage.warning(firstError ? `${summary}；首个失败原因：${firstError}` : summary)
    } else {
      ElMessage.success(summary)
    }
    await refresh()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    batchCollecting.value = false
  }
}

const nodeActions = [
  { key: 'edit', label: '编辑' },
  { key: 'collect_config', label: '采集设置（模板/定时）' },
  { key: 'collect', label: '手动采集' },
  { key: 'credential', label: '凭据轮换' },
  { key: 'test', label: '连接测试' },
  { key: 'delete', label: '删除' },
]
function openAction(node, action) {
  if (!store.canOperate || actionVisible.value) return
  if (action === 'collect_config') {
    void openNodeCollectSettings(node)
    return
  }
  selectedNode.value = { ...node }
  selectedAction.value = action
  actionVisible.value = true
}
async function handleCollectRequested({ id, node }) {
  if (!store.canOperate || collectingNodes.value[id]) return
  const hostname = node?.hostname || `节点 #${id}`
  collectingNodes.value = { ...collectingNodes.value, [id]: { hostname, startedAt: Date.now() } }
  ElNotification({ title: '后台采集已开始', message: `${hostname} 正在采集，期间可继续操作其他页面，完成后会提示结果`, type: 'info', duration: 3500 })
  try {
    const response = await collectNode(id)
    if (!response || typeof response.status !== 'string') throw new Error('采集响应格式无效')
    const statusLabels = { success: '采集成功', partial: '部分成功', failed: '采集失败', running: '采集中', queued: '排队中' }
    const label = statusLabels[response.status] || response.status
    const counts = `成功 ${response.items_success ?? '—'} 项 / 失败 ${response.items_failed ?? '—'} 项`
    if (!nodesAlive) return
    if (response.status === 'success') {
      ElNotification({ title: `${hostname} 采集完成`, message: `${label} · ${counts}`, type: 'success', duration: 5000 })
    } else {
      let detailText = response.error_msg || ''
      if (response.id) {
        try {
          const runDetail = await listNodeCollectRunItems(id, response.id, { loading: false, silent: true })
          const failedItems = (runDetail?.items || []).filter((item) => item.parse_status !== 'success')
          if (failedItems.length) {
            detailText = `问题项：${failedItems.map((item) => `${item.label || item.command_key}：${item.parse_error || '采集失败'}`).join('；')}`
          }
        } catch {
          // 明细查询失败时回退使用批次错误摘要
        }
      }
      ElNotification({ title: `${hostname} ${label}`, message: `${counts}${detailText ? `；${detailText}` : ''}`, type: response.status === 'partial' ? 'warning' : 'error', duration: 10000 })
    }
    await refresh()
  } catch (reason) {
    if (nodesAlive) {
      ElNotification({ title: `${hostname} 采集失败`, message: errorText(reason), type: 'error', duration: 8000 })
      await refresh()
    }
  } finally {
    const next = { ...collectingNodes.value }
    delete next[id]
    collectingNodes.value = next
  }
}

async function handleNodeChanged({ action }) {
  const messages = { edit: '节点编辑成功', delete: '节点删除成功', credential: '凭据轮换成功' }
  if (messages[action]) ElMessage.success(messages[action])
  await refresh()
  if (!error.value && page.value > 1 && items.value.length === 0) {
    await load(Math.max(1, Math.ceil(total.value / pageSize.value)), buildFilters())
  }
}

const filters = reactive({
  cluster_id: null,
  status: '',
  monitor_enabled: null,
})

const {
  items,
  loading,
  error,
  page,
  pageSize,
  total,
  isEmpty,
  load,
  refresh,
  changePage,
  changePageSize,
} = useQueryPage((params) => listNodes(params))

watch(items, () => {
  selectedNodes.value = []
})

const {
  data: clustersData,
  loading: clustersLoading,
  error: clustersError,
  load: loadClusters,
} = useAsyncResource(async () => {
  const firstPage = await listClusters({ page: 1, page_size: 100 })
  const items = [...firstPage.items]
  for (let page = 2; (page - 1) * 100 < firstPage.total; page += 1) {
    const result = await listClusters({ page, page_size: 100 })
    items.push(...result.items)
  }
  return { ...firstPage, items }
})

const clusters = computed(() =>
  Array.isArray(clustersData.value?.items) ? clustersData.value.items : [],
)

const clusterNameMap = computed(
  () => new Map(clusters.value.map((cluster) => [cluster.id, cluster.name])),
)

function clusterName(clusterId) {
  return clusterNameMap.value.get(clusterId) || `集群 #${clusterId}`
}

function parseClusterId(value) {
  const raw = Array.isArray(value) ? value[0] : value
  const parsed = Number(raw)
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null
}

function syncClusterQuery() {
  const current = parseClusterId(route.query.cluster_id)
  const next =
    Number.isInteger(filters.cluster_id) && filters.cluster_id > 0
      ? filters.cluster_id
      : null
  if (current === next) return Promise.resolve()
  const query = { ...route.query }
  if (next === null) {
    delete query.cluster_id
  } else {
    query.cluster_id = String(next)
  }
  return router.replace({ query })
}

function buildFilters() {
  const params = {}
  if (Number.isInteger(filters.cluster_id) && filters.cluster_id > 0) {
    params.cluster_id = filters.cluster_id
  }
  if (filters.status) {
    params.status = filters.status
  }
  if (typeof filters.monitor_enabled === 'boolean') {
    params.monitor_enabled = filters.monitor_enabled
  }
  return params
}

async function handleSearch() {
  await syncClusterQuery()
  return load(1, buildFilters())
}

async function handleReset() {
  filters.cluster_id = null
  filters.status = ''
  filters.monitor_enabled = null
  await syncClusterQuery()
  return load(1, {})
}

function handlePageChange(targetPage) {
  return changePage(targetPage, buildFilters())
}

function handlePageSizeChange(size) {
  return changePageSize(size, buildFilters())
}

function openCreate() {
  if (store.canOperate) createVisible.value = true
}

function refreshAll() {
  return Promise.all([refresh(), loadClusters()])
}

function handleCreated(node) {
  ElMessage.success(node?.connection_tested ? 'SSH 连接测试通过，机器资产已保存' : '机器资产已保存')
  return refreshAll()
}

function openDetail(row) {
  router.push(`/nodes/${row.id}`)
}

watch(
  () => route.query.cluster_id,
  (value) => {
    const clusterId = parseClusterId(value)
    if (clusterId === filters.cluster_id) return
    filters.cluster_id = clusterId
    load(1, buildFilters())
  },
)

onMounted(() => {
  filters.cluster_id = parseClusterId(route.query.cluster_id)
  loadClusters()
  load(1, buildFilters())
})

onBeforeUnmount(() => {
  nodesAlive = false
})
</script>

<style scoped>
.nodes-page {
  padding: 20px;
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

.filter-card {
  margin-bottom: 16px;
}

.cluster-select {
  width: 220px;
}

.status-select {
  width: 140px;
}

.monitor-select {
  width: 120px;
}

.page-alert {
  margin-bottom: 16px;
}

.table-card {
  min-height: 320px;
}

.status-tag {
  border: none;
  color: #ffffff;
}

.last-collect-cell {
  display: flex;
  align-items: center;
  gap: 8px;
  white-space: nowrap;
}

.hostname-cell {
  font-weight: 500;
  color: #1d2129;
}

.mono-cell {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 13px;
  color: #4e5969;
}

.row-actions-dropdown {
  margin-left: 8px;
  vertical-align: middle;
}

.row-actions-dropdown :deep(.el-tooltip__trigger) {
  padding: 0;
  height: auto;
  font-size: inherit;
}

:deep(.danger-action) {
  color: #f53f3f;
}

.batch-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  margin-bottom: 12px;
  border: 1px solid #d9e7ff;
  border-radius: 6px;
  background: #f4f8ff;
}

.batch-count {
  font-size: 13px;
  font-weight: 600;
  color: #165dff;
}

.batch-note {
  color: #86909c;
  font-size: 12px;
}

.dialog-hint {
  width: 100%;
  margin-top: 6px;
  color: #86909c;
  font-size: 12px;
  line-height: 1.5;
}

.inline-hint {
  width: auto;
  margin-top: 0;
  margin-left: 10px;
}

.node-collect-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
  margin-bottom: 12px;
}

.node-collect-name {
  font-size: 15px;
  font-weight: 600;
  color: #1d2129;
}

.node-collect-ip {
  color: #86909c;
  font-size: 12px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
}

.pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}
</style>

