export const severities = ['P0', 'P1', 'P2', 'P3']
export const scopes = ['global', 'cluster', 'node']
export const operators = ['gt', 'gte', 'lt', 'lte', 'eq', 'ne', 'in', 'not_in', 'contains', 'rate_gt', 'zscore_gt', 'predict_full']
export const ENV_LABELS = { prod: '生产环境', staging: '预发环境', test: '测试环境' }
export const SCOPE_LABELS = { global: '全局', cluster: '集群', node: '节点' }
export const OPERATOR_LABELS = { gt: '大于', gte: '大于等于', lt: '小于', lte: '小于等于', eq: '等于', ne: '不等于', in: '属于', not_in: '不属于', contains: '包含', rate_gt: '增长速率大于', zscore_gt: '偏离基线大于', predict_full: '预计写满' }
export const VALUE_TYPE_LABELS = { string: '字符串', int: '整数', json: 'JSON 对象', bool: '布尔值' }
const optionsOf = (labels) => Object.entries(labels).map(([value, label]) => ({ value, label }))
export const ENV_OPTIONS = optionsOf(ENV_LABELS)
export const SCOPE_OPTIONS = optionsOf(SCOPE_LABELS)
export const OPERATOR_OPTIONS = optionsOf(OPERATOR_LABELS)
export const VALUE_TYPE_OPTIONS = optionsOf(VALUE_TYPE_LABELS)
export function labelOf(labels, value) {
  return labels[value] || value || '—'
}
const HOST_KEY_ALGORITHMS = /^(ssh-ed25519|ssh-rsa|ssh-dss|ecdsa-sha2-nistp256|ecdsa-sha2-nistp384|ecdsa-sha2-nistp521|sk-ssh-ed25519@openssh\.com|sk-ecdsa-sha2-nistp256@openssh\.com)$/
export function splitHostKey(line) {
  const parts = String(line).trim().split(/\s+/)
  if (parts.length < 2) throw new Error('请粘贴完整的公钥行，包含算法和公钥内容')
  const [algorithm, publicKey] = parts
  if (!HOST_KEY_ALGORITHMS.test(algorithm)) throw new Error('无法识别的主机公钥算法')
  if (!/^[A-Za-z0-9+/]+={0,2}$/.test(publicKey)) throw new Error('主机公钥内容不是有效的 Base64')
  return { algorithm, publicKey }
}
export async function hostKeyFingerprint(publicKey) {
  try {
    const raw = Uint8Array.from(atob(publicKey), (char) => char.charCodeAt(0))
    const digest = await crypto.subtle.digest('SHA-256', raw)
    return `SHA256:${btoa(String.fromCharCode(...new Uint8Array(digest))).replace(/=+$/, '')}`
  } catch {
    return ''
  }
}
const field = (key, label, type = 'text', options = {}) => ({ key, label, type, ...options })
const scopeFields = [field('scope_type', '作用域', 'select', { options: SCOPE_OPTIONS, required: true, hint: '全局对所有机器生效，集群作用于该集群，节点只作用于单台机器' }), field('scope_id', '作用域对象', 'number', { min: 1, hint: '作用域为集群或节点时必填；可在集群管理、节点管理中查看对应 ID' })]
export const ruleFields = [
  field('rule_code', '规则编码', 'text', { required: true, max: 32, hint: '唯一标识，仅允许字母、数字、下划线、点和连字符，例如 disk_full_p1' }),
  field('name', '规则名称', 'text', { required: true, max: 128, hint: '用于页面展示，可用中文，例如 磁盘使用率过高' }),
  field('metric_code', '指标编码', 'text', { required: true, max: 64, hint: '必须与平台指标一致，常用：cpu_user_pct、cpu_idle_pct、load1、mem_used_pct、fs_used_pct、fs_inode_used_pct' }),
  field('dimension_pattern', '维度正则', 'text', { max: 128, hint: '可选；按维度过滤，如挂载点 /var；留空表示匹配全部维度' }),
  field('operator', '操作符', 'select', { options: OPERATOR_OPTIONS, required: true, hint: '判定方式，例如“大于”表示指标超过阈值时触发' }),
  field('threshold_value', '阈值（保留十进制精度）', 'decimal', { hint: '触发条件的数值，需与指标单位一致' }),
  field('threshold_unit', '阈值单位', 'text', { max: 16, hint: '可选，仅用于展示，如 %、MB、count' }),
  field('duration_sec', '持续秒数', 'number', { required: true, min: 0, max: 86400, hint: '条件需持续多久才告警，0 表示立即' }),
  field('compare_window_sec', '比较窗口秒数', 'number', { required: true, min: 0, max: 604800, hint: '统计最近多长时间的数据' }),
  field('baseline_window_days', '基线窗口天数', 'number', { min: 1, max: 365, hint: '可选；偏离基线类规则使用' }),
  field('severity', '严重等级', 'select', { required: true, options: severities, hint: 'P0 最严重，P3 最轻' }),
  ...scopeFields,
  field('dedup_window_sec', '去重窗口秒数', 'number', { required: true, min: 0, max: 86400, hint: '相同告警在该时间内不重复推送' }),
  field('silence_window_sec', '静默窗口秒数', 'number', { required: true, min: 0, max: 604800, hint: '告警触发后的静默时长' }),
  field('enabled', '启用', 'boolean'),
  field('description', '描述', 'textarea', { max: 512 }),
  field('parameters_json', '参数 JSON 对象', 'json', { hint: '可选；高级参数，必须是标准 JSON 对象，例如 {"key": "value"}' }),
]
export const configFields = [
  field('config_key', '配置键', 'text', { required: true, max: 64 }),
  field('config_value', '配置值', 'textarea', { required: true, allowEmpty: true, max: 4096 }),
  field('value_type', '值类型', 'select', { required: true, options: VALUE_TYPE_OPTIONS }),
  field('description', '描述', 'textarea', { max: 255 }),
]
export const robotFields = [
  field('name', '机器人名称', 'text', { required: true, max: 64 }),
  field('webhook', 'Webhook', 'password', { required: true }),
  field('secret', '加签密钥', 'password'),
  field('at_mobiles', '@ 手机号（逗号分隔）', 'text', { max: 512 }),
  field('at_all', '@ 全体', 'boolean'), ...scopeFields,
  field('enabled', '启用', 'boolean'),
  field('rate_limit_per_min', '每分钟限流', 'number', { required: true, min: 1, max: 600 }),
]
export const silenceFields = [
  field('name', '静默名称', 'text', { required: true, max: 64 }), ...scopeFields,
  field('metric_code', '指标编码（空为全部）', 'text', { max: 64 }),
  field('severity', '严重等级（空为全部）', 'select', { options: severities }),
  field('start_at', '开始时间（本地时区）', 'datetime', { required: true }),
  field('end_at', '结束时间（本地时区）', 'datetime', { required: true }),
  field('reason', '静默原因', 'textarea', { required: true, max: 255 }),
  field('enabled', '启用', 'boolean'),
]
export const validationKeys = ['metric_code', 'dimension_pattern', 'operator', 'threshold_value', 'threshold_unit', 'duration_sec', 'compare_window_sec', 'baseline_window_days', 'severity', 'scope_type', 'scope_id', 'parameters_json']
export function isoTime(value) {
  const date = new Date(value)
  if (!value || Number.isNaN(date.getTime())) throw new Error('请选择有效时间')
  return date.toISOString()
}
export function formatTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? String(value) : date.toISOString()
}
const HTTP_STATUS_HINTS = {
  400: '请求参数有误',
  401: '登录已失效或未认证',
  403: '权限不足，无法执行该操作',
  404: '接口或资源不存在',
  409: '当前状态冲突，请刷新后重试',
  422: '提交内容校验未通过',
  429: '请求过于频繁，请稍后重试',
  500: '后端服务内部错误',
  502: '后端网关或服务异常',
  503: '后端服务暂不可用',
  504: '后端网关超时',
}

