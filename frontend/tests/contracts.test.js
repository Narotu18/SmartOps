import { describe, expect, it } from 'vitest'
import { configFields, errorText, formValues, formatTime, isoTime, payloadFor, robotFields, ruleFields, silenceFields } from '../src/utils/contracts.js'

describe('contracts', () => {
  it('rule payload keeps every backend field and normalizes scope', () => {
    const source = {
      rule_code: 'cpu.high', name: 'CPU 高负载', metric_code: 'cpu_user_pct', dimension_pattern: '^cpu\\d+$',
      operator: 'gt', threshold_value: '85.50', threshold_unit: '%', duration_sec: 60, compare_window_sec: 300,
      baseline_window_days: 7, severity: 'P1', scope_type: 'global', scope_id: 9, dedup_window_sec: 300,
      silence_window_sec: 1800, enabled: true, description: 'desc', parameters_json: { values: [1, 2] },
    }
    const payload = payloadFor(ruleFields, formValues(ruleFields, source))
    expect(Object.keys(payload).sort()).toEqual(ruleFields.map((field) => field.key).sort())
    expect(payload).toMatchObject({ ...source, scope_id: null, parameters_json: { values: [1, 2] }, threshold_value: '85.50' })
  })

  it('rejects cluster scope without id and invalid config values', () => {
    const rule = { rule_code: 'r1', name: 'n', metric_code: 'load1', operator: 'gt', duration_sec: 0, compare_window_sec: 300, severity: 'P2', scope_type: 'cluster', scope_id: null, dedup_window_sec: 300, silence_window_sec: 1800, enabled: true }
    expect(() => payloadFor(ruleFields, rule)).toThrow('集群或节点作用域必须提供 ID')
    expect(() => payloadFor(configFields, { config_key: 'notify.max_retries', config_value: 'abc', value_type: 'int' })).toThrow('配置值必须为整数')
  })

  it('serializes datetimes with timezone and formats UTC', () => {
    const start = new Date('2026-10-21T08:30:00+08:00')
    expect(isoTime(start)).toBe('2026-10-21T00:30:00.000Z')
    expect(formatTime('2026-10-21T00:30:00Z')).toBe('2026-10-21T00:30:00.000Z')
    const silence = payloadFor(silenceFields, formValues(silenceFields, { name: 's', scope_type: 'global', start_at: start, end_at: new Date('2026-10-21T09:30:00+08:00'), reason: '维护', enabled: true }))
    expect(silence.start_at).toBe('2026-10-21T00:30:00.000Z')
    expect(silence.end_at).toBe('2026-10-21T01:30:00.000Z')
  })

  it('robot payload uses only the documented create fields', () => {
    const payload = payloadFor(robotFields, formValues(robotFields, { name: 'ops', webhook: 'https://example', scope_type: 'global', enabled: true, at_all: false, rate_limit_per_min: 15 }))
    expect(Object.keys(payload).sort()).toEqual(robotFields.map((field) => field.key).sort())
    expect(payload).toMatchObject({ name: 'ops', webhook: 'https://example', scope_id: null, secret: null, rate_limit_per_min: 15 })
  })

  it('错误文案保留后端原因，超时和网络失败给出接口与时长而非原始英文异常', () => {
    expect(errorText({ response: { status: 422, data: { detail: '采集命令无效' } } })).toBe('采集命令无效')
    expect(errorText({ response: { status: 422, data: { detail: [{ loc: ['body', 'command_text'], msg: '不能为空' }] } } })).toBe('body.command_text: 不能为空')
    const timeout = errorText({ code: 'ECONNABORTED', message: 'timeout of 30000ms exceeded', config: { method: 'post', url: '/nodes/2/collect', timeout: 30000 } })
    expect(timeout).toContain('POST /nodes/2/collect')
    expect(timeout).toContain('超过 30 秒未返回')
    expect(timeout).not.toContain('timeout of 30000ms')
    const fallbackTimeout = errorText({ code: 'ECONNABORTED', message: 'timeout of 45000ms exceeded' })
    expect(fallbackTimeout).toContain('超过 45 秒未返回')
    const network = errorText({ code: 'ERR_NETWORK', message: 'Network Error', config: { method: 'get', url: '/nodes' } })
    expect(network).toContain('GET /nodes')
    expect(network).toContain('无法连接后端服务')
    const http = errorText({ response: { status: 502, data: {} }, config: { method: 'post', url: '/nodes/2/collect' } })
    expect(http).toContain('POST /nodes/2/collect')
    expect(http).toContain('HTTP 502')
  })
})
