import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useUserStore } from '../stores/user.js'
import request from '../utils/request.js'
import { getCollectCatalog, listCollectPolicies, listRiskMetrics } from '../api/ops.js'
import { errorText, formValues, payloadFor, ruleFields as baseRuleFields, validationKeys } from '../utils/contracts.js'
import { RULE_TEMPLATES } from '../utils/ruleTemplates.js'
import { usePagedResource } from './usePagedResource.js'
import { useScopeFields } from './useScopeFields.js'

const EVENT_METRICS = new Set(['kernel_event_count', 'new_error_event_count', 'ipmi_event_count'])
const HEALTH_METRICS = new Set(['smart_health_issue_count', 'memory_edac_ce_count', 'memory_edac_ue_count'])
const EVENT_RULE_METRICS = new Set([...EVENT_METRICS, ...HEALTH_METRICS])
const SOURCE_SELECTION_METRICS = new Set([
  'new_error_event_count', 'kernel_event_count', 'ipmi_event_count',
  'smart_health_issue_count', 'memory_edac_ce_count', 'memory_edac_ue_count',
])
const DEFAULT_SOURCE_KEYS = {
  new_error_event_count: ['dmesg', 'journal_err'],
  kernel_event_count: ['dmesg', 'journal_err'],
  ipmi_event_count: ['ipmi_sel'],
  smart_health_issue_count: ['smart_health'],
  memory_edac_ce_count: ['memory_edac'],
  memory_edac_ue_count: ['memory_edac'],
}
const LEVEL_METRICS = new Set([
  'cpu_user_pct', 'cpu_sys_pct', 'cpu_iowait_pct', 'cpu_steal_pct', 'cpu_idle_pct',
  'load1', 'load5', 'load15', 'mem_used_pct', 'mem_swap_used_pct', 'mem_oom_kill_count',
  'fs_used_pct', 'fs_inode_used_pct', 'disk_await_ms', 'disk_util_pct', 'raid_ctrl_temperature_c',
  'raid_pd_temperature_c', 'raid_pd_media_error_count', 'new_error_event_count',
  'ipmi_event_count', 'smart_health_issue_count', 'memory_edac_ce_count', 'memory_edac_ue_count',
])

function defaultRuleOptions() {
  return reactive({
    useLevels: false,
    levels: [],
    onlyNew: true,
    minSeverity: 'P2',
    keywords: '',
    excludeKeywords: '',
    categories: [],
    eventTriggerMode: 'any',
    eventCount: 1,
    sourceItemKeys: [],
  })
}

