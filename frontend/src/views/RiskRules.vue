<template>
  <div class="risk-rules-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">风险规则</h2>
        <p class="page-subtitle">统一配置资源阈值规则与事件告警规则，不需要写任何命令，保存前自动校验</p>
      </div>
      <div>
        <el-button type="primary" :disabled="!store.canOperate || saving" @click="edit()">新增规则</el-button>
      </div>
    </div>

    <el-card shadow="never" class="filter-card">
      <el-form inline class="query-form" @submit.prevent="search">
        <el-form-item label="采集项/指标">
          <el-select v-model="filters.metric_code" clearable filterable placeholder="全部" class="metric-filter">
            <el-option v-for="item in metrics" :key="item.code" :label="`${item.item_label || '未关联'} · ${item.label || item.code}`" :value="item.code" />
          </el-select>
        </el-form-item>
        <el-form-item label="启用"><el-select v-model="filters.enabled" clearable placeholder="全部"><el-option label="启用" :value="true" /><el-option label="禁用" :value="false" /></el-select></el-form-item>
        <el-form-item label="作用域"><el-select v-model="filters.scope_type" clearable placeholder="全部作用域"><el-option v-for="option in SCOPE_OPTIONS" :key="option.value" :label="option.label" :value="option.value" /></el-select></el-form-item>
        <el-form-item label="等级"><el-select v-model="filters.severity" clearable placeholder="全部等级"><el-option v-for="value in severities" :key="value" :value="value" /></el-select></el-form-item>
        <el-form-item>
          <el-button type="primary" native-type="submit" :loading="loading">查询</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" class="page-alert" />

    <el-card shadow="never" class="table-card">
      <el-table v-loading="loading" :data="items" border stripe>
        <template #empty><el-empty description="暂无规则" /></template>
        <el-table-column label="规则" min-width="280">
          <template #default="{ row }">
            <div class="rule-name">{{ row.name }}</div>
            <div class="rule-code">版本 {{ row.version }} · {{ metricSource(row.metric_code) }}</div>
            <div class="metric-desc">来源采集项：{{ ruleSourceText(row) }}</div>
            <el-tag
              v-if="sourceStatusFor(row.metric_code, parseParameters(row).source_item_keys).statusText"
              :type="sourceStatusFor(row.metric_code, parseParameters(row).source_item_keys).missing ? 'danger' : (sourceStatusFor(row.metric_code, parseParameters(row).source_item_keys).anyEnabled ? 'success' : 'info')"
              effect="plain"
              size="small"
              class="source-status-tag"
            >{{ sourceStatusFor(row.metric_code, parseParameters(row).source_item_keys).statusText }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="判定条件" min-width="260">
          <template #default="{ row }">
            <div class="condition-text">{{ conditionText(row) }}</div>
            <div v-if="row.dimension_pattern" class="condition-sub">对象过滤：{{ row.dimension_pattern }}</div>
          </template>
        </el-table-column>
        <el-table-column label="命中等级" width="105" align="center">
          <template #default="{ row }">
            <el-tag :type="severityType(row.severity)" effect="light">{{ SEVERITY_TEXT[row.severity] || row.severity }}</el-tag>
            <div v-if="hasLevels(row)" class="condition-sub">按分级匹配</div>
          </template>
        </el-table-column>
        <el-table-column label="生效范围" min-width="160">
          <template #default="{ row }">{{ scopeText(row) }}</template>
        </el-table-column>
        <el-table-column label="启用" width="80" align="center">
          <template #default="{ row }">
            <el-tag :type="row.enabled ? 'success' : 'info'" effect="plain" size="small">{{ row.enabled ? '启用' : '停用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="210" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" :disabled="saving" @click="edit(row)">{{ store.canOperate ? '编辑' : '查看' }}</el-button>
            <el-button
              v-if="store.canOperate"
              link
              :type="row.enabled ? 'warning' : 'success'"
              :disabled="saving"
              @click="toggleRuleStatus(row)"
            >{{ row.enabled ? '停用' : '启用' }}</el-button>
            <el-button link type="danger" :disabled="saving || !store.canOperate" @click="confirmRemove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="pagination">
        <el-pagination v-model:current-page="page" v-model:page-size="pageSize" :page-sizes="[20, 50, 100]" :total="total" layout="total, sizes, prev, pager, next, jumper" @current-change="refresh" @size-change="search" />
      </div>
    </el-card>

    <el-dialog v-model="editorOpen" :title="selected ? '规则详情 / 编辑' : '新增规则'" width="min(920px, 96vw)" :before-close="closeEditor" :close-on-click-modal="!saving">
      <div class="rule-kind-grid">
        <div
          class="rule-kind-card"
          :class="{ active: ruleKind === 'resource' }"
          @click="!saving && store.canOperate && setRuleKind('resource')"
        >
          <div class="rule-kind-title">资源阈值规则</div>
          <div class="rule-kind-desc">适用于 CPU、内存、磁盘空间、磁盘读写、网卡流量等数值类资源；按阈值或分级阈值判断是否超限。</div>
        </div>
        <div
          class="rule-kind-card"
          :class="{ active: ruleKind === 'event' }"
          @click="!saving && store.canOperate && setRuleKind('event')"
        >
          <div class="rule-kind-title">事件告警规则</div>
          <div class="rule-kind-desc">适用于错误日志、硬件告警、磁盘健康、内存纠错等；按事件或健康状态判断，不按资源数值大小比较。</div>
        </div>
      </div>
      <el-alert v-if="!selected" type="info" show-icon :closable="false" class="dialog-alert" :title="ruleKind === 'resource' ? '当前为资源阈值规则：选择监控指标后设置判定方式、阈值或分级阈值。' : '当前为事件告警规则：选择来源采集项后设置日志或健康状态的判断条件。'" />
      <div v-if="!selected" class="template-bar">
        <span class="template-label">常用规则模板</span>
        <el-select v-model="templateKey" placeholder="选择后自动填入常用配置，可继续修改" clearable class="template-select" :disabled="saving || !store.canOperate">
          <el-option v-for="item in templatesForKind" :key="item.value" :label="item.label" :value="item.value" />
        </el-select>
      </div>
      <ContractFields v-model="form" :fields="ruleFields" :columns="2" :disabled="saving || !store.canOperate" />

      <div v-if="metricSourceInfo && !supportsSourceSelection" class="source-card">
        <div class="section-title">监控指标来源（来自平台采集项目录）</div>
        <div class="metric-source-meta">
          <span>监控指标：{{ metricSourceInfo.label }}<template v-if="metricSourceInfo.unit">（单位：{{ metricSourceInfo.unit }}）</template></span>
          <span v-if="metricSourceInfo.description">说明：{{ metricSourceInfo.description }}</span>
        </div>
        <div v-if="metricSourceInfo.rows.length" class="source-detail-list">
          <div v-for="row in metricSourceInfo.rows" :key="`metric-source-${row.key}`" class="source-detail-row">
            <span class="source-name">{{ row.label }}</span>
            <el-tag :type="row.missing ? 'danger' : (row.enabled ? 'success' : 'info')" effect="plain" size="small">{{ row.statusText }}</el-tag>
            <code class="source-command">{{ row.command || '采集项目录中不存在该采集项' }}</code>
          </div>
        </div>
        <el-alert v-else type="warning" show-icon :closable="false" class="source-alert" title="平台采集项目录中未找到该指标对应的来源采集项，规则保存后不会产生数据。" />
      </div>

      <div v-if="isLevelMetric && !isEventRule" class="rule-section">
        <div class="section-head">
          <div>
            <span class="section-title">分级阈值（可选，按命中最高等级告警）</span>
            <span class="section-sub">例如资源使用率 ≥50% 提示（P3）、≥60% 预警（P2）、≥90% 严重（P1），一条规则即可完成</span>
          </div>
          <el-switch v-model="ruleOptions.useLevels" :disabled="saving || !store.canOperate" />
        </div>
        <div v-if="ruleOptions.useLevels" class="levels-box">
          <div v-for="(level, index) in ruleOptions.levels" :key="index" class="level-row">
            <span class="level-index">第 {{ index + 1 }} 级</span>
            <el-select v-model="level.operator" :disabled="saving || !store.canOperate" class="level-operator">
              <el-option v-for="item in LEVEL_OPERATOR_OPTIONS" :key="item.value" :label="item.label" :value="item.value" />
            </el-select>
            <el-input v-model="level.threshold" placeholder="阈值，例如 50" :disabled="saving || !store.canOperate" class="level-threshold" />
            <span class="level-unit">{{ form.threshold_unit || '' }}</span>
            <el-select v-model="level.severity" :disabled="saving || !store.canOperate" class="level-severity">
              <el-option v-for="value in severities" :key="value" :label="value" :value="value" />
            </el-select>
            <el-button link type="danger" :disabled="saving || !store.canOperate" @click="removeLevel(index)">移除</el-button>
          </div>
          <el-button size="small" plain :disabled="saving || !store.canOperate" @click="addLevel">添加一级阈值</el-button>
        </div>
      </div>

      <div v-if="isEventRule" class="rule-section">
        <div class="section-head">
          <div>
            <span class="section-title">事件告警条件</span>
            <span class="section-sub">先设置触发方式与命中等级，再设置具体匹配条件</span>
          </div>
        </div>
        <div class="condition-group-title">触发方式与告警等级</div>
        <div class="event-grid">
          <div class="event-item">
            <span class="event-label">触发方式</span>
            <el-select v-model="ruleOptions.eventTriggerMode" :disabled="saving || !store.canOperate">
              <el-option label="发现任意异常即告警" value="any" />
              <el-option label="达到指定数量才告警" value="count" />
            </el-select>
            <div v-if="ruleOptions.eventTriggerMode === 'count'" class="event-count-line">
              <span>{{ isHealthMetric ? '异常数量达到' : '符合条件数量达到' }}</span>
              <el-input-number v-model="ruleOptions.eventCount" :min="1" :max="9999" :disabled="saving || !store.canOperate" />
              <span>{{ isHealthMetric ? '个及以上时告警' : '条及以上时告警' }}</span>
            </div>
          </div>
          <div class="event-item">
            <span class="event-label">命中后告警等级</span>
            <el-select v-model="form.severity" :disabled="saving || !store.canOperate">
              <el-option label="P0 灾难" value="P0" />
              <el-option label="P1 严重" value="P1" />
              <el-option label="P2 预警" value="P2" />
              <el-option label="P3 提示" value="P3" />
            </el-select>
          </div>
        </div>

        <div class="condition-group-title">匹配条件</div>
        <div class="event-grid">
          <template v-if="isHealthMetric">
            <div class="event-item">
              <span class="event-label">只看哪个设备（可空）</span>
              <el-input v-model="form.dimension_pattern" placeholder="例如 /dev/sda、mc0" :disabled="saving || !store.canOperate" />
            </div>
            <template v-if="isSmartHealth">
              <div class="event-item">
                <span class="event-label">匹配关键字（逗号分隔，可空）</span>
                <el-input v-model="ruleOptions.keywords" placeholder="例如：failed,unhealthy" :disabled="saving || !store.canOperate" />
              </div>
              <div class="event-item">
                <span class="event-label">排除关键字（逗号分隔，可空）</span>
                <el-input v-model="ruleOptions.excludeKeywords" placeholder="例如：passed" :disabled="saving || !store.canOperate" />
              </div>
            </template>
          </template>
          <template v-else>
            <div class="event-item">
              <span class="event-label">只看最近多久的日志/事件</span>
              <el-select v-model.number="form.compare_window_sec" :disabled="saving || !store.canOperate">
                <el-option v-for="option in windowOptions" :key="option.value" :label="option.label" :value="option.value" />
              </el-select>
            </div>
            <div class="event-item">
              <span class="event-label">仅匹配新增事件</span>
              <el-switch v-model="ruleOptions.onlyNew" :disabled="saving || !store.canOperate" />
            </div>
            <div class="event-item">
              <span class="event-label">只匹配不低于哪个事件等级</span>
              <el-select v-model="ruleOptions.minSeverity" :disabled="saving || !store.canOperate">
                <el-option label="P0 最严重，仅匹配 P0" value="P0" />
                <el-option label="P1 严重及以上（P0/P1）" value="P1" />
                <el-option label="P2 预警及以上（P0/P1/P2）" value="P2" />
                <el-option label="P3 全部级别（不限制）" value="P3" />
              </el-select>
            </div>
            <div class="event-item">
              <span class="event-label">包含关键字（逗号分隔，可空）</span>
              <el-input v-model="ruleOptions.keywords" placeholder="例如：REQUEST END ERROR,mxfs,ECC" :disabled="saving || !store.canOperate" />
            </div>
            <div class="event-item">
              <span class="event-label">排除关键字（逗号分隔，可空）</span>
              <el-input v-model="ruleOptions.excludeKeywords" placeholder="例如：drop_caches,purgePageCache" :disabled="saving || !store.canOperate" />
            </div>
            <div class="event-item">
              <span class="event-label">故障分类（可多选，可空）</span>
              <el-select v-model="ruleOptions.categories" multiple filterable collapse-tags collapse-tags-tooltip placeholder="不限制分类" :disabled="saving || !store.canOperate">
                <el-option v-for="item in CATEGORY_OPTIONS" :key="item.value" :label="item.label" :value="item.value" />
              </el-select>
            </div>
          </template>
        </div>
        <div class="event-window-note">{{ isHealthMetric ? healthRuleHint : eventRuleHint }}</div>
      </div>

      <div v-if="supportsSourceSelection" class="source-card">
        <div class="section-title">来源采集项</div>
        <div class="source-chip-row">
          <el-tag
            v-for="row in metricSourceRows"
            :key="row.key"
            :type="row.missing ? 'danger' : (row.enabled ? 'success' : 'info')"
            effect="light"
            closable
            :disable-transitions="true"
            @close="removeSource(row.key)"
          >{{ row.label }}</el-tag>
          <el-select
            v-if="availableSourceOptions.length"
            v-model="sourceToAdd"
            size="small"
            class="source-add-select"
            placeholder="添加采集项"
            :disabled="saving || !store.canOperate"
            @change="addSource"
          >
            <el-option
              v-for="row in availableSourceOptions"
              :key="row.key"
              :label="row.label"
              :value="row.key"
            />
          </el-select>
        </div>
        <el-alert v-if="metricSourceWarning" :type="sourceAlertType" show-icon :closable="false" class="source-alert" :title="metricSourceWarning" />
      </div>

      <el-alert v-if="formError" :title="formError" type="error" show-icon :closable="false" class="dialog-alert" />
      <el-alert v-if="validation" :type="validation.valid ? 'success' : 'error'" :title="validation.valid ? '规则校验通过' : '规则校验未通过'" :closable="false" class="dialog-alert">
        <p v-for="message in [...validation.errors, ...validation.warnings]" :key="message">{{ message }}</p>
      </el-alert>
      <template #footer>
        <el-button :disabled="saving" @click="editorOpen = false">关闭</el-button>
        <el-button :loading="validating" :disabled="saving || validating" @click="validate">校验规则</el-button>
        <el-button type="primary" :loading="saving" :disabled="!store.canOperate || validating" @click="save">保存规则</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import ContractFields from '../components/ContractFields.vue'
import { useRiskRules } from '../composables/useRiskRules.js'
import { severities, SCOPE_OPTIONS, OPERATOR_LABELS, labelOf } from '../utils/contracts.js'

const {
  items,
  total,
  page,
  pageSize,
  loading,
  error,
  store,
  filters,
  editorOpen,
  selected,
  form,
  formError,
  validation,
  saving,
  validating,
  ruleFields,
  ruleOptions,
  ruleKind,
  isHealthMetric,
  isSmartHealth,
  isEventRule,
  templatesForKind,
  setRuleKind,
  isLevelMetric,
  metrics,
  metricMap,
  metricSourceInfo,
  metricSourceRows,
  metricSourceWarning,
  supportsSourceSelection,
  sourceStatusFor,
  ruleSourceText,
  availableSourceOptions,
  sourceToAdd,
  addSource,
  removeSource,
  scopeClusters,
  scopeNodes,
  templateKey,
  addLevel,
  removeLevel,
  refresh,
  search,
  edit,
  removeRule,
  toggleRule,
  closeEditor,
  validate,
  save,
} = useRiskRules()
async function toggleRuleStatus(row) {
  if (!store.canOperate || saving.value) return
  try {
    await toggleRule(row)
    ElMessage.success(`规则已${row.enabled ? '停用' : '启用'}`)
  } catch (reason) {
    ElMessage.error(reason?.response?.data?.detail || reason?.message || '操作失败')
  }
}
async function confirmRemove(row) {
  try {
    await ElMessageBox.confirm(
      `确认删除规则“${row.name}”？删除后该规则不再参与评估，历史风险事件会保留用于追溯。`,
      '删除确认',
      { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    await removeRule(row)
    ElMessage.success('规则已删除')
  } catch (reason) {
    ElMessage.error(reason?.response?.data?.detail || reason?.message || '删除失败')
  }
}

const sourceAlertType = computed(() => {
  const rows = metricSourceRows.value
  if (rows.some((item) => item.missing)) return 'error'
  if (rows.some((item) => item.enabled)) return 'warning'
  return 'error'
})
const LEVEL_OPERATOR_OPTIONS = [
  { value: 'gte', label: '达到或超过（≥）' },
  { value: 'gt', label: '超过（>）' },
  { value: 'lte', label: '低于或等于（≤）' },
  { value: 'lt', label: '低于（<）' },
  { value: 'eq', label: '等于（=）' },
]
const LEVEL_SYMBOLS = { gte: '≥', gt: '>', lte: '≤', lt: '<', eq: '=' }
const SEVERITY_TEXT = { P0: 'P0 灾难', P1: 'P1 严重', P2: 'P2 预警', P3: 'P3 提示' }
const EVENT_METRIC_CODES = new Set(['kernel_event_count', 'new_error_event_count', 'ipmi_event_count'])
const SNAPSHOT_HEALTH_CODES = new Set(['smart_health_issue_count', 'memory_edac_ce_count', 'memory_edac_ue_count'])
const healthRuleHint = computed(() => {
  const code = form.value.metric_code
  if (code === 'smart_health_issue_count') {
    const keywords = String(ruleOptions.keywords || '').trim() || 'failed'
    const excludes = String(ruleOptions.excludeKeywords || '').trim() || 'passed'
    return `当前判定逻辑：解析采集项“磁盘健康检查”的输出，逐块磁盘检查输出行；包含关键字“${keywords}”且不包含排除关键字“${excludes}”时判定为异常，命中任意一块或达到设定数量即告警。`
  }
  if (code === 'memory_edac_ce_count') {
    return '判定依据：解析采集项“内存健康检查”的 EDAC 输出，逐内存控制器统计可纠正错误（ce_count）；命中任意一个控制器或达到设定数量即告警。'
  }
  if (code === 'memory_edac_ue_count') {
    return '判定依据：解析采集项“内存健康检查”的 EDAC 输出，逐内存控制器统计不可纠正错误（ue_count）；命中任意一个控制器或达到设定数量即告警。'
  }
  return ''
})
const eventRuleHint = '系统先按最近时间范围与来源采集项筛选日志/事件，再按仅新增、事件等级、关键字、排除关键字和故障分类判断是否命中。'
const CATEGORY_OPTIONS = [
  { value: 'memory', label: '内存（带外告警）' },
  { value: 'power', label: '电源' },
  { value: 'thermal', label: '温度/风扇' },
  { value: 'cpu', label: '处理器（带外告警）' },
  { value: 'storage', label: '存储' },
  { value: 'network', label: '网络' },
  { value: 'other', label: '其他（带外告警）' },
  { value: 'MCE', label: '机器检查异常' },
  { value: 'EDAC', label: '内存纠错' },
  { value: 'OOM', label: '内存耗尽' },
  { value: 'EXT4', label: '文件系统错误' },
  { value: 'IO_ERROR', label: '磁盘读写错误' },
  { value: 'RAID', label: '阵列错误' },
  { value: 'NIC', label: '网卡错误' },
  { value: 'PCI', label: '总线/PCI 错误' },
  { value: 'USB', label: 'USB 接口错误' },
  { value: 'THERMAL', label: '温度异常' },
  { value: 'MEMORY', label: '内存错误' },
  { value: 'CPU', label: '处理器错误' },
  { value: 'OTHER', label: '其他日志错误' },
]
const CATEGORY_LABELS = Object.fromEntries(CATEGORY_OPTIONS.map((item) => [item.value, item.label]))
function categoryLabelText(value) {
  return String(value || '')
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)
    .map((item) => CATEGORY_LABELS[item] || item)
    .join('、')
}
const windowOptions = computed(() => {
  const options = [
    { value: 60, label: '近 1 分钟' },
    { value: 300, label: '近 5 分钟' },
    { value: 900, label: '近 15 分钟' },
    { value: 3600, label: '近 1 小时' },
    { value: 21600, label: '近 6 小时' },
    { value: 86400, label: '近 1 天' },
    { value: 604800, label: '近 1 周' },
  ]
  const current = Number(form.compare_window_sec)
  if (Number.isFinite(current) && current > 0 && !options.some((item) => item.value === current)) {
    options.push({ value: current, label: `${windowText(current)}（自定义）` })
  }
  return options
})

function parseParameters(row) {
  const raw = row?.parameters_json
  if (!raw) return {}
  if (typeof raw === 'string') {
    try {
      return JSON.parse(raw) || {}
    } catch {
      return {}
    }
  }
  return typeof raw === 'object' ? raw : {}
}

function hasLevels(row) {
  const params = parseParameters(row)
  return Array.isArray(params.levels) && params.levels.length > 0
}

function metricInfoOf(code) {
  return metricMap.value[code]
}

function metricSource(code) {
  const info = metricInfoOf(code)
  if (!info) return code || '未知指标'
  return info.label || '未知指标'
}

function conditionText(row) {
  const params = parseParameters(row)
  const unit = row.threshold_unit || metricInfoOf(row.metric_code)?.unit || ''
  if (EVENT_METRIC_CODES.has(row.metric_code)) {
    const threshold = Number(row.threshold_value)
    const isAny = row.operator === 'gt' && threshold === 0
    const parts = [
      isAny ? '出现任意一条符合条件即告警' : `符合条件达到 ${row.operator === 'gt' ? threshold + 1 : threshold} 条及以上告警`,
      params.only_new === false ? '匹配当前全部历史事件' : '仅匹配新增事件（首次只建基线）',
      `只看${windowText(row.compare_window_sec)}`,
    ]
    if (params.min_severity) parts.push(`事件等级不低于 ${params.min_severity}`)
    if (params.keywords) parts.push(`包含关键字：${params.keywords}`)
    if (params.exclude_keywords) parts.push(`排除关键字：${params.exclude_keywords}`)
    if (params.categories) parts.push(`故障分类：${categoryLabelText(params.categories)}`)
    return parts.join('；')
  }
  if (SNAPSHOT_HEALTH_CODES.has(row.metric_code)) {
    const threshold = Number(row.threshold_value)
    const parts = [
      row.operator === 'gt' && threshold === 0
        ? '发现任意异常即告警（按采集状态判定）'
        : `异常数量达到 ${row.operator === 'gt' ? threshold + 1 : threshold} 个及以上告警（按采集状态判定）`,
    ]
    if (row.metric_code === 'smart_health_issue_count') {
      if (params.keywords) parts.push(`匹配关键字：${Array.isArray(params.keywords) ? params.keywords.join(',') : params.keywords}`)
      if (params.exclude_keywords) parts.push(`排除关键字：${Array.isArray(params.exclude_keywords) ? params.exclude_keywords.join(',') : params.exclude_keywords}`)
    }
    return parts.join('；')
  }
  const parts = []
  if (Array.isArray(params.levels) && params.levels.length) {
    for (const level of [...params.levels].sort((a, b) => Number(b.threshold) - Number(a.threshold))) {
      const symbol = LEVEL_SYMBOLS[level.operator || row.operator] || level.operator || ''
      parts.push(`${symbol}${level.threshold}${unit} → ${SEVERITY_TEXT[level.severity] || level.severity}`)
    }
  } else {
    const symbol = OPERATOR_LABELS[row.operator] || row.operator
    parts.push(`${symbol} ${row.threshold_value ?? '—'} ${unit}`)
  }
  return parts.join(' / ')
}

function windowText(seconds) {
  const value = Number(seconds)
  if (value === 60) return '近1分钟'
  if (value === 300) return '近5分钟'
  if (value === 3600) return '近1小时'
  if (value === 86400) return '近1天'
  if (value === 604800) return '近1周'
  return `${value}秒`
}

function scopeText(row) {
  if (row.scope_type === 'global') return '全部节点（批量生效）'
  if (row.scope_type === 'cluster') {
    const cluster = scopeClusters.value.find((item) => item.id === row.scope_id)
    return cluster ? `集群：${cluster.name}` : `集群 #${row.scope_id}`
  }
  if (row.scope_type === 'node') {
    const node = scopeNodes.value.find((item) => item.id === row.scope_id)
    return node ? `节点：${node.hostname}（${node.ip}）` : `节点 #${row.scope_id}`
  }
  return labelOf({ global: '全部节点', cluster: '集群', node: '节点' }, row.scope_type)
}

function severityType(severity) {
  if (severity === 'P0') return 'danger'
  if (severity === 'P1') return 'warning'
  if (severity === 'P2') return 'primary'
  return 'info'
}
</script>

<style scoped>
.risk-rules-page {
  padding: 20px;
  --el-color-success: #00b42a;
  --el-color-warning: #ff7d00;
  --el-color-danger: #f53f3f;
}

.page-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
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

.pagination {
  display: flex;
  justify-content: flex-end;
  margin-top: 16px;
}

.dialog-alert {
  margin-bottom: 12px;
}

.template-bar {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 12px 0;
}

.template-label {
  color: #4e5969;
  font-size: 13px;
  white-space: nowrap;
}

.template-select {
  width: 280px;
}

.metric-filter {
  width: 260px !important;
}

.rule-name {
  font-weight: 600;
  color: #1d2129;
}

.rule-code,
.metric-desc,
.condition-sub {
  margin-top: 3px;
  color: #86909c;
  font-size: 12px;
  line-height: 1.45;
}

.metric-source {
  color: #1d2129;
  font-weight: 500;
}

.source-status-tag {
  margin-top: 4px;
}

.condition-text {
  color: #1d2129;
  line-height: 1.55;
  word-break: break-word;
}

.rule-section {
  margin-top: 4px;
  padding: 12px 14px;
  margin-bottom: 12px;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  background: #fafbfc;
}

.section-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
}

.section-title {
  display: block;
  font-size: 14px;
  font-weight: 600;
  color: #1d2129;
}

.section-sub {
  display: block;
  margin-top: 4px;
  color: #86909c;
  font-size: 12px;
  line-height: 1.5;
}

.levels-box {
  margin-top: 10px;
}

.level-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}

.level-index {
  width: 58px;
  color: #4e5969;
  font-size: 13px;
}

.level-operator {
  width: 170px;
}

.level-threshold {
  width: 160px;
}

.level-unit {
  width: 34px;
  color: #86909c;
  font-size: 12px;
}

.level-severity {
  width: 120px;
}

.event-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 16px;
  margin-top: 10px;
}

.condition-group-title {
  margin-top: 14px;
  color: #1d2129;
  font-size: 13px;
  font-weight: 600;
}

.event-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.event-label {
  color: #4e5969;
  font-size: 13px;
}

.event-hint {
  color: #86909c;
  font-size: 12px;
  line-height: 1.5;
}

.rule-kind-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 12px;
}

