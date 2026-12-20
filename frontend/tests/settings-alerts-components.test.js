import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import Alerts from '../src/views/Alerts.vue'
import RiskRules from '../src/views/RiskRules.vue'
import SystemSettings from '../src/views/SystemSettings.vue'
import SystemConfigTab from '../src/components/SystemConfigTab.vue'
import RobotTab from '../src/components/RobotTab.vue'
import SilenceTab from '../src/components/SilenceTab.vue'
import ContractFields from '../src/components/ContractFields.vue'
import request from '../src/utils/request.js'
import { clearSession, saveSession } from '../src/utils/session.js'
import { payloadFor, ruleFields, validationKeys } from '../src/utils/contracts.js'

vi.mock('../src/utils/request.js', () => ({ default: vi.fn() }))

const SelectStub = defineComponent({ name: 'ElSelect', props: ['modelValue', 'disabled'], emits: ['update:modelValue'], template: `<select :disabled="disabled" @change="$emit('update:modelValue', $event.target.value)"><slot /></select>` })
const OptionStub = defineComponent({ props: ['value', 'label'], template: '<option :value="value">{{ label ?? value }}</option>' })
const wrappers = []
const alert = { id: 7, alert_no: 'A7', title: 'CPU 告警', severity: 'P1', ack_status: 'pending', push_status: 'failed' }
const rule = { id: 9, version: 3, rule_code: 'cpu.high', name: 'CPU 高负载', metric_code: 'cpu_user_pct', operator: 'gt', threshold_value: '85.50', duration_sec: 60, compare_window_sec: 300, severity: 'P2', scope_type: 'global', dedup_window_sec: 300, silence_window_sec: 1800, enabled: true, parameters_json: { values: [1, 2] } }
const valid = { valid: true, errors: [], warnings: [], metric: { code: 'cpu_user_pct' } }
let rows, post, validation

function login(role = 'operator') {
  saveSession({ access_token: 'test-token', expires_at: new Date(Date.now() + 60000).toISOString(), user: { id: 12, username: 'test', role } })
}
function render(component) {
  const wrapper = mount(component, { global: { plugins: [ElementPlus, createPinia()], stubs: { teleport: true, ElSelect: SelectStub, ElOption: OptionStub } } })
  wrappers.push(wrapper)
  return wrapper
}
function button(wrapper, text) {
  const result = wrapper.findAll('button').find((item) => item.text() === text)
  expect(result, text).toBeTruthy()
  return result
}
async function click(wrapper, text) {
  await button(wrapper, text).trigger('click')
  await flushPromises()
}
async function fill(wrapper, values) {
  const fields = wrapper.findComponent(ContractFields)
  fields.vm.$emit('update:modelValue', { ...fields.props('modelValue'), ...values })
  await flushPromises()
}
const mutations = () => request.mock.calls.map(([config]) => config).filter((config) => config.method === 'post')

beforeEach(() => {
  vi.clearAllMocks()
  clearSession()
  login()
  rows = {}
  post = vi.fn(async (config) => ({ ...config.data, id: 1, active: false }))
  validation = vi.fn(async () => valid)
  request.mockImplementation(async (config) => {
    if (config.url === '/risk/rules/validate') return validation(config)
    if (config.method === 'post') return post(config)
    return { items: rows[config.url] ?? [], total: (rows[config.url] ?? []).length }
  })
})
afterEach(() => {
  wrappers.splice(0).forEach((wrapper) => wrapper.unmount())
  clearSession()
})

