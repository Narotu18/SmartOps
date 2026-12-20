export const SEVERITY_ORDER = ['P0', 'P1', 'P2', 'P3']

export const SEVERITY_COLORS = {
  P0: '#f53f3f',
  P1: '#f53f3f',
  P2: '#ff7d00',
  P3: '#00b42a',
}

export const SEVERITY_LABELS = {
  P0: 'P0 严重',
  P1: 'P1 严重',
  P2: 'P2 预警',
  P3: 'P3 提示',
}

export const SEVERITY_TEXT = {
  P0: '紧急',
  P1: '严重',
  P2: '预警',
  P3: '提示',
}

export const NODE_STATUS_COLORS = {
  online: '#00b42a',
  offline: '#f53f3f',
  fault: '#ff7d00',
  uncollected: '#86909c',
  unknown: '#86909c',
}

export const NODE_STATUS_LABELS = {
  online: '在线',
  offline: '离线',
  fault: '故障',
  uncollected: '未采集',
  unknown: '未采集',
}

export const COLLECT_STATUS_COLORS = {
  success: '#00b42a',
  partial: '#ff7d00',
  failed: '#f53f3f',
  running: '#ff7d00',
  queued: '#86909c',
}

export const COLLECT_STATUS_LABELS = {
  success: '成功',
  partial: '部分成功',
  failed: '失败',
  running: '执行中',
  queued: '排队中',
}

export const RAID_HEALTH_COLORS = {
  healthy: '#00b42a',
  warning: '#ff7d00',
  critical: '#f53f3f',
  unknown: '#86909c',
}

export const RAID_HEALTH_LABELS = {
  healthy: '健康',
  warning: '预警',
  critical: '严重',
  unknown: '未知',
}

export const RISK_STATUS_COLORS = {
  open: '#f53f3f',
  acked: '#ff7d00',
  closed: '#00b42a',
  ignored: '#86909c',
}

export const RISK_STATUS_LABELS = {
  open: '未处理',
  acked: '已确认',
  closed: '已关闭',
  ignored: '已忽略',
}

function toNumber(value) {
  if (value === null || value === undefined || value === '') return null
  const parsed = Number(value)
  return Number.isFinite(parsed) ? parsed : null
}

export function formatDateTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return String(value)
  return date.toLocaleString('zh-CN', { hour12: false })
}

export function formatNumber(value, digits = 0) {
  const parsed = toNumber(value)
  if (parsed === null) return '—'
  return parsed.toLocaleString('zh-CN', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
}

export function formatPercent(value, digits = 2) {
  const parsed = toNumber(value)
  if (parsed === null) return '—'
  return `${parsed.toFixed(digits)}%`
}

export function formatKb(value) {
  const parsed = toNumber(value)
  if (parsed === null) return '—'
  return `${(parsed / 1024 / 1024).toFixed(2)} GiB`
}

export function formatBytes(value) {
  const parsed = toNumber(value)
  if (parsed === null) return '—'
  if (parsed < 1024) return `${parsed} B`
  if (parsed < 1024 ** 2) return `${(parsed / 1024).toFixed(2)} KiB`
  if (parsed < 1024 ** 3) return `${(parsed / 1024 ** 2).toFixed(2)} MiB`
  return `${(parsed / 1024 ** 3).toFixed(2)} GiB`
}