function requestTarget(error) {
  const method = String(error?.config?.method || '').toUpperCase()
  const url = error?.config?.url || ''
  return [method, url].filter(Boolean).join(' ')
}

export function errorText(error) {
  if (!error) return '操作失败，请稍后重试'
  const detail = error.response?.data?.detail
  if (typeof detail === 'string' && detail.trim()) return detail
  if (Array.isArray(detail) && detail.length) {
    return detail.map((item) => {
      const location = Array.isArray(item?.loc) && item.loc.length ? `${item.loc.join('.')}: ` : ''
      return `${location}${item?.msg || String(item)}`
    }).join('；')
  }
  const target = requestTarget(error)
  const message = typeof error.message === 'string' ? error.message : ''
  if (error.code === 'ECONNABORTED' || error.code === 'ETIMEDOUT' || /timeout/i.test(message)) {
    let seconds = Number(error.config?.timeout) > 0 ? Math.round(Number(error.config.timeout) / 1000) : 0
    if (!seconds) {
      const match = message.match(/(\d+)\s*ms/i)
      if (match) seconds = Math.max(1, Math.round(Number(match[1]) / 1000))
    }
    const reason = seconds ? `超过 ${seconds} 秒未返回` : '等待响应超时'
    return `${target ? `${target} ` : ''}请求超时：${reason}，请检查后端服务状态、网络或适当延长超时时间`
  }
  if (error.response) {
    const status = error.response.status
    const hint = HTTP_STATUS_HINTS[status] || '请求失败'
    return `${target ? `${target} ` : ''}${hint}（HTTP ${status}）`
  }
  if (error.code === 'ERR_CANCELED' || error.name === 'CanceledError' || error.name === 'AbortError') return '请求已取消'
  if (error.code === 'ERR_NETWORK' || error.isAxiosError || error.request) {
    return `${target ? `${target} ` : ''}无法连接后端服务，请检查服务是否启动、网络或反向代理配置`
  }
  return message.trim() || '操作失败，请稍后重试'
}
export function formValues(fields, source = {}) {
  return Object.fromEntries(fields.map((item) => {
    let value = source[item.key] ?? (item.type === 'boolean' ? false : null)
    if (item.type === 'json' && value !== null) value = JSON.stringify(value, null, 2)
    return [item.key, value]
  }))
}
export function payloadFor(fields, values) {
  const payload = {}
  for (const item of fields) {
    let value = values[item.key]
    if (typeof value === 'string' && item.type !== 'password') value = value.trim()
    const empty = value === '' || value === null || value === undefined
    if (item.required && empty && !item.allowEmpty) throw new Error(`请填写${item.label}`)
    if (empty) value = item.allowEmpty ? '' : null
    else if (item.type === 'number') {
      value = Number(value)
      if (!Number.isSafeInteger(value) || value < (item.min ?? -Infinity) || value > (item.max ?? Infinity)) throw new Error(`${item.label}超出有效整数范围`)
    } else if (item.type === 'json') {
      value = JSON.parse(value)
      if (!value || Array.isArray(value) || typeof value !== 'object') throw new Error(`${item.label}必须为对象`)
    } else if (item.type === 'datetime') value = isoTime(value)
    else if (item.type === 'decimal' && !/^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)$/.test(value)) throw new Error('阈值必须为十进制数')
    if (item.max && typeof value === 'string' && value.length > item.max) throw new Error(`${item.label}过长`)
    payload[item.key] = value
  }
  if ('scope_type' in payload) {
    if (payload.scope_type === 'global') payload.scope_id = null
    else if (!payload.scope_id) throw new Error('集群或节点作用域必须提供 ID')
  }
  if (payload.start_at && payload.end_at && payload.start_at >= payload.end_at) throw new Error('结束时间必须晚于开始时间')
  if ('config_key' in payload || 'rule_code' in payload) {
    if (!/^[A-Za-z0-9_.-]+$/.test(payload.config_key ?? payload.rule_code)) throw new Error('编码仅允许字母、数字、下划线、点和连字符')
  }
  if (payload.value_type === 'int' && !/^[+-]?[0-9]+$/.test(payload.config_value)) throw new Error('配置值必须为整数')
  if (payload.value_type === 'bool' && !['true', 'false', '1', '0'].includes(payload.config_value.toLowerCase())) throw new Error('布尔配置仅支持 true/false/1/0')
  if (payload.value_type === 'json') JSON.parse(payload.config_value)
  return payload
}