.rule-kind-card {
  padding: 12px 14px;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  background: #ffffff;
  cursor: pointer;
  transition: border-color 0.2s, background 0.2s;
}

.rule-kind-card.active {
  border-color: #165dff;
  background: #f2f7ff;
}

.rule-kind-title {
  font-size: 14px;
  font-weight: 600;
  color: #1d2129;
}

.rule-kind-desc {
  margin-top: 4px;
  font-size: 12px;
  line-height: 1.5;
  color: #86909c;
}

.source-card {
  margin-bottom: 12px;
  padding: 12px 14px;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  background: #f7f8fa;
}

.source-chip-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
}

.source-add-select {
  width: 220px;
}

.source-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 8px;
}

.source-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.source-name {
  font-size: 13px;
  font-weight: 500;
  color: #1d2129;
}

.source-command {
  padding: 2px 6px;
  border-radius: 4px;
  background: #ffffff;
  border: 1px solid #e5e6eb;
  color: #4e5969;
  font-size: 12px;
  word-break: break-all;
}

.metric-source-meta {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 8px;
  color: #4e5969;
  font-size: 12px;
  line-height: 1.5;
}

.source-detail-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-top: 10px;
}

.source-detail-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.source-note {
  margin-top: 8px;
  color: #86909c;
  font-size: 12px;
  line-height: 1.5;
}

.source-alert {
  margin-top: 8px;
}

.event-count-line {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #4e5969;
  font-size: 13px;
}

.event-window-note {
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px dashed #e5e6eb;
  color: #86909c;
  font-size: 12px;
  line-height: 1.55;
}

@media (max-width: 760px) {
  .event-grid {
    grid-template-columns: 1fr;
  }
}
</style>