describe('Alerts 真实交互', () => {
  it('渲染等级三色及推送、确认状态，不把确认当作风险恢复', async () => {
    rows['/alerts'] = ['P0', 'P1', 'P2', 'P3', 'unknown'].map((severity, id) => ({ ...alert, id, severity, push_status: ['failed', 'retry', 'pending', 'success', 'suppressed'][id], ack_status: id === 3 ? 'acked' : 'pending' }))
    const wrapper = render(Alerts)
    await flushPromises()
    expect(wrapper.findAll('.severity').map((item) => item.element.style.color)).toEqual(['rgb(245, 63, 63)', 'rgb(245, 63, 63)', 'rgb(255, 125, 0)', 'rgb(0, 180, 42)', 'rgb(134, 144, 156)'])
    expect(wrapper.findAll('.severity').map((item) => item.text())).toEqual(['紧急', '严重', '预警', '提示', 'unknown'])
    expect(wrapper.text()).toContain('管理 IP')
    expect(wrapper.text()).not.toContain('集群 / 节点')
    expect(wrapper.findAll('.push-status').map((item) => item.element.style.color)).toEqual(['rgb(245, 63, 63)', 'rgb(255, 125, 0)', 'rgb(255, 125, 0)', 'rgb(0, 180, 42)', 'rgb(255, 125, 0)'])
    expect(wrapper.findAll('.ack-status')[3].element.style.color).toBe('rgb(0, 180, 42)')
    expect(wrapper.findAll('button').filter((item) => item.text() === '确认告警')[3].attributes('disabled')).toBeDefined()
  })

  it('确认提交登录人及去空格备注，成功刷新列表', async () => {
    rows['/alerts'] = [alert]
    post.mockImplementation(async () => { rows['/alerts'] = [{ ...alert, ack_status: 'acked' }]; return rows['/alerts'][0] })
    const wrapper = render(Alerts)
    await flushPromises()
    await click(wrapper, '确认告警')
    expect(wrapper.text()).toContain('不代表风险已恢复')
    await wrapper.find('textarea').setValue('  已接手  ')
    await click(wrapper, '提交确认')
    expect(post).toHaveBeenCalledWith({ url: '/alerts/7/ack', method: 'post', data: { ack_by: 12, ack_note: '已接手' } })
    expect(wrapper.find('.ack-status').text()).toBe('已确认')
    expect(request.mock.calls.filter(([config]) => config.url === '/alerts' && !config.method)).toHaveLength(2)
  })

  it('确认失败保留对话框并允许重试', async () => {
    rows['/alerts'] = [alert]
    post.mockRejectedValueOnce(new Error('确认失败'))
    const wrapper = render(Alerts)
    await flushPromises()
    await click(wrapper, '确认告警')
    await click(wrapper, '提交确认')
    expect(wrapper.text()).toContain('确认失败')
    expect(button(wrapper, '提交确认').attributes('disabled')).toBeUndefined()
    await click(wrapper, '提交确认')
    expect(post).toHaveBeenCalledTimes(2)
    expect(post.mock.calls[1][0].data.ack_note).toBeNull()
  })

  it.each([true, false])('重检根据接口风险状态展示结果 %s，且不调用通知接口', async (riskExists) => {
    rows['/alerts'] = [alert]
    post.mockResolvedValue({ risk_exists: riskExists, risk_event_status: riskExists ? 'open' : 'closed', evaluated_rules: 4, triggered_rules: riskExists ? 1 : 0, alert })
    const wrapper = render(Alerts)
    await flushPromises()
    await click(wrapper, '重新检测')
    expect(mutations()).toEqual([{ url: '/alerts/7/retry', method: 'post', data: { operator_id: 12 } }])
    expect(wrapper.text()).toContain(riskExists ? '风险仍存在' : '风险未处于活动状态')
    expect(wrapper.text()).toContain('重检不重发通知')
    expect(wrapper.find(riskExists ? '.el-alert--warning' : '.el-alert--success').exists()).toBe(true)
  })

  it('重检失败显示错误，无成功结果', async () => {
    rows['/alerts'] = [alert]
    post.mockRejectedValue(new Error('重检失败'))
    const wrapper = render(Alerts)
    await flushPromises()
    await click(wrapper, '重新检测')
    expect(wrapper.text()).toContain('重检失败')
    expect(wrapper.text()).not.toContain('重检结果：')
  })

  it('筛选、分页与重置遵循请求契约，且不再展示时间范围与原始通道输入', async () => {
    const wrapper = render(Alerts)
    await flushPromises()
    expect(wrapper.text()).not.toContain('时间范围')
    expect(wrapper.findComponent({ name: 'ElDatePicker' }).exists()).toBe(false)
    const selects = wrapper.findAllComponents({ name: 'ElSelect' })
    selects[2].vm.$emit('update:modelValue', 'P2')
    selects[3].vm.$emit('update:modelValue', 'failed')
    selects[4].vm.$emit('update:modelValue', 'pending')
    selects[5].vm.$emit('update:modelValue', 'dingtalk')
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(request).toHaveBeenLastCalledWith({ url: '/alerts', params: { severity: 'P2', push_status: 'failed', ack_status: 'pending', channel: 'dingtalk', page: 1, page_size: 20 } })
    const pager = wrapper.findComponent({ name: 'ElPagination' })
    pager.vm.$emit('update:current-page', 2)
    pager.vm.$emit('current-change', 2)
    await flushPromises()
    expect(request.mock.calls.at(-1)[0].params).toMatchObject({ page: 2, severity: 'P2' })
    await click(wrapper, '重置')
    expect(request).toHaveBeenLastCalledWith({ url: '/alerts', params: { page: 1, page_size: 20 } })
  })

  it('只读用户不能确认或重检，弹窗打开后权限撤销也阻止提交', async () => {
    rows['/alerts'] = [alert]
    const wrapper = render(Alerts)
    await flushPromises()
    await click(wrapper, '确认告警')
    login('viewer')
    await flushPromises()
    for (const text of ['确认告警', '重新检测', '提交确认']) expect(button(wrapper, text).attributes('disabled')).toBeDefined()
    await click(wrapper, '提交确认')
    expect(mutations()).toEqual([])
  })
})