export function useRiskRules() {
  const store = useUserStore()
  const resource = usePagedResource('/risk/rules')
  const filters = reactive({ enabled: null, metric_code: '', scope_type: '', severity: '' })
  const editorOpen = ref(false)
  const selected = ref(null)
  const form = ref({})
  const formError = ref('')
  const validation = ref(null)
  const saving = ref(false)
  const validating = ref(false)
  const templateKey = ref('')
  const metrics = ref([])
  const collectPolicies = ref([])
  const collectCatalog = ref([])
  const ruleOptions = defaultRuleOptions()
  const ruleKind = ref('resource')
  const { scopeIdOptions, scopeIdHint, clusters: scopeClusters, nodes: scopeNodes } = useScopeFields(() => form.value.scope_type)
  const isEventMetric = computed(() => EVENT_METRICS.has(form.value.metric_code))
  const isHealthMetric = computed(() => HEALTH_METRICS.has(form.value.metric_code))
  const isSmartHealth = computed(() => form.value.metric_code === 'smart_health_issue_count')
  const isEventRule = computed(() => ruleKind.value === 'event')
  const isLevelMetric = computed(() => LEVEL_METRICS.has(form.value.metric_code))
  const templatesForKind = computed(() => RULE_TEMPLATES.filter((item) => (
    (ruleKind.value === 'event') === EVENT_RULE_METRICS.has(item.values.metric_code)
  )))
  const metricMap = computed(() => Object.fromEntries(metrics.value.map((item) => [item.code, item])))
  function parseRuleParameters(row) {
    const raw = row?.parameters_json
    if (raw && typeof raw === 'object' && !Array.isArray(raw)) return raw
    if (typeof raw === 'string' && raw.trim()) {
      try {
        const parsed = JSON.parse(raw)
        return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {}
      } catch {
        return {}
      }
    }
    return {}
  }
  function defaultSourceKeys(code) {
    const info = metricMap.value[code]
    if (info && Array.isArray(info.item_keys) && info.item_keys.length) return [...info.item_keys]
    return [...(DEFAULT_SOURCE_KEYS[code] || [])]
  }
  function sourceCandidatesFor(code) {
    const fallbackKeys = defaultSourceKeys(code)
    const catalogMap = Object.fromEntries(collectCatalog.value.map((item) => [item.key, item]))
    const enabledPolicies = collectPolicies.value.filter((policy) => policy.enabled)
    let items = collectCatalog.value.filter((item) => {
      if (code === 'new_error_event_count' || code === 'kernel_event_count') {
        return ['dmesg', 'journal_err'].includes(item.key) || ['dmesg', 'log_events'].includes(item.parser)
      }
      if (code === 'ipmi_event_count') {
        return item.key === 'ipmi_sel' || item.parser === 'ipmi_sel'
      }
      if (code === 'smart_health_issue_count') return item.key === 'smart_health'
      if (code === 'memory_edac_ce_count' || code === 'memory_edac_ue_count') return item.key === 'memory_edac'
      return fallbackKeys.includes(item.key)
    })
    const knownKeys = new Set(items.map((item) => item.key))
    for (const key of fallbackKeys) {
      if (!knownKeys.has(key)) items.push(catalogMap[key] || { key, label: key, command_text: '', missing: true })
    }
    return items.map((item) => {
      const missing = Boolean(item.missing) || !catalogMap[item.key]
      const enabled = !missing && enabledPolicies.some((policy) => policy.items_json && policy.items_json[item.key] === true)
      return {
        key: item.key,
        label: item.label || item.key,
        command: item.command_text || '',
        enabled,
        missing,
        statusText: missing ? '平台采集项目录中不存在' : (enabled ? '已启用采集' : '未在采集模板启用'),
      }
    })
  }
  const sourceCandidates = computed(() => sourceCandidatesFor(form.value.metric_code))
  const metricSourceRows = computed(() => {
    const selected = new Set(ruleOptions.sourceItemKeys)
    return sourceCandidates.value.filter((item) => selected.has(item.key))
  })
  const availableSourceOptions = computed(() => {
    const selected = new Set(ruleOptions.sourceItemKeys)
    return sourceCandidates.value.filter((item) => !selected.has(item.key))
  })
  const sourceToAdd = ref('')
  function addSource(key) {
    if (key && !ruleOptions.sourceItemKeys.includes(key)) ruleOptions.sourceItemKeys.push(key)
    sourceToAdd.value = ''
  }
  function removeSource(key) {
    ruleOptions.sourceItemKeys = ruleOptions.sourceItemKeys.filter((item) => item !== key)
  }
  function sourceLabelsFor(code, keys) {
    const selected = Array.isArray(keys) && keys.length ? keys : defaultSourceKeys(code)
    const candidates = sourceCandidatesFor(code)
    const labelMap = Object.fromEntries(candidates.map((item) => [item.key, item.label]))
    return selected.map((key) => labelMap[key] || key)
  }
  function ruleSourceText(row) {
    const params = parseRuleParameters(row)
    return sourceLabelsFor(row.metric_code, params.source_item_keys).join('、')
  }
  function sourceStatusFor(code, keys) {
    const selected = Array.isArray(keys) && keys.length ? keys : defaultSourceKeys(code)
    const candidates = sourceCandidatesFor(code)
    const selectedRows = selected.map((key) => candidates.find((item) => item.key === key) || {
      key,
      label: key,
      command: '',
      enabled: false,
      missing: true,
      statusText: '平台采集项目录中不存在',
    })
    if (!selectedRows.length) return { missing: false, anyEnabled: false, statusText: '' }
    if (selectedRows.some((item) => item.missing)) {
      return { missing: true, anyEnabled: false, statusText: '来源未配置' }
    }
    const anyEnabled = selectedRows.some((item) => item.enabled)
    return {
      missing: false,
      anyEnabled,
      statusText: anyEnabled ? '来源已启用' : '来源未启用',
    }
  }
  const supportsSourceSelection = computed(() => SOURCE_SELECTION_METRICS.has(form.value.metric_code))
  const metricSourceWarning = computed(() => {
    if (!supportsSourceSelection.value) return ''
    const rows = metricSourceRows.value
    if (!rows.length) return '请至少保留一个来源采集项；可从右侧“添加采集项”重新添加。'
    const missing = rows.filter((item) => item.missing)
    if (missing.length) {
      return `来源采集项“${missing.map((item) => item.label).join('、')}”在平台采集项目录中不存在，该指标暂时无法产生数据。`
    }
    if (!rows.some((item) => item.enabled)) {
      return `当前启用的采集模板均未启用已选来源采集项：${rows.map((item) => item.label).join('、')}；规则保存后暂时不会产生数据，请先到“采集模板”的采集项目录点击“启用”（会同步更新所有模板）。`
    }
    const pending = rows.filter((item) => !item.enabled)
    return pending.length
      ? `提示：${pending.map((item) => item.label).join('、')} 当前未在启用模板中开启，该来源暂时不会产生数据。`
      : ''
  })
  const metricOptions = computed(() => {
    const options = metrics.value
      .filter((item) => (ruleKind.value === 'event') === EVENT_RULE_METRICS.has(item.code))
      .map((item) => {
        const source = item.item_label ? `来源：${item.item_label}` : ''
        return {
          value: item.code,
          label: source ? `${item.label || item.code}（${source}）` : (item.label || item.code),
        }
      })
    const current = form.value.metric_code
    const allowed = current && ((ruleKind.value === 'event') === EVENT_RULE_METRICS.has(current))
    if (allowed && !options.some((item) => item.value === current)) {
      const info = metricMap.value[current]
      const source = info?.item_label ? `来源：${info.item_label}` : ''
      options.unshift({
        value: current,
        label: source ? `${info?.label || '当前指标'}（${source}）` : (info?.label || '当前指标'),
      })
    }
    return options
  })
  const metricSourceInfo = computed(() => {
    const code = form.value.metric_code
    if (!code) return null
    const info = metricMap.value[code]
    return {
      code,
      label: info?.label || code,
      unit: info?.unit || '',
      description: info?.description || '',
      itemLabel: info?.item_label || '',
      rows: sourceCandidatesFor(code),
    }
  })
  const dimensionFieldVisible = computed(() => {
    if (isHealthMetric.value) return true
    if (isEventMetric.value || isEventRule.value) return false
    return Boolean(metricMap.value[form.value.metric_code]?.dimension_supported)
  })
  const dimensionFieldConfig = computed(() => {
    const code = form.value.metric_code
    const info = metricMap.value[code] || {}
    if (isHealthMetric.value) {
      return {
        label: '只看哪个设备（可空）',
        hint: '填磁盘设备或内存控制器，例如 /dev/sda、mc0；留空表示检查全部磁盘/内存控制器',
      }
    }
    const dimension = info.dimension_label || '对象'
    return {
      label: `只看哪个${dimension}（可空）`,
      hint: `按${dimension}过滤，例如 /var 或 eth0；留空表示匹配全部${dimension}`,
    }
  })
  const hiddenForAll = new Set([
    'rule_code', 'threshold_unit', 'dedup_window_sec', 'silence_window_sec',
    'baseline_window_days', 'parameters_json', 'enabled',
  ])
  const eventHiddenKeys = new Set([
    'operator', 'threshold_value', 'duration_sec', 'compare_window_sec', 'severity',
  ])
  const ruleFields = computed(() => baseRuleFields
    .filter((item) => {
      if (item.key === 'dimension_pattern') return dimensionFieldVisible.value && !isHealthMetric.value
      return !hiddenForAll.has(item.key) && !(isEventRule.value && eventHiddenKeys.has(item.key))
    })
    .map((item) => {
      if (item.key === 'name') return { ...item, label: '规则名称', hint: '页面展示的易懂名称，例如 CPU 使用率过高' }
      if (item.key === 'metric_code') {
        return {
          ...item,
          label: '监控指标',
          type: 'select',
          options: metricOptions.value,
          hint: ruleKind.value === 'event'
            ? '指标均来自平台采集项目录，选择后在下方配置告警条件与来源采集项'
            : '指标来自平台采集项目录的数值类采集结果，选择后可在下方查看来源采集项与实际只读命令',
        }
      }
      if (item.key === 'dimension_pattern') {
        return { ...item, ...dimensionFieldConfig.value }
      }
      if (item.key === 'operator') return { ...item, label: '判定方式', hint: '单个阈值时使用；如选择分级阈值则以各分级条件为准' }
      if (item.key === 'threshold_value') {
        const disabled = ruleOptions.useLevels
        return {
          ...item,
          label: '阈值',
          disabled,
          hint: disabled
            ? '已启用下方“分级阈值”，此处无需填写'
            : '与指标单位一致，例如 60 表示 60%；磁盘/内存健康计数填 0 表示发现任意异常即告警',
        }
      }
      if (item.key === 'duration_sec') return { ...item, label: '连续满足多久（秒）', hint: '条件需要持续多久才告警，0 表示立即' }
      if (item.key === 'compare_window_sec') {
        return {
          ...item,
          label: '统计时间范围（秒）',
          hint: '统计最近多长时间的数据，例如 300=近 5 分钟、3600=近 1 小时',
        }
      }
      if (item.key === 'severity') {
        return {
          ...item,
          label: '命中告警等级',
          disabled: ruleOptions.useLevels,
          options: [
            { value: 'P0', label: 'P0 灾难' },
            { value: 'P1', label: 'P1 严重' },
            { value: 'P2', label: 'P2 预警' },
            { value: 'P3', label: 'P3 提示' },
          ],
          hint: ruleOptions.useLevels
            ? '已启用分级阈值，将按命中的分级自动取对应等级'
            : 'P0 最严重，P3 最轻；如资源轻度可设 P3，严重设 P1',
        }
      }
      if (item.key === 'scope_id') {
        return { ...item, type: 'select', options: scopeIdOptions.value, disabled: form.value.scope_type === 'global', hint: scopeIdHint.value }
      }
      if (item.key === 'scope_type') return { ...item, hint: '全局=对全部机器生效（批量绑定）；集群=对该集群全部机器生效；节点=只对单台机器生效' }
      return item
    }))
  watch(form, () => { validation.value = null }, { deep: true, flush: 'sync' })
  watch(ruleOptions, () => { validation.value = null }, { deep: true, flush: 'sync' })
  watch(() => form.value.metric_code, (code, oldCode) => {
    if (!dimensionFieldVisible.value && form.value.dimension_pattern) {
      form.value.dimension_pattern = ''
    }
    if (oldCode && code !== oldCode && oldCode === 'smart_health_issue_count' && code !== 'smart_health_issue_count') {
      ruleOptions.keywords = ''
      ruleOptions.excludeKeywords = ''
    }
    if (code === 'smart_health_issue_count') {
      if (!ruleOptions.keywords) ruleOptions.keywords = 'failed'
      if (!ruleOptions.excludeKeywords) ruleOptions.excludeKeywords = 'passed'
    }
    if (!SOURCE_SELECTION_METRICS.has(code)) return
    const allowed = sourceCandidatesFor(code).map((item) => item.key)
    const filtered = ruleOptions.sourceItemKeys.filter((key) => allowed.includes(key))
    ruleOptions.sourceItemKeys = filtered.length ? filtered : defaultSourceKeys(code)
  })

  function resetOptions(parameters, metricCode) {
    const params = parameters && typeof parameters === 'object' ? parameters : {}
    const code = metricCode || form.value.metric_code
    ruleOptions.sourceItemKeys = Array.isArray(params.source_item_keys)
      ? params.source_item_keys.map((item) => String(item)).filter(Boolean)
      : defaultSourceKeys(code)
    const levels = Array.isArray(params.levels) ? params.levels : []
    ruleOptions.useLevels = levels.length > 0
    ruleOptions.levels = levels.map((level) => ({
      operator: level.operator || 'gte',
      threshold: String(level.threshold ?? ''),
      severity: level.severity || 'P3',
    }))
    ruleOptions.onlyNew = params.only_new !== false
    ruleOptions.minSeverity = params.min_severity || 'P2'
    ruleOptions.keywords = Array.isArray(params.keywords)
      ? params.keywords.join(',')
      : (params.keywords || (code === 'smart_health_issue_count' ? 'failed' : ''))
    ruleOptions.excludeKeywords = Array.isArray(params.exclude_keywords)
      ? params.exclude_keywords.join(',')
      : (params.exclude_keywords || (code === 'smart_health_issue_count' ? 'passed' : ''))
    if (Array.isArray(params.categories)) {
      ruleOptions.categories = params.categories.map((item) => String(item).trim()).filter(Boolean)
    } else {
      ruleOptions.categories = String(params.categories || '')
        .split(/[,，]/)
        .map((item) => item.trim())
        .filter(Boolean)
    }
  }

  function setRuleKind(kind) {
    if (ruleKind.value === kind) return
    ruleKind.value = kind
    templateKey.value = ''
    const code = form.value.metric_code
    const allowed = kind === 'event' ? EVENT_RULE_METRICS.has(code) : !EVENT_RULE_METRICS.has(code)
    if (code && !allowed) {
      form.value = {
        ...form.value,
        metric_code: '',
        operator: 'gt',
        threshold_value: null,
        threshold_unit: '',
        duration_sec: 0,
        compare_window_sec: 300,
        dimension_pattern: '',
        parameters_json: null,
      }
      ruleOptions.useLevels = false
      ruleOptions.levels = []
      ruleOptions.sourceItemKeys = []
      ruleOptions.eventTriggerMode = 'any'
      ruleOptions.eventCount = 1
      validation.value = null
    }
  }

  function syncEventTriggerFromForm() {
    const operator = form.value.operator
    const threshold = Number(form.value.threshold_value)
    if ((operator === 'gt' || operator === 'gte') && Number.isFinite(threshold) && threshold > 0) {
      ruleOptions.eventTriggerMode = 'count'
      ruleOptions.eventCount = operator === 'gt' ? threshold + 1 : threshold
    } else {
      ruleOptions.eventTriggerMode = 'any'
      ruleOptions.eventCount = 1
    }
  }

  function addLevel() {
    ruleOptions.levels.push({ operator: 'gte', threshold: '', severity: 'P3' })
  }

  function removeLevel(index) {
    ruleOptions.levels.splice(index, 1)
    if (!ruleOptions.levels.length) ruleOptions.useLevels = false
  }

  function buildRulePayload() {
    const sourceForm = { ...form.value }
    let eventOperator = 'gt'
    let eventThreshold = 0
    if (isEventMetric.value || isHealthMetric.value) {
      if (ruleOptions.eventTriggerMode === 'count') {
        const count = Number(ruleOptions.eventCount)
        if (!Number.isInteger(count) || count < 1) throw new Error(isHealthMetric.value ? '异常数量必须是大于等于 1 的整数' : '触发条数必须是大于等于 1 的整数')
        eventOperator = 'gte'
        eventThreshold = count
      }
      sourceForm.operator = eventOperator
      sourceForm.threshold_value = eventThreshold
      sourceForm.threshold_unit = isHealthMetric.value ? '个' : '条'
      sourceForm.duration_sec = 0
      if (!sourceForm.compare_window_sec) sourceForm.compare_window_sec = isHealthMetric.value ? 300 : 3600
    }
    if (!sourceForm.rule_code) {
      sourceForm.rule_code = `rule_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`
      form.value.rule_code = sourceForm.rule_code
    }
    if (!sourceForm.threshold_unit) {
      sourceForm.threshold_unit = isEventMetric.value ? '条' : (metricMap.value[sourceForm.metric_code]?.unit || '')
    }
    const data = payloadFor(baseRuleFields, sourceForm)
    if (isEventMetric.value) form.value.operator = data.operator
    if (isEventMetric.value) form.value.threshold_value = data.threshold_value
    const parameters = data.parameters_json && typeof data.parameters_json === 'object' && !Array.isArray(data.parameters_json)
      ? { ...data.parameters_json }
      : {}
    if (isEventMetric.value) {
      parameters.only_new = Boolean(ruleOptions.onlyNew)
      parameters.min_severity = ruleOptions.minSeverity || 'P3'
      parameters.keywords = String(ruleOptions.keywords || '').trim()
      parameters.exclude_keywords = String(ruleOptions.excludeKeywords || '').trim()
      parameters.categories = Array.isArray(ruleOptions.categories)
        ? ruleOptions.categories.join(',')
        : String(ruleOptions.categories || '').trim()
      data.threshold_unit = '条'
      data.duration_sec = 0
      data.operator = eventOperator
      data.threshold_value = eventThreshold
    }
    if (isHealthMetric.value) {
      data.threshold_unit = '个'
      data.duration_sec = 0
      data.operator = eventOperator
      data.threshold_value = eventThreshold
    }
    if (form.value.metric_code === 'smart_health_issue_count') {
      parameters.keywords = String(ruleOptions.keywords || '').trim()
      parameters.exclude_keywords = String(ruleOptions.excludeKeywords || '').trim()
    }
    if (SOURCE_SELECTION_METRICS.has(data.metric_code)) {
      if (!ruleOptions.sourceItemKeys.length) throw new Error('请至少保留一个来源采集项')
      parameters.source_item_keys = [...ruleOptions.sourceItemKeys]
    }
    if (isLevelMetric.value && !isEventRule.value) {
      if (ruleOptions.useLevels) {
        if (!ruleOptions.levels.length) throw new Error('请至少添加一条分级阈值')
        parameters.levels = ruleOptions.levels.map((level, index) => {
          const threshold = Number(level.threshold)
          if (!Number.isFinite(threshold)) throw new Error(`第 ${index + 1} 级阈值必须填写数字`)
          return {
            operator: level.operator || 'gte',
            threshold,
            severity: level.severity || 'P3',
          }
        })
        data.threshold_value = null
        if (!data.operator) data.operator = 'gte'
      } else {
        delete parameters.levels
      }
    }
    data.parameters_json = Object.keys(parameters).length ? parameters : null
    return data
  }

  function refresh() { return resource.load(filters) }
  function search() { resource.page.value = 1; return refresh() }

  function applyTemplate(key) {
    const template = RULE_TEMPLATES.find((item) => item.value === key)
    if (!template) return
    ruleKind.value = EVENT_RULE_METRICS.has(template.values.metric_code) ? 'event' : 'resource'
    const { parameters_json, ...rest } = template.values
    form.value = { ...form.value, ...rest, dimension_pattern: '', parameters_json: parameters_json ? JSON.stringify(parameters_json) : null, rule_code: rest.rule_code || form.value.rule_code }
    resetOptions(parameters_json, rest.metric_code)
    syncEventTriggerFromForm()
  }
  watch(templateKey, (key) => { if (key) applyTemplate(key) })

  function edit(row) {
    selected.value = row ?? null
    templateKey.value = ''
    ruleKind.value = row && EVENT_RULE_METRICS.has(row.metric_code) ? 'event' : 'resource'
    const source = row ?? {
      rule_code: `rule_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`,
      duration_sec: 0,
      compare_window_sec: 300,
      severity: 'P2',
      scope_type: 'global',
      dedup_window_sec: 300,
      silence_window_sec: 1800,
      enabled: true,
    }
    form.value = formValues(baseRuleFields, source)
    resetOptions(source.parameters_json, source.metric_code)
    syncEventTriggerFromForm()
    formError.value = ''
    validation.value = null
    editorOpen.value = true
  }
  function closeEditor(done) { if (!saving.value && !validating.value) done() }
  function validationPayload(payload) { return Object.fromEntries(validationKeys.map((key) => [key, payload[key]])) }
  async function validate() {
    if (validating.value || saving.value) return
    formError.value = ''
    validating.value = true
    try {
      const data = buildRulePayload()
      const snapshot = JSON.stringify(form.value)
      const result = await request({ url: '/risk/rules/validate', method: 'post', data: validationPayload(data) })
      if (snapshot === JSON.stringify(form.value)) validation.value = result
    } catch (reason) { formError.value = errorText(reason) }
    finally { validating.value = false }
  }
  async function removeRule(row) {
    if (!store.canOperate) throw new Error('当前用户无操作权限')
    await request({ url: `/risk/rules/${row.id}`, method: 'delete' })
    if (selected.value && selected.value.id === row.id) {
      editorOpen.value = false
      selected.value = null
    }
    await refresh()
  }
  async function toggleRule(row) {
    if (!store.canOperate) throw new Error('当前用户无操作权限')
    await request({
      url: `/risk/rules/${row.id}/enabled`,
      method: 'patch',
      data: { enabled: !row.enabled },
    })
    await refresh()
  }
  async function save() {
    if (saving.value || validating.value) return
    formError.value = ''
    saving.value = true
    try {
      if (!store.canOperate) throw new Error('当前用户无操作权限')
      const data = buildRulePayload()
      validation.value = await request({ url: '/risk/rules/validate', method: 'post', data: validationPayload(data) })
      if (!validation.value.valid) return
      if (selected.value) data.id = selected.value.id
      await request({ url: '/risk/rules', method: 'post', data })
      editorOpen.value = false
      await refresh()
    } catch (reason) { formError.value = errorText(reason) }
    finally { saving.value = false }
  }
  onMounted(refresh)
  onMounted(async () => {
    const safeCall = (loader) => Promise.resolve().then(() => loader())
    const [metricResult, policyResult, catalogResult] = await Promise.allSettled([
      safeCall(listRiskMetrics),
      safeCall(listCollectPolicies),
      safeCall(getCollectCatalog),
    ])
    if (metricResult.status === 'fulfilled') {
      const data = metricResult.value
      metrics.value = Array.isArray(data) ? data : data?.items || []
    } else {
      metrics.value = []
    }
    collectPolicies.value = policyResult.status === 'fulfilled' && Array.isArray(policyResult.value)
      ? policyResult.value
      : []
    collectCatalog.value = catalogResult.status === 'fulfilled' && Array.isArray(catalogResult.value)
      ? catalogResult.value
      : []
  })
  return {
    ...resource,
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
    isEventMetric,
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
    collectPolicies,
    collectCatalog,
    scopeClusters,
    scopeNodes,
    templateKey,
    applyTemplate,
    addLevel,
    removeLevel,
    refresh,
    search,
    edit,
    closeEditor,
    validate,
    save,
    removeRule,
    toggleRule,
  }
}
