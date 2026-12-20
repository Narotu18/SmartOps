<template>
  <div class="collect-policies-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">采集模板</h2>
      </div>
      <div>
        <span class="scheduler-state">
          定时调度：
          <el-tag :type="scheduler?.enabled ? 'success' : 'info'" size="small" effect="plain">
            {{ scheduler?.enabled ? `运行中（每 ${scheduler.tick_sec} 秒检查）` : '未启用' }}
          </el-tag>
        </span>
        <el-button :loading="loading" @click="loadData">刷新</el-button>
        <el-button v-if="!globalExists" :disabled="!store.canOperate || saving" @click="createDefault">生成默认模板</el-button>
        <el-button type="primary" :disabled="!store.canOperate" @click="openCreate">新建模板</el-button>
      </div>
    </div>

    <el-card shadow="never" class="table-card">
      <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" />
      <el-table v-else :data="policies" v-loading="loading" border stripe>
        <template #empty>
          <el-empty description="暂无采集模板，请生成默认模板或新建模板">
            <el-button v-if="store.canOperate && !globalExists" type="primary" @click="createDefault">生成默认模板</el-button>
          </el-empty>
        </template>
        <el-table-column prop="name" label="模板名称" min-width="160" show-overflow-tooltip />
        <el-table-column prop="scope_label" label="作用域" min-width="170" show-overflow-tooltip />
        <el-table-column label="启用项" width="120" align="center">
          <template #default="{ row }">
            {{ enabledItemCount(row) }} / {{ catalog.length || '—' }} 项
          </template>
        </el-table-column>
        <el-table-column label="采集周期 基础/RAID/内核" width="210" align="right">
          <template #default="{ row }">{{ row.interval_sec }} / {{ row.raid_interval_sec }} / {{ row.kernel_interval_sec }} 秒</template>
        </el-table-column>
        <el-table-column label="事件保留窗口" width="190">
          <template #default="{ row }">
            <div class="retention-cell">
              <span>硬件 {{ retentionLabel(row.ipmi_retention_value ?? 1, row.ipmi_retention_unit || 'day') }}</span>
              <span>内核 {{ retentionLabel(row.kernel_retention_value ?? 7, row.kernel_retention_unit || 'day') }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag :color="row.enabled ? '#00b42a' : '#86909c'" effect="dark" class="status-tag">
              {{ row.enabled ? '启用' : '停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="210" fixed="right" align="center">
          <template #default="{ row }">
            <el-button link type="primary" :disabled="!store.canOperate" @click="openEdit(row)">编辑</el-button>
            <el-button
              link
              :type="row.enabled ? 'warning' : 'success'"
              :disabled="!store.canOperate || saving"
              @click="toggleEnabled(row)"
            >
              {{ row.enabled ? '停用' : '启用' }}
            </el-button>
            <el-button link type="danger" :disabled="!store.canOperate || saving" @click="removePolicy(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-card shadow="never" class="catalog-card">
      <template #header>
        <div class="card-header">
          <div>
            <span>采集项目录</span>
          </div>
          <div class="card-actions">
            <span v-if="catalogSelection.length" class="selection-count">已选 {{ catalogSelection.length }} 项</span>
            <el-button v-if="hiddenCatalog.length" size="small" :disabled="!store.canOperate || saving" @click="hiddenDialogVisible = true">恢复已移除内置项（{{ hiddenCatalog.length }}）</el-button>
            <el-button size="small" :disabled="!store.canOperate || saving || !catalogSelection.length" @click="batchToggleCatalog(true)">批量启用</el-button>
            <el-button size="small" :disabled="!store.canOperate || saving || !catalogSelection.length" @click="batchToggleCatalog(false)">批量停用</el-button>
            <el-button size="small" type="primary" :disabled="!store.canOperate" @click="openCustomDialog()">新增自定义采集项</el-button>
          </div>
        </div>
      </template>
      <el-alert v-if="catalogError" :title="catalogError" type="error" show-icon :closable="false" />
      <el-table v-else ref="catalogTable" :data="catalog" v-loading="loading" border stripe @selection-change="onCatalogSelectionChange">
        <template #empty><el-empty description="暂无可用采集项" :image-size="60" /></template>
        <el-table-column type="selection" width="46" :selectable="() => store.canOperate" />
        <el-table-column label="采集项" min-width="200">
          <template #default="{ row }">
            <span class="catalog-label">{{ row.label }}</span>
            <el-tag :type="row.item_type === 'event' ? 'warning' : 'primary'" effect="plain" size="small" class="item-type-tag">
              {{ row.item_type === 'event' ? '事件' : '资源' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="类别" width="110">
          <template #default="{ row }">
            <el-tag type="info" effect="plain" size="small">{{ categoryLabel(row.category) }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="全局启用" width="110">
          <template #default="{ row }">
            <el-tag :type="row.default_enabled ? 'success' : 'info'" effect="plain" size="small">
              {{ row.default_enabled ? '已启用' : '已停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="description" label="用途说明" min-width="230" show-overflow-tooltip />
        <el-table-column label="动作" min-width="300" show-overflow-tooltip>
          <template #default="{ row }">
            <code class="command-text">{{ row.command_text }}</code>
            <div v-if="row.exclude_keywords?.length" class="filter-summary">结果过滤：{{ row.exclude_keywords.join('、') }}</div>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="280" align="center" fixed="right">
          <template #default="{ row }">
            <el-button
              link
              :type="row.default_enabled ? 'warning' : 'success'"
              :disabled="!store.canOperate || saving"
              @click="toggleCatalogItem(row)"
            >{{ row.default_enabled ? '停用' : '启用' }}</el-button>
            <el-button link type="primary" :disabled="!store.canOperate" @click="openCatalogDialog(row)">编辑</el-button>
            <el-button link type="danger" :disabled="!store.canOperate || saving" @click="removeCatalogItem(row)">删除</el-button>
            <el-button v-if="row.source === 'builtin' && row.has_override" link type="warning" :disabled="!store.canOperate || saving" @click="resetBuiltinItem(row)">恢复默认</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog
      v-model="dialogVisible"
      :title="editing ? '编辑采集模板' : '新建采集模板'"
      width="min(900px, 96vw)"
      :close-on-click-modal="!saving"
      :before-close="closeDialog"
    >
      <el-alert
        v-if="formError"
        :title="formError"
        type="error"
        show-icon
        :closable="false"
        class="dialog-alert"
      />
      <el-form label-position="top">
        <div class="form-grid">
          <el-form-item label="模板名称" required>
            <el-input v-model="form.name" maxlength="64" placeholder="例如：生产集群标准巡检" />
          </el-form-item>
          <el-form-item label="作用域" required>
            <el-select v-model="form.scope_type" :disabled="saving" @change="handleScopeTypeChange">
              <el-option label="全局（所有节点默认）" value="global" />
              <el-option label="区域（按集群区域字段匹配）" value="region" />
              <el-option label="集群" value="cluster" />
              <el-option label="节点" value="node" />
            </el-select>
          </el-form-item>
          <el-form-item v-if="form.scope_type === 'region'" label="目标区域" required>
            <el-select v-model="form.scope_region" filterable :loading="scopeLoading" :disabled="saving" placeholder="请选择区域">
              <el-option v-for="region in regionOptions" :key="region" :label="region" :value="region" />
            </el-select>
            <div class="field-hint">区域来自集群管理里的“区域”字段；同一区域可包含多个集群和节点</div>
          </el-form-item>
          <el-form-item v-else-if="form.scope_type !== 'global'" :label="form.scope_type === 'cluster' ? '目标集群' : '目标节点'" required>
            <el-select v-model="form.scope_id" filterable :loading="scopeLoading" :disabled="saving" placeholder="请选择作用域对象">
              <el-option
                v-for="option in scopeOptions"
                :key="option.id"
                :label="option.label"
                :value="option.id"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="是否启用">
            <el-switch v-model="form.enabled" :disabled="saving" />
          </el-form-item>
          <el-form-item label="基础采集周期（秒）">
            <el-input-number v-model="form.interval_sec" :min="60" :max="3600" :disabled="saving" />
          </el-form-item>
          <el-form-item label="RAID 采集周期（秒）">
            <el-input-number v-model="form.raid_interval_sec" :min="60" :max="86400" :disabled="saving" />
          </el-form-item>
          <el-form-item label="内核日志周期（秒）">
            <el-input-number v-model="form.kernel_interval_sec" :min="60" :max="86400" :disabled="saving" />
          </el-form-item>
          <el-form-item label="单命令超时（秒）">
            <el-input-number v-model="form.timeout_sec" :min="1" :max="300" :disabled="saving" />
          </el-form-item>
          <el-form-item label="失败重试次数">
            <el-input-number v-model="form.retry_times" :min="0" :max="4" :disabled="saving" />
          </el-form-item>
        </div>
        <div class="retention-grid">
          <el-form-item label="硬件事件保留窗口">
            <div class="retention-row">
              <el-input-number v-model="form.ipmi_retention_value" :min="1" :max="999" :disabled="saving" controls-position="right" />
              <el-select v-model="form.ipmi_retention_unit" :disabled="saving">
                <el-option v-for="option in RETENTION_UNITS" :key="option.value" :label="option.label" :value="option.value" />
              </el-select>
            </div>
          </el-form-item>
          <el-form-item label="内核风险事件保留窗口">
            <div class="retention-row">
              <el-input-number v-model="form.kernel_retention_value" :min="1" :max="999" :disabled="saving" controls-position="right" />
              <el-select v-model="form.kernel_retention_unit" :disabled="saving">
                <el-option v-for="option in RETENTION_UNITS" :key="option.value" :label="option.label" :value="option.value" />
              </el-select>
            </div>
          </el-form-item>
        </div>
        <div class="field-hint">
          仅保留窗口内的硬件事件与内核风险事件；超出窗口的历史事件不再入库并自动清理。硬件事件按 BMC 事件时间判断，月按 30 天计算。
        </div>
      </el-form>

      <div class="items-section">
        <div class="items-header">
          <span class="items-title">采集项范围</span>
          <span class="items-caption">已启用 {{ enabledCount }} / {{ catalog.length }} 项；关闭的采集项不会执行，也不会产生对应数据</span>
        </div>
        <div class="items-list">
          <div v-for="item in catalog" :key="item.key" class="item-row">
            <el-switch v-model="itemEnabled[item.key]" :disabled="saving" />
            <div class="item-main">
              <div class="item-title-line">
                <span class="item-label">{{ item.label }}</span>
                <el-tag type="info" effect="plain" size="small">{{ categoryLabel(item.category) }}</el-tag>
                <el-tag :type="item.default_enabled ? 'success' : 'info'" effect="plain" size="small">
                  {{ item.default_enabled ? '默认启用' : '默认停用' }}
                </el-tag>
              </div>
              <div class="item-desc">{{ item.description }}</div>
              <div v-if="overrideOpen[item.key]" class="override-editor">
                <el-input
                  v-model="commandOverrides[item.key]"
                  type="textarea"
                  :rows="2"
                  maxlength="512"
                  placeholder="留空表示使用该采集项当前命令；支持管道、重定向与 shell 组合，请确认命令符合预期"
                  :disabled="saving"
                />
                <div class="override-actions">
                  <el-button link type="primary" size="small" @click="clearOverride(item.key)">取消本模板覆盖</el-button>
                  <el-button link size="small" @click="toggleOverride(item)">收起</el-button>
                </div>
              </div>
              <code v-else class="item-command">{{ commandOverrides[item.key] || item.command_text }}</code>
              <div v-if="!overrideOpen[item.key]" class="override-actions">
                <el-button link type="primary" size="small" @click="toggleOverride(item)">仅在本模板覆盖命令</el-button>
                <el-tag v-if="commandOverrides[item.key]" type="warning" effect="plain" size="small">本模板已覆盖</el-tag>
              </div>
            </div>
          </div>
        </div>
      </div>

      <el-alert
        type="info"
        show-icon
        :closable="false"
        class="dialog-alert"
        title="采集模板只负责“采什么、多久采”；资源阈值、故障日志与硬件健康告警统一在“风险规则”页面配置，规则会自动关联到对应采集项。"
      />

      <template #footer>
        <el-button :disabled="saving" @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" :disabled="!store.canOperate" @click="savePolicy">保存模板</el-button>
      </template>
    </el-dialog>

    <el-dialog
      v-model="customDialogVisible"
      :title="catalogDialogTitle"
      width="min(680px, 94vw)"
      :close-on-click-modal="!saving"
    >
      <el-alert v-if="customFormError" :title="customFormError" type="error" show-icon :closable="false" class="dialog-alert" />
      <el-alert type="warning" show-icon :closable="false" class="dialog-alert" title="命令会以节点 SSH 用户执行；开发阶段已放开只读白名单与管道限制，请自行确认命令安全并避免影响业务。" />
      <el-alert v-if="editingBuiltin && catalogEditing?.has_override" type="info" show-icon :closable="false" class="dialog-alert" title="该项已覆盖内置默认，可在采集项目录点击“恢复默认”还原。" />
      <el-form label-position="top">
        <div class="form-grid">
          <el-form-item label="采集项名称" required>
            <el-input v-model="customForm.name" maxlength="64" placeholder="例如：IPMI SEL 自定义参数采集" :disabled="saving" />
          </el-form-item>
          <el-form-item label="类别">
            <el-select v-model="customForm.category" :disabled="saving">
              <el-option v-for="(label, key) in CATEGORY_LABELS" :key="key" :label="label" :value="key" />
            </el-select>
          </el-form-item>
          <el-form-item v-if="editingBuiltin" label="输出解析方式">
            <el-input :model-value="`${parserLabel(catalogEditing?.parser)}（内置解析器固定，不可修改）`" disabled />
          </el-form-item>
          <el-form-item v-else label="输出解析方式">
            <el-select v-model="customForm.parser_key" :disabled="saving">
              <el-option label="原文快照（在“自定义采集结果”页签查看）" value="raw" />
              <el-option label="IPMI SEL 事件（按 | 分隔记录解析）" value="ipmi_sel" />
              <el-option label="内核日志事件（dmesg 格式）" value="dmesg" />
              <el-option label="系统日志事件（逐行分类）" value="log_events" />
            </el-select>
          </el-form-item>
          <el-form-item label="新建模板时默认启用">
            <el-switch v-model="customForm.default_enabled" :disabled="saving" />
          </el-form-item>
        </div>
        <el-form-item label="用途说明">
          <el-input v-model="customForm.description" maxlength="255" placeholder="说明采集目的与输出含义" :disabled="saving" />
        </el-form-item>
        <el-form-item label="采集命令" required>
          <el-input v-model="customForm.command_text" type="textarea" :rows="3" maxlength="512" show-word-limit placeholder="例如：df -hP | grep -v docker 或 ipmitool sel elist" :disabled="saving" />
        </el-form-item>
        <el-form-item label="结果过滤">
          <el-input
            v-model="customForm.exclude_keywords_text"
            maxlength="240"
            placeholder="排除包含关键字的记录或日志行，多个关键字用逗号分隔，例如 overlay,docker"
            :disabled="saving"
          />
          <div class="filter-hint">平台在远端命令返回后过滤，不参与命令执行；例如 df 采集填入 overlay,docker 可去掉容器挂载层。</div>
          <div v-if="editingBuiltin && catalogEditing?.key === 'df -h'" class="filter-presets">
            <el-button link type="primary" size="small" :disabled="saving" @click="applyDfFilterPreset">填入推荐过滤 overlay,docker</el-button>
          </div>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button :disabled="saving" @click="customDialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" :disabled="!store.canOperate" @click="saveCustomItem">保存采集项</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="hiddenDialogVisible" title="已移除的内置采集项" width="min(720px, 94vw)">
      <el-table :data="hiddenCatalog" border stripe>
        <template #empty><el-empty description="暂无已移除的内置采集项" :image-size="60" /></template>
        <el-table-column prop="label" label="采集项" min-width="150" />
        <el-table-column prop="description" label="用途说明" min-width="220" show-overflow-tooltip />
        <el-table-column label="动作" min-width="220" show-overflow-tooltip>
          <template #default="{ row }"><code class="command-text">{{ row.command_text }}</code></template>
        </el-table-column>
        <el-table-column label="操作" width="100" align="center">
          <template #default="{ row }">
            <el-button link type="primary" :disabled="!store.canOperate || saving" @click="restoreBuiltinItem(row)">恢复</el-button>
          </template>
        </el-table-column>
      </el-table>
      <template #footer>
        <el-button @click="hiddenDialogVisible = false">关闭</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  createCollectPolicy,
  createCustomCollectItem,
  deleteCollectPolicy,
  deleteCustomCollectItem,
  ensureDefaultCollectPolicy,
  getCollectCatalog,
  getCollectScheduler,
  listClusters,
  listCollectPolicies,
  listNodes,
  removeBuiltinCollectItem,
  resetBuiltinCollectItem,
  restoreBuiltinCollectItem,
  updateBuiltinCollectItem,
  updateCollectPolicy,
  updateCustomCollectItem,
} from '../api/ops.js'
import { useUserStore } from '../stores/user.js'
import { errorText } from '../utils/contracts.js'

const store = useUserStore()
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const catalogError = ref('')
const catalog = ref([])
const hiddenCatalog = ref([])
const hiddenDialogVisible = ref(false)
const catalogTable = ref(null)
const catalogSelection = ref([])
const policies = ref([])
const scheduler = ref(null)
const commandOverrides = reactive({})
const overrideOpen = reactive({})
const customDialogVisible = ref(false)
const customEditing = ref(null)
const catalogEditing = ref(null)
const editingBuiltin = computed(() => catalogEditing.value?.source === 'builtin')
const catalogDialogTitle = computed(() => {
  if (editingBuiltin.value) return '编辑内置采集项'
  return customEditing.value ? '编辑自定义采集项' : '新增自定义采集项'
})
const customFormError = ref('')
const customForm = reactive({
  name: '',
  category: 'hardware',
  description: '',
  command_text: '',
  exclude_keywords_text: '',
  parser_key: 'raw',
  default_enabled: false,
})
const clusters = ref([])
const nodes = ref([])
const scopeLoading = ref(false)
const scopesLoaded = ref(false)
const autoInitTried = ref(false)

const dialogVisible = ref(false)
const editing = ref(null)
const formError = ref('')
const form = reactive({
  name: '',
  scope_type: 'global',
  scope_id: null,
  scope_region: '',
  interval_sec: 300,
  raid_interval_sec: 900,
  kernel_interval_sec: 600,
  ipmi_retention_value: 1,
  ipmi_retention_unit: 'day',
  kernel_retention_value: 7,
  kernel_retention_unit: 'day',
  timeout_sec: 20,
  retry_times: 1,
  enabled: true,
  alert_rules: [],
})
const itemEnabled = reactive({})

const globalExists = computed(() => policies.value.some((policy) => policy.scope_type === 'global'))
const enabledCount = computed(() => catalog.value.filter((item) => itemEnabled[item.key] !== false).length)
const scopeOptions = computed(() => {
  if (form.scope_type === 'cluster') {
    return clusters.value.map((cluster) => ({ id: cluster.id, label: `${cluster.name}（${cluster.cluster_code}）` }))
  }
  if (form.scope_type === 'node') {
    return nodes.value.map((node) => ({ id: node.id, label: `${node.hostname}（${node.ip}）` }))
  }
  return []
})
const regionOptions = computed(() =>
  [...new Set(clusters.value.map((cluster) => String(cluster.region || '').trim()).filter(Boolean))],
)

const RETENTION_UNITS = [
  { value: 'minute', label: '分钟' },
  { value: 'hour', label: '小时' },
  { value: 'day', label: '天' },
  { value: 'week', label: '周' },
  { value: 'month', label: '月' },
]
const RETENTION_UNIT_LABELS = Object.fromEntries(RETENTION_UNITS.map((item) => [item.value, item.label]))

function retentionLabel(value, unit) {
  return `${Number(value) || 1}${RETENTION_UNIT_LABELS[unit] || '天'}`
}

const CATEGORY_LABELS = {
  cpu: 'CPU',
  memory: '内存',
  filesystem: '文件系统',
  disk: '磁盘 IO',
  kernel: '内核日志',
  services: '服务状态',
  network: '网络',
  raid: 'RAID',
  ipmi: 'IPMI 硬件日志',
  hardware: '硬件健康',
  other: '其他',
}

const PARSER_LABELS = {
  raw: '原文快照',
  dmesg: '内核日志事件',
  log_events: '系统日志事件',
  ipmi_sel: 'IPMI SEL',
}

function parserLabel(parser) {
  return PARSER_LABELS[parser] || parser || '原文快照'
}

function categoryLabel(category) {
  return CATEGORY_LABELS[category] || category || '其他'
}

function itemIsEnabled(flags, item) {
  if (Object.prototype.hasOwnProperty.call(flags, item.key)) return flags[item.key] !== false
  return item.default_enabled !== false
}

function enabledItemCount(policy) {
  const flags = policy.items_json || {}
  if (!catalog.value.length) return Object.values(flags).filter(Boolean).length
  return catalog.value.filter((item) => itemIsEnabled(flags, item)).length
}

async function fetchAll(fetcher) {
  const first = await fetcher({ page: 1, page_size: 100 })
  const items = [...first.items]
  for (let page = 2; (page - 1) * 100 < first.total; page += 1) {
    const result = await fetcher({ page, page_size: 100 })
    items.push(...result.items)
  }
  return items
}

async function loadScopes() {
  if (scopesLoaded.value || scopeLoading.value) return
  scopeLoading.value = true
  try {
    const [clusterItems, nodeItems] = await Promise.all([
      fetchAll(listClusters),
      fetchAll(listNodes),
    ])
    clusters.value = clusterItems
    nodes.value = nodeItems
    scopesLoaded.value = true
  } catch (reason) {
    formError.value = errorText(reason)
  } finally {
    scopeLoading.value = false
  }
}

async function loadData() {
  loading.value = true
  error.value = ''
  catalogError.value = ''
  try {
    const [catalogResult, policyResult, schedulerResult] = await Promise.allSettled([
      getCollectCatalog(true),
      listCollectPolicies(),
      getCollectScheduler(),
    ])
    scheduler.value = schedulerResult.status === 'fulfilled' ? schedulerResult.value : null
    if (catalogResult.status === 'fulfilled') {
      const rows = Array.isArray(catalogResult.value)
        ? catalogResult.value
        : (Array.isArray(catalogResult.value?.items) ? catalogResult.value.items : [])
      catalog.value = rows.filter((item) => !item.hidden)
      hiddenCatalog.value = rows.filter((item) => item.hidden)
    } else {
      catalogError.value = errorText(catalogResult.reason)
    }
    if (policyResult.status === 'fulfilled') {
      policies.value = Array.isArray(policyResult.value) ? policyResult.value : []
    } else {
      error.value = errorText(policyResult.reason)
      return
    }
    if (
      !policies.value.length &&
      catalog.value.length &&
      store.canOperate &&
      !autoInitTried.value
    ) {
      autoInitTried.value = true
      try {
        await ensureDefaultCollectPolicy()
        const refreshed = await listCollectPolicies()
        policies.value = Array.isArray(refreshed) ? refreshed : []
      } catch (reason) {
        error.value = errorText(reason)
      }
    }
  } finally {
    loading.value = false
  }
}

async function createDefault() {
  if (!store.canOperate || saving.value) return
  saving.value = true
  try {
    await ensureDefaultCollectPolicy()
    ElMessage.success('默认采集模板已创建，可继续编辑')
    await loadData()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    saving.value = false
  }
}

function resetItems() {
  for (const key of Object.keys(itemEnabled)) delete itemEnabled[key]
  for (const item of catalog.value) {
    itemEnabled[item.key] = item.default_enabled !== false
  }
}

function openCreate() {
  editing.value = null
  formError.value = ''
  Object.assign(form, {
    name: '',
    scope_type: 'global',
    scope_id: null,
    scope_region: '',
    interval_sec: 300,
    raid_interval_sec: 900,
    kernel_interval_sec: 600,
    ipmi_retention_value: 1,
    ipmi_retention_unit: 'day',
    kernel_retention_value: 7,
    kernel_retention_unit: 'day',
    timeout_sec: 20,
    retry_times: 1,
    enabled: true,
    alert_rules: [],
  })
  for (const key of Object.keys(commandOverrides)) delete commandOverrides[key]
  for (const key of Object.keys(overrideOpen)) delete overrideOpen[key]
  resetItems()
  dialogVisible.value = true
}

function openEdit(policy) {
  editing.value = policy
  formError.value = ''
  Object.assign(form, {
    name: policy.name,
    scope_type: policy.scope_type,
    scope_id: policy.scope_id ?? null,
    scope_region: policy.scope_region || '',
    interval_sec: policy.interval_sec,
    raid_interval_sec: policy.raid_interval_sec,
    kernel_interval_sec: policy.kernel_interval_sec,
    ipmi_retention_value: policy.ipmi_retention_value ?? 1,
    ipmi_retention_unit: policy.ipmi_retention_unit || 'day',
    kernel_retention_value: policy.kernel_retention_value ?? 7,
    kernel_retention_unit: policy.kernel_retention_unit || 'day',
    timeout_sec: policy.timeout_sec,
    retry_times: policy.retry_times,
    enabled: Boolean(policy.enabled),
    alert_rules: (policy.alert_rules || []).map((rule) => ({
      id: rule.id || '',
      name: rule.name,
      item_key: rule.item_key,
      min_severity: rule.min_severity || 'P1',
      keywords: rule.keywords || '',
      only_new: rule.only_new !== false,
      enabled: rule.enabled !== false,
    })),
  })
  for (const key of Object.keys(commandOverrides)) delete commandOverrides[key]
  for (const key of Object.keys(overrideOpen)) delete overrideOpen[key]
  Object.assign(commandOverrides, policy.command_overrides || {})
  const flags = policy.items_json || {}
  for (const key of Object.keys(itemEnabled)) delete itemEnabled[key]
  for (const item of catalog.value) {
    itemEnabled[item.key] = itemIsEnabled(flags, item)
  }
  if (form.scope_type !== 'global') {
    void loadScopes()
  }
  dialogVisible.value = true
}

function handleScopeTypeChange() {
  form.scope_id = null
  form.scope_region = ''
  if (form.scope_type !== 'global') void loadScopes()
}

function closeDialog(done) {
  if (saving.value) return
  if (typeof done === 'function') done()
}

function buildPayload() {
  if (!form.name.trim()) throw new Error('请填写模板名称')
  if (form.scope_type === 'region' && !String(form.scope_region || '').trim()) {
    throw new Error('请选择模板生效的区域')
  }
  if (form.scope_type !== 'global' && form.scope_type !== 'region' && !form.scope_id) {
    throw new Error('请选择模板生效的集群或节点')
  }
  const items = {}
  for (const item of catalog.value) {
    items[item.key] = itemEnabled[item.key] !== false
  }
  const overrides = {}
  for (const [key, value] of Object.entries(commandOverrides)) {
    if (typeof value === 'string' && value.trim()) overrides[key] = value.trim()
  }
  for (const rule of form.alert_rules) {
    if (!rule.name?.trim()) throw new Error('请填写事件告警规则名称')
    if (!rule.item_key) throw new Error('请选择告警规则绑定的事件采集项')
  }
  return {
    name: form.name.trim(),
    scope_type: form.scope_type,
    scope_id: form.scope_type === 'global' || form.scope_type === 'region' ? null : form.scope_id,
    scope_region: form.scope_type === 'region' ? String(form.scope_region).trim() : null,
    interval_sec: Number(form.interval_sec),
    raid_interval_sec: Number(form.raid_interval_sec),
    kernel_interval_sec: Number(form.kernel_interval_sec),
    ipmi_retention_value: Number(form.ipmi_retention_value),
    ipmi_retention_unit: form.ipmi_retention_unit,
    kernel_retention_value: Number(form.kernel_retention_value),
    kernel_retention_unit: form.kernel_retention_unit,
    timeout_sec: Number(form.timeout_sec),
    retry_times: Number(form.retry_times),
    items_json: items,
    command_overrides: overrides,
    alert_rules: form.alert_rules.map((rule) => ({
      id: rule.id || '',
      name: rule.name.trim(),
      item_key: rule.item_key,
      min_severity: rule.min_severity,
      keywords: (rule.keywords || '').trim(),
      only_new: Boolean(rule.only_new),
      enabled: Boolean(rule.enabled),
    })),
    enabled: Boolean(form.enabled),
  }
}

function toggleOverride(item) {
  overrideOpen[item.key] = !overrideOpen[item.key]
  if (overrideOpen[item.key] && commandOverrides[item.key] === undefined) {
    commandOverrides[item.key] = ''
  }
}

function clearOverride(key) {
  delete commandOverrides[key]
  overrideOpen[key] = false
}

function splitKeywords(text) {
  const result = []
  String(text || '').split(/[,，\n\r]/).forEach((raw) => {
    const item = raw.trim()
    if (item && !result.some((existing) => existing.toLowerCase() === item.toLowerCase())) {
      result.push(item)
    }
  })
  return result
}

function applyDfFilterPreset() {
  const current = splitKeywords(customForm.exclude_keywords_text)
  const merged = [...current]
  ;['overlay', 'docker'].forEach((keyword) => {
    if (!merged.some((item) => item.toLowerCase() === keyword)) merged.push(keyword)
  })
  customForm.exclude_keywords_text = merged.join(',')
}

function openCustomDialog(item) {
  catalogEditing.value = null
  customEditing.value = item || null
  customFormError.value = ''
  Object.assign(customForm, {
    name: item?.label || '',
    category: item?.category || 'hardware',
    description: item?.description || '',
    command_text: item?.command_text || '',
    exclude_keywords_text: (item?.exclude_keywords || []).join(','),
    parser_key: item?.parser || 'raw',
    default_enabled: Boolean(item?.default_enabled),
  })
  customDialogVisible.value = true
}

function openCatalogDialog(item) {
  if (item?.source !== 'builtin') {
    openCustomDialog(item)
    return
  }
  customEditing.value = null
  catalogEditing.value = item
  customFormError.value = ''
  Object.assign(customForm, {
    name: item.label || '',
    category: item.category || 'other',
    description: item.description || '',
    command_text: item.command_text || '',
    exclude_keywords_text: (item.exclude_keywords || []).join(','),
    parser_key: item.parser || 'raw',
    default_enabled: Boolean(item.default_enabled),
  })
  customDialogVisible.value = true
}

async function saveCustomItem() {
  if (!store.canOperate || saving.value) return
  customFormError.value = ''
  saving.value = true
  try {
    if (!customForm.name.trim()) throw new Error('请填写采集项名称')
    if (!customForm.command_text.trim()) throw new Error('请填写采集命令')
    const basePayload = {
      name: customForm.name.trim(),
      category: customForm.category,
      description: customForm.description.trim(),
      command_text: customForm.command_text.trim(),
      exclude_keywords: splitKeywords(customForm.exclude_keywords_text),
      default_enabled: Boolean(customForm.default_enabled),
    }
    if (editingBuiltin.value && catalogEditing.value?.key) {
      await updateBuiltinCollectItem(catalogEditing.value.key, basePayload)
      ElMessage.success('内置采集项已更新，对使用该采集项的模板生效')
    } else if (customEditing.value?.custom_id) {
      await updateCustomCollectItem(customEditing.value.custom_id, {
        ...basePayload,
        parser_key: customForm.parser_key,
      })
      ElMessage.success('自定义采集项已更新')
    } else {
      await createCustomCollectItem({
        ...basePayload,
        parser_key: customForm.parser_key,
      })
      ElMessage.success('自定义采集项已创建，可在模板编辑中勾选启用')
    }
    customDialogVisible.value = false
    await loadData()
  } catch (reason) {
    customFormError.value = errorText(reason)
  } finally {
    saving.value = false
  }
}

function onCatalogSelectionChange(rows) {
  catalogSelection.value = rows || []
}

async function updateCatalogEnabled(item, enabled) {
  const payload = {
    name: item.label,
    category: item.category,
    description: item.description || '',
    command_text: item.command_text,
    exclude_keywords: item.exclude_keywords || [],
    default_enabled: Boolean(enabled),
  }
  if (item.source === 'builtin') {
    await updateBuiltinCollectItem(item.key, payload)
  } else {
    await updateCustomCollectItem(item.custom_id, { ...payload, parser_key: item.parser || 'raw' })
  }
}

async function toggleCatalogItem(item) {
  if (!store.canOperate || saving.value || !item) return
  const next = !item.default_enabled
  try {
    await ElMessageBox.confirm(
      `确定将采集项“${item.label}”设为“${next ? '启用' : '停用'}”吗？该操作会同步更新所有采集模板中该采集项的启用状态。`,
      next ? '启用确认' : '停用确认',
      { type: 'warning', confirmButtonText: next ? '确认启用' : '确认停用', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  saving.value = true
  try {
    await updateCatalogEnabled(item, next)
    ElMessage.success(`已${next ? '启用' : '停用'}采集项“${item.label}”，并同步到所有采集模板`)
    await loadData()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    saving.value = false
  }
}

async function batchToggleCatalog(enabled) {
  if (!store.canOperate || saving.value || !catalogSelection.value.length) return
  const targets = [...catalogSelection.value]
  try {
    await ElMessageBox.confirm(
      `确定将选中的 ${targets.length} 个采集项设为“${enabled ? '启用' : '停用'}”吗？该操作会同步更新所有采集模板中这些采集项的启用状态。`,
      enabled ? '批量启用确认' : '批量停用确认',
      { type: 'warning', confirmButtonText: enabled ? '确认启用' : '确认停用', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  saving.value = true
  try {
    const results = await Promise.allSettled(targets.map((item) => updateCatalogEnabled(item, enabled)))
    const failed = results.filter((item) => item.status === 'rejected').length
    if (failed) ElMessage.warning(`已处理 ${targets.length - failed} 项，${failed} 项失败`)
    else ElMessage.success(`已批量${enabled ? '启用' : '停用'} ${targets.length} 个采集项`)
    catalogTable.value?.clearSelection?.()
    catalogSelection.value = []
    await loadData()
  } finally {
    saving.value = false
  }
}

async function resetBuiltinItem(item) {
  if (!store.canOperate || saving.value || !item?.key) return
  try {
    await ElMessageBox.confirm(
      `将把内置采集项“${item.label}”恢复为系统默认命令、说明与全局启用状态，并同步更新所有采集模板，确定继续吗？`,
      '恢复内置默认',
      { type: 'warning', confirmButtonText: '确认恢复', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  saving.value = true
  try {
    await resetBuiltinCollectItem(item.key)
    ElMessage.success('已恢复内置默认')
    await loadData()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    saving.value = false
  }
}

async function removePolicy(policy) {
  if (!store.canOperate || saving.value || !policy?.id) return
  try {
    await ElMessageBox.confirm(
      `删除采集模板“${policy.name}”后无法恢复，历史采集结果仍保留；若模板仍被节点显式绑定，需先调整节点采集设置。确定删除吗？`,
      '删除采集模板',
      { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  saving.value = true
  try {
    await deleteCollectPolicy(policy.id)
    ElMessage.success('采集模板已删除')
    await loadData()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    saving.value = false
  }
}

async function removeCatalogItem(item) {
  if (!store.canOperate || saving.value || !item) return
  if (item.source === 'custom') {
    await removeCustomItem(item)
    return
  }
  try {
    await ElMessageBox.confirm(
      `从采集项目录移除内置采集项“${item.label}”后，会同时从所有采集模板中移除；可在“恢复已移除内置项”中恢复。确定移除吗？`,
      '移除内置采集项',
      { type: 'warning', confirmButtonText: '确认移除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  saving.value = true
  try {
    await removeBuiltinCollectItem(item.key)
    ElMessage.success('内置采集项已移除')
    await loadData()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    saving.value = false
  }
}

async function restoreBuiltinItem(item) {
  if (!store.canOperate || saving.value || !item?.key) return
  saving.value = true
  try {
    await restoreBuiltinCollectItem(item.key)
    ElMessage.success('内置采集项已恢复')
    await loadData()
    if (!hiddenCatalog.value.length) hiddenDialogVisible.value = false
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    saving.value = false
  }
}

async function removeCustomItem(item) {
  if (!store.canOperate || saving.value || !item.custom_id) return
  try {
    await ElMessageBox.confirm(
      `删除自定义采集项“${item.label}”后，会同时从所有模板采集项与告警规则中移除，确定删除吗？`,
      '删除自定义采集项',
      { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  saving.value = true
  try {
    await deleteCustomCollectItem(item.custom_id)
    ElMessage.success('自定义采集项已删除')
    await loadData()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    saving.value = false
  }
}

async function savePolicy() {
  if (!store.canOperate || saving.value) return
  formError.value = ''
  let payload
  try {
    payload = buildPayload()
  } catch (reason) {
    formError.value = errorText(reason)
    return
  }
  const actionText = editing.value ? '保存修改' : '创建模板'
  const disableWarning = editing.value?.enabled && !payload.enabled
    ? '该模板将被停用，使用它的节点会立即停止定时采集且无法手动采集，'
    : ''
  try {
    await ElMessageBox.confirm(
      `${disableWarning}${actionText}后模板版本将递增并影响生效范围内的节点，确定继续吗？`,
      editing.value ? '确认保存采集模板' : '确认创建采集模板',
      { type: 'warning', confirmButtonText: '确认保存', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  saving.value = true
  try {
    if (editing.value) {
      await updateCollectPolicy(editing.value.id, payload)
      ElMessage.success('采集模板已更新')
    } else {
      await createCollectPolicy(payload)
      ElMessage.success('采集模板已创建')
    }
    dialogVisible.value = false
    await loadData()
  } catch (reason) {
    formError.value = errorText(reason)
  } finally {
    saving.value = false
  }
}

function policyWritePayload(policy, overrides = {}) {
  return {
    name: policy.name,
    scope_type: policy.scope_type,
    scope_id: policy.scope_type === 'global' || policy.scope_type === 'region' ? null : policy.scope_id,
    scope_region: policy.scope_type === 'region' ? policy.scope_region : null,
    interval_sec: policy.interval_sec,
    raid_interval_sec: policy.raid_interval_sec,
    kernel_interval_sec: policy.kernel_interval_sec,
    ipmi_retention_value: policy.ipmi_retention_value ?? 1,
    ipmi_retention_unit: policy.ipmi_retention_unit || 'day',
    kernel_retention_value: policy.kernel_retention_value ?? 7,
    kernel_retention_unit: policy.kernel_retention_unit || 'day',
    timeout_sec: policy.timeout_sec,
    retry_times: policy.retry_times,
    items_json: { ...(policy.items_json || {}) },
    command_overrides: { ...(policy.command_overrides || {}) },
    alert_rules: (policy.alert_rules || []).map((rule) => ({ ...rule })),
    enabled: Boolean(policy.enabled),
    ...overrides,
  }
}

async function toggleEnabled(policy) {
  if (!store.canOperate || saving.value) return
  const nextEnabled = !policy.enabled
  try {
    await ElMessageBox.confirm(
      nextEnabled
        ? `启用模板“${policy.name}”后，匹配到该模板的节点会按下发周期开始定时采集，确定启用吗？`
        : `停用模板“${policy.name}”后，匹配到该模板的节点将停止定时采集且无法手动采集；已有结果保留，确定停用吗？`,
      nextEnabled ? '确认启用采集模板' : '确认停用采集模板',
      { type: 'warning', confirmButtonText: nextEnabled ? '确认启用' : '确认停用', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  saving.value = true
  try {
    await updateCollectPolicy(
      policy.id,
      policyWritePayload(policy, { enabled: nextEnabled }),
    )
    ElMessage.success(nextEnabled ? '采集模板已启用' : '采集模板已停用')
    await loadData()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    saving.value = false
  }
}

onMounted(loadData)
</script>

<style scoped>
.collect-policies-page {
  padding: 20px;
}

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 16px;
}

.page-header > div:last-child {
  display: flex;
  align-items: center;
  gap: 8px;
}

.page-title {
  margin: 0;
  color: #1d2129;
  font-size: 20px;
  font-weight: 600;
}

.page-subtitle {
  margin: 6px 0 0;
  color: #86909c;
  font-size: 13px;
}

.page-alert,
.dialog-alert {
  margin-bottom: 16px;
}

.table-card {
  margin-bottom: 16px;
}

.catalog-card :deep(.el-card__header) {
  padding: 14px 18px;
}

.card-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  color: #1d2129;
  font-size: 15px;
  font-weight: 600;
}

.card-caption {
  color: #86909c;
  font-size: 12px;
  font-weight: 400;
}

.status-tag {
  border: none;
  color: #fff;
}

.scheduler-state {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: #4e5969;
  font-size: 13px;
}

.card-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}

.selection-count {
  font-size: 12px;
  color: #4e5969;
}

.catalog-title-line {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.field-hint {
  margin-top: 4px;
  color: #86909c;
  font-size: 12px;
  line-height: 1.5;
}

.override-editor {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 4px;
}

.override-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 2px;
}

.custom-edit-hint {
  color: #86909c;
  font-size: 12px;
}

.rules-section {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid #e5e6eb;
}

.rules-section .items-header {
  align-items: center;
}

.rules-section .items-caption {
  flex: 1;
}

.rules-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: 260px;
  overflow-y: auto;
  padding-right: 4px;
}

.rule-row {
  padding: 10px 12px;
  border: 1px solid #e5e6eb;
  border-radius: 6px;
  background: #fafbfc;
}

.rule-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0 12px;
}

.rule-grid :deep(.el-form-item) {
  margin-bottom: 10px;
}

.rule-grid :deep(.el-select) {
  width: 100%;
}

.rule-note {
  margin-top: 8px;
  color: #86909c;
  font-size: 12px;
  line-height: 1.6;
}

.catalog-tags {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
}

.item-type-tag {
  margin-left: 6px;
  vertical-align: middle;
}

.catalog-label {
  color: #1d2129;
  font-weight: 500;
}

.catalog-key {
  margin-top: 2px;
  color: #86909c;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
}

.command-text {
  color: #4e5969;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
}

.filter-summary {
  margin-top: 4px;
  color: #2f6fde;
  font-size: 12px;
  line-height: 1.5;
  word-break: break-all;
}

.filter-hint {
  width: 100%;
  margin-top: 4px;
  color: #86909c;
  font-size: 12px;
  line-height: 1.55;
}

.filter-presets {
  width: 100%;
  margin-top: 2px;
}

.retention-cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
  color: #4e5969;
  font-size: 12px;
  line-height: 1.5;
}

.retention-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 16px;
}

.retention-row {
  display: flex;
  width: 100%;
  gap: 8px;
}

.retention-row :deep(.el-input-number) {
  flex: 1;
  min-width: 0;
}

.retention-row :deep(.el-select) {
  width: 110px;
  flex: none;
}

.form-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0 16px;
}

.form-grid :deep(.el-form-item) {
  margin-bottom: 14px;
}

.form-grid :deep(.el-select),
.form-grid :deep(.el-input-number) {
  width: 100%;
}

.items-section {
  margin-top: 4px;
  padding-top: 14px;
  border-top: 1px solid #e5e6eb;
}

.items-header {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px;
  margin-bottom: 10px;
}

.items-title {
  color: #1d2129;
  font-size: 14px;
  font-weight: 600;
}

.items-caption {
  color: #86909c;
  font-size: 12px;
}

.items-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 320px;
  overflow-y: auto;
  padding-right: 4px;
}

.item-row {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 10px 12px;
  border: 1px solid #e5e6eb;
  border-radius: 6px;
  background: #fafbfc;
}

.item-row :deep(.el-switch) {
  margin-top: 2px;
}

.item-main {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.item-title-line {
  display: flex;
  align-items: center;
  gap: 8px;
}

.item-label {
  color: #1d2129;
  font-size: 13px;
  font-weight: 500;
}

.item-desc {
  color: #4e5969;
  font-size: 12px;
}

.item-command {
  padding: 2px 6px;
  border-radius: 4px;
  background: #f2f3f5;
  color: #4e5969;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

@media (max-width: 900px) {
  .form-grid,
  .rule-grid {
    grid-template-columns: 1fr;
  }
}
</style>