describe('RiskRules 编辑保存', () => {
  beforeEach(() => { rows['/risk/rules'] = [rule] })
  it('编辑回填完整字段，保存先校验再携带 id 提交，刷新列表', async () => {
    const wrapper = render(RiskRules)
    await flushPromises()
    await click(wrapper, '编辑')
    expect(wrapper.findComponent(ContractFields).props('modelValue')).toMatchObject({ threshold_value: '85.50', parameters_json: '{\n  "values": [\n    1,\n    2\n  ]\n}' })
    await fill(wrapper, { name: '新名称', threshold_value: '90.125' })
    const expected = payloadFor(ruleFields, wrapper.findComponent(ContractFields).props('modelValue'))
    await click(wrapper, '保存规则')
    expect(mutations()).toEqual([
      { url: '/risk/rules/validate', method: 'post', data: Object.fromEntries(validationKeys.map((key) => [key, expected[key]])) },
      { url: '/risk/rules', method: 'post', data: { ...expected, id: 9 } },
    ])
    expect(request.mock.calls.filter(([config]) => config.url === '/risk/rules' && !config.method)).toHaveLength(2)
  })
  it('校验不通过不保存，编辑后清除旧校验结果', async () => {
    validation.mockResolvedValue({ ...valid, valid: false, errors: ['指标不匹配'] })
    const wrapper = render(RiskRules)
    await flushPromises()
    await click(wrapper, '编辑')
    await click(wrapper, '保存规则')
    expect(post).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('指标不匹配')
    await fill(wrapper, { threshold_value: '91' })
    expect(wrapper.text()).not.toContain('规则校验未通过')
  })
  it.each(['validate', 'save'])('%s 请求失败保留表单且允许重试', async (stage) => {
    if (stage === 'validate') validation.mockRejectedValueOnce(new Error('校验服务失败'))
    else post.mockRejectedValueOnce(new Error('规则保存失败'))
    const wrapper = render(RiskRules)
    await flushPromises()
    await click(wrapper, '编辑')
    await click(wrapper, '保存规则')
    expect(wrapper.text()).toContain(stage === 'validate' ? '校验服务失败' : '规则保存失败')
    expect(wrapper.findComponent(ContractFields).props('modelValue').rule_code).toBe('cpu.high')
    await click(wrapper, '保存规则')
    expect(post).toHaveBeenCalled()
  })
  it('新增规则时可套用常用模板，明确无需填写命令', async () => {
    const wrapper = render(RiskRules)
    await flushPromises()
    await click(wrapper, '新增规则')
    expect(wrapper.text()).toContain('不需要写任何命令')
    await wrapper.find('.template-select').setValue('cpu_high')
    await flushPromises()
    expect(wrapper.findComponent(ContractFields).props('modelValue')).toMatchObject({ metric_code: 'cpu_user_pct', operator: 'gt', threshold_value: '85', duration_sec: 900, compare_window_sec: 1800, severity: 'P2' })
  })
  it('只读用户可查看但不可新增、编辑和保存', async () => {
    login('viewer')
    const wrapper = render(RiskRules)
    await flushPromises()
    expect(button(wrapper, '新增规则').attributes('disabled')).toBeDefined()
    await click(wrapper, '查看')
    expect(wrapper.findComponent(ContractFields).props('disabled')).toBe(true)
    expect(button(wrapper, '保存规则').attributes('disabled')).toBeDefined()
    await click(wrapper, '保存规则')
    expect(mutations()).toEqual([])
  })
})

const forms = [
  { name: '系统配置', component: SystemConfigTab, endpoint: '/system/configs', open: '新增 / 覆盖配置', values: { config_key: 'notify.max_retries', config_value: '4', value_type: 'int' }, identity: 'operator_id', message: '保存成功不代表运行时已生效' },
  { name: '机器人', component: RobotTab, endpoint: '/dingtalk/robots', open: '新增机器人', values: { name: 'ops', webhook: 'https://example.test/robot', secret: 'test-secret' }, identity: 'operator_id', message: '尚未验证通知发送结果' },
  { name: '静默', component: SilenceTab, endpoint: '/alert-silences', open: '新增静默', values: { name: '维护', start_at: new Date('2026-10-21T08:00:00+08:00'), end_at: new Date('2026-10-21T09:00:00+08:00'), reason: '维护窗口' }, identity: 'created_by', message: '当前未生效' },
]

describe.each(forms)('SystemSettings $name 表单', ({ component, endpoint, open, values, identity, message }) => {
  it('成功提交真实字段和登录人，刷新列表并展示准确生效边界', async () => {
    const wrapper = render(component)
    await flushPromises()
    await click(wrapper, open)
    await fill(wrapper, values)
    await click(wrapper, '提交')
    expect(post).toHaveBeenCalledTimes(1)
    expect(post.mock.calls[0][0]).toMatchObject({ url: endpoint, method: 'post', data: { [identity]: 12 } })
    if (endpoint === '/alert-silences') expect(post.mock.calls[0][0].data).toMatchObject({ start_at: '2026-10-21T00:00:00.000Z', end_at: '2026-10-21T01:00:00.000Z' })
    expect(wrapper.find('.el-alert--success').text()).toContain(message)
    expect(request.mock.calls.filter(([config]) => config.url === endpoint && !config.method)).toHaveLength(2)
    await click(wrapper, open)
    expect(wrapper.find('.el-alert--success').exists()).toBe(false)
  })
  it('接口失败保留输入、显示错误而不显示成功，允许重试', async () => {
    post.mockRejectedValueOnce({ response: { data: { detail: '后端拒绝保存' } } })
    const wrapper = render(component)
    await flushPromises()
    await click(wrapper, open)
    await fill(wrapper, values)
    await click(wrapper, '提交')
    expect(wrapper.text()).toContain('后端拒绝保存')
    expect(wrapper.find('.el-alert--success').exists()).toBe(false)
    expect(wrapper.findComponent(ContractFields).props('modelValue')).toMatchObject(values)
    await click(wrapper, '提交')
    expect(post).toHaveBeenCalledTimes(2)
    expect(wrapper.find('.el-alert--success').exists()).toBe(true)
  })
  it('必填校验失败不请求保存', async () => {
    const wrapper = render(component)
    await flushPromises()
    await click(wrapper, open)
    await click(wrapper, '提交')
    expect(wrapper.text()).toContain('请填写')
    expect(post).not.toHaveBeenCalled()
  })
  it('查看权限禁用新增，打开表单后撤销权限禁用提交及全部字段', async () => {
    const wrapper = render(component)
    await flushPromises()
    await click(wrapper, open)
    await fill(wrapper, values)
    login('viewer')
    await flushPromises()
    expect(button(wrapper, open).attributes('disabled')).toBeDefined()
    expect(button(wrapper, '提交').attributes('disabled')).toBeDefined()
    expect(wrapper.findComponent(ContractFields).props('disabled')).toBe(true)
    await click(wrapper, '提交')
    expect(post).not.toHaveBeenCalled()
  })
  it('保存成功而刷新失败时同时保留保存提示和列表错误，不误报保存失败', async () => {
    const wrapper = render(component)
    await flushPromises()
    await click(wrapper, open)
    await fill(wrapper, values)
    post.mockImplementation(async (config) => {
      request.mockRejectedValueOnce(new Error('列表刷新失败'))
      return { ...config.data, active: false }
    })
    await click(wrapper, '提交')
    expect(wrapper.find('.el-alert--success').text()).toContain(message)
    expect(wrapper.text()).toContain('列表刷新失败')
    expect(post).toHaveBeenCalledTimes(1)
  })
})

it('静默生效提示使用后端 active 而非本地时间推断', async () => {
  post.mockResolvedValue({ active: true })
  const wrapper = render(SilenceTab)
  await flushPromises()
  await click(wrapper, '新增静默')
  await fill(wrapper, forms[2].values)
  await click(wrapper, '提交')
  expect(wrapper.find('.el-alert--success').text()).toContain('当前生效中')
})

it('系统设置只读提示及三个 Tab 懒加载使用现有接口', async () => {
  login('viewer')
  const wrapper = render(SystemSettings)
  await flushPromises()
  expect(wrapper.text()).toContain('无提交权限')
  expect(request).toHaveBeenCalledTimes(1)
  await wrapper.findAll('[role="tab"]')[1].trigger('click')
  await flushPromises()
  expect(request).toHaveBeenLastCalledWith({ url: '/dingtalk/robots', params: { page: 1, page_size: 20 } })
  await wrapper.findAll('[role="tab"]')[2].trigger('click')
  await flushPromises()
  expect(request).toHaveBeenLastCalledWith({ url: '/alert-silences', params: { page: 1, page_size: 20 } })
})
