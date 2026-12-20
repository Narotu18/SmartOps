import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import NodeCreateDialog from '../src/components/nodes/NodeCreateDialog.vue'
import ContractFields from '../src/components/ContractFields.vue'
import request from '../src/utils/request.js'
import { clearSession, saveSession } from '../src/utils/session.js'

vi.mock('../src/utils/request.js', () => ({ default: vi.fn() }))
const cluster = { id: 7, name: '生产集群', cluster_code: 'prod-7' }
const wrappers = []
function login(role = 'operator') {
  saveSession({ access_token: 'test-token', expires_at: new Date(Date.now() + 60000).toISOString(), user: { id: 12, username: 'test', role } })
}
function render(props = {}) {
  const wrapper = mount(NodeCreateDialog, {
    props: { modelValue: true, clusters: [cluster], initialClusterId: 7, ...props },
    global: { plugins: [ElementPlus, createPinia()], stubs: { ElDialog: { template: '<div><slot /><slot name="footer" /></div>' } } },
  })
  wrappers.push(wrapper)
  return wrapper
}
function button(wrapper, text) {
  return wrapper.findAllComponents({ name: 'ElButton' }).find((item) => item.text() === text)
}
async function click(wrapper, text) {
  button(wrapper, text).vm.$emit('click', new MouseEvent('click'))
  await flushPromises()
}
async function fill(wrapper, values, index = 0) {
  const fields = wrapper.findAllComponents(ContractFields)[index]
  fields.vm.$emit('update:modelValue', { ...fields.props('modelValue'), ...values })
  await flushPromises()
}
async function validNode(wrapper) {
  await fill(wrapper, { hostname: 'node-7', ip: '192.0.2.7' })
}
async function auth(wrapper, type) {
  const select = wrapper.findAllComponents({ name: 'ElSelect' }).at(-1)
  select.vm.$emit('update:modelValue', type)
  select.vm.$emit('change', type)
  await flushPromises()
}
const credentials = (wrapper) => wrapper.findAllComponents({ name: 'ElInput' }).filter((item) => item.props('autocomplete') === 'new-password')
async function setSecrets(wrapper, secret, passphrase) {
  credentials(wrapper)[0].vm.$emit('update:modelValue', secret)
  if (passphrase !== undefined) credentials(wrapper)[1].vm.$emit('update:modelValue', passphrase)
  await flushPromises()
}
async function validConnectionNode(wrapper) {
  await validNode(wrapper)
  await fill(wrapper, { host_key_public: 'ssh-ed25519 dGVzdC1ob3N0LWtleQ==' }, 1)
  await auth(wrapper, 'password')
  await setSecrets(wrapper, 'test-only-password')
}
function deferred() {
  let resolve
  const promise = new Promise((done) => { resolve = done })
  return { promise, resolve }
}
beforeEach(() => {
  vi.resetAllMocks()
  clearSession()
  login()
  request.mockResolvedValue({ id: 9 })
})
afterEach(() => {
  wrappers.splice(0).forEach((wrapper) => wrapper.unmount())
  clearSession()
})

describe('NodeCreateDialog 凭据与节点契约', () => {
  it('默认不提交凭据，携带集群及采集默认值，成功关闭并发出节点事件', async () => {
    const wrapper = render()
    await validNode(wrapper)
    await click(wrapper, '仅保存资产')
    expect(request).toHaveBeenCalledTimes(1)
    expect(request.mock.calls[0][0]).toMatchObject({ url: '/nodes', method: 'post', data: { cluster_id: 7, hostname: 'node-7', ip: '192.0.2.7', ssh_user: 'cloud', ssh_port: 22, monitor_enabled: true, collect_interval_sec: 300 } })
    expect(request.mock.calls[0][0].data).not.toHaveProperty('credential')
    expect(wrapper.emitted('created')).toEqual([[{ id: 9 }]])
    expect(wrapper.emitted('update:modelValue')).toEqual([[false]])
    expect(wrapper.text()).toContain('仅保存资产不会连接机器')
  })
  it.each(['password', 'key'])('%s 凭据原样提交，私钥口令可选，成功清除秘密', async (type) => {
    const wrapper = render()
    await validNode(wrapper)
    await auth(wrapper, type)
    await setSecrets(wrapper, '  test-only-secret\n', type === 'key' ? ' test-passphrase ' : undefined)
    await click(wrapper, '仅保存资产')
    expect(request.mock.calls[0][0].data.credential).toEqual({ auth_type: type, secret: '  test-only-secret\n', ...(type === 'key' ? { passphrase: ' test-passphrase ' } : {}) })
    expect(credentials(wrapper).every((item) => item.props('modelValue') === '')).toBe(true)
    expect(JSON.stringify(wrapper.emitted())).not.toContain('test-only-secret')
  })
  it('私钥未填口令不提交 passphrase', async () => {
    const wrapper = render()
    await validNode(wrapper)
    await auth(wrapper, 'key')
    await setSecrets(wrapper, 'test-only-key')
    await click(wrapper, '仅保存资产')
    expect(request.mock.calls[0][0].data.credential).toEqual({ auth_type: 'key', secret: 'test-only-key' })
  })
  it.each(['password', 'key'])('%s 空白凭据阻止请求', async (type) => {
    const wrapper = render()
    await validNode(wrapper)
    await auth(wrapper, type)
    await setSecrets(wrapper, '   ')
    await click(wrapper, '仅保存资产')
    expect(request).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('请填写 SSH 凭据')
  })
  it('切换认证和关闭重开均清除秘密，重开恢复表单', async () => {
    const wrapper = render()
    await validNode(wrapper)
    await auth(wrapper, 'key')
    await setSecrets(wrapper, 'test-only-key', 'test-passphrase')
    await auth(wrapper, 'password')
    expect(credentials(wrapper)[0].props('modelValue')).toBe('')
    await setSecrets(wrapper, 'test-password')
    await wrapper.setProps({ modelValue: false })
    expect(credentials(wrapper)[0].props('modelValue')).toBe('')
    await wrapper.setProps({ modelValue: true, initialClusterId: 8 })
    expect(credentials(wrapper)).toHaveLength(0)
    expect(wrapper.findComponent(ContractFields).props('modelValue').hostname).toBeNull()
    expect(wrapper.findComponent({ name: 'ElSelect' }).props('modelValue')).toBe(8)
  })
})

describe('NodeCreateDialog 集群和错误处理', () => {
  it.each([null, 0, -1, 1.5])('无效集群 %s 阻止提交', async (initialClusterId) => {
    const wrapper = render({ initialClusterId })
    await validNode(wrapper)
    await click(wrapper, '仅保存资产')
    expect(request).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('请选择所属集群')
  })
  it('空集群显示空态，创建集群后自动选中、通知父级并用于节点创建', async () => {
    request.mockResolvedValueOnce(cluster).mockResolvedValueOnce({ id: 9 })
    const wrapper = render({ clusters: [], initialClusterId: null })
    expect(wrapper.text()).toContain('暂无集群，请先创建集群')
    await click(wrapper, '新建集群')
    await fill(wrapper, { cluster_code: 'prod-7', name: '生产集群' })
    await click(wrapper, '保存集群')
    expect(request.mock.calls[0][0]).toMatchObject({ url: '/clusters', method: 'post', data: { cluster_code: 'prod-7', name: '生产集群', env: 'test' } })
    expect(wrapper.emitted('cluster-created')).toEqual([[cluster]])
    expect(wrapper.findComponent({ name: 'ElSelect' }).props('modelValue')).toBe(7)
    await wrapper.setProps({ clusters: [cluster] })
    expect(wrapper.findAllComponents({ name: 'ElOption' }).filter((item) => item.props('value') === 7)).toHaveLength(1)
    await validNode(wrapper)
    await click(wrapper, '仅保存资产')
    expect(request.mock.calls[1][0].data.cluster_id).toBe(7)
  })
  it('节点必填校验不发送请求', async () => {
    const wrapper = render()
    await click(wrapper, '仅保存资产')
    expect(wrapper.text()).toContain('请填写主机名')
    expect(request).not.toHaveBeenCalled()
  })
  it('节点接口校验错误保留表单并可重试，不发送成功事件', async () => {
    request.mockRejectedValueOnce({ response: { data: { detail: [{ loc: ['body', 'ip'], msg: 'IP 地址无效' }] } } })
    const wrapper = render()
    await validNode(wrapper)
    await click(wrapper, '仅保存资产')
    expect(wrapper.text()).toContain('body.ip: IP 地址无效')
    expect(wrapper.emitted('created')).toBeUndefined()
    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
    expect(wrapper.findComponent(ContractFields).props('modelValue').hostname).toBe('node-7')
    expect(button(wrapper, '仅保存资产').props('disabled')).toBe(false)
    await click(wrapper, '仅保存资产')
    expect(request).toHaveBeenCalledTimes(2)
    expect(wrapper.emitted('created')).toHaveLength(1)
  })
  it('集群必填及接口冲突显示独立错误，失败后可重试', async () => {
    const wrapper = render()
    await click(wrapper, '新建集群')
    await click(wrapper, '保存集群')
    expect(request).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('请填写集群编码')
    await fill(wrapper, { cluster_code: 'prod-7', name: '生产集群' })
    request.mockRejectedValueOnce({ response: { data: { detail: '集群编码已存在' } } }).mockResolvedValueOnce(cluster)
    await click(wrapper, '保存集群')
    expect(wrapper.text()).toContain('集群编码已存在')
    expect(wrapper.emitted('cluster-created')).toBeUndefined()
    expect(button(wrapper, '保存集群').props('disabled')).toBe(false)
    await click(wrapper, '保存集群')
    expect(wrapper.emitted('cluster-created')).toEqual([[cluster]])
  })
})

describe('NodeCreateDialog 保存并测试连接', () => {
  it('未录入 SSH 凭据时不创建资产并明确提示', async () => {
    const wrapper = render()
    await validNode(wrapper)
    await click(wrapper, '保存并测试连接')
    expect(request).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('连接测试需要先录入 SSH 密码或私钥')
  })

  it('粘贴整行公钥时自动识别算法并拆分提交', async () => {
    request.mockResolvedValueOnce({ id: 9 })
    const wrapper = render()
    await validNode(wrapper)
    await fill(wrapper, { host_key_public: 'ssh-ed25519 dGVzdC1ob3N0LWtleQ== root@host' }, 1)
    await click(wrapper, '仅保存资产')
    const payload = request.mock.calls[0][0].data
    expect(payload.host_key_algorithm).toBe('ssh-ed25519')
    expect(payload.host_key_public).toBe('dGVzdC1ob3N0LWtleQ==')
    expect(payload.host_key_public).not.toContain('root@host')
  })

  it('公钥格式不完整时阻止提交并提示', async () => {
    const wrapper = render()
    await validNode(wrapper)
    await fill(wrapper, { host_key_public: 'dGVzdC1ob3N0LWtleQ==' }, 1)
    await click(wrapper, '仅保存资产')
    expect(request).not.toHaveBeenCalled()
    expect(wrapper.text()).toContain('请粘贴完整的公钥行')
  })

  it('只填密码且不填主机公钥时，测试通过后自动写入主机公钥并保存', async () => {
    request.mockResolvedValueOnce({
      success: true,
      duration_ms: 25,
      message: 'SSH连接成功，主机公钥校验通过',
      host_key_algorithm: 'ssh-ed25519',
      host_key_public: 'ZGlzY292ZXJlZC1rZXk=',
      host_key_fingerprint: 'SHA256:discovered',
    }).mockResolvedValueOnce({ id: 9 })
    const wrapper = render()
    await validNode(wrapper)
    await auth(wrapper, 'password')
    await setSecrets(wrapper, 'test-only-password')
    await click(wrapper, '保存并测试连接')
    expect(request.mock.calls.map((call) => call[0].url)).toEqual(['/nodes/test-connection', '/nodes'])
    const probeData = request.mock.calls[0][0].data
    expect(probeData).not.toHaveProperty('host_key_algorithm')
    expect(probeData).not.toHaveProperty('host_key_public')
    expect(request.mock.calls[1][0].data).toMatchObject({
      host_key_algorithm: 'ssh-ed25519',
      host_key_public: 'ZGlzY292ZXJlZC1rZXk=',
      host_key_fingerprint: 'SHA256:discovered',
    })
    expect(wrapper.emitted('created')).toEqual([[{ id: 9, connection_tested: true }]])
    expect(wrapper.emitted('update:modelValue')).toEqual([[false]])
  })

  it('预检成功但未返回主机公钥时阻止保存节点', async () => {
    request.mockResolvedValueOnce({ success: true, duration_ms: 20, message: 'SSH连接成功，主机公钥校验通过' })
    const wrapper = render()
    await validNode(wrapper)
    await auth(wrapper, 'password')
    await setSecrets(wrapper, 'test-only-password')
    await click(wrapper, '保存并测试连接')
    expect(request).toHaveBeenCalledTimes(1)
    expect(request.mock.calls[0][0].url).toBe('/nodes/test-connection')
    expect(wrapper.emitted('created')).toBeUndefined()
    expect(wrapper.text()).toContain('连接测试未返回主机公钥，无法保存节点')
  })

  it('先执行真实连接预检，测试通过后再保存节点并关闭弹窗', async () => {
    request.mockResolvedValueOnce({ success: true, duration_ms: 25, message: 'SSH连接成功，主机公钥校验通过' }).mockResolvedValueOnce({ id: 9 })
    const wrapper = render()
    await validConnectionNode(wrapper)
    await click(wrapper, '保存并测试连接')
    expect(request.mock.calls.map((call) => call[0].url)).toEqual(['/nodes/test-connection', '/nodes'])
    expect(request.mock.calls[0][0]).toMatchObject({ method: 'post', data: { ip: '192.0.2.7', ssh_user: 'cloud', ssh_port: 22, host_key_algorithm: 'ssh-ed25519', host_key_public: 'dGVzdC1ob3N0LWtleQ==', credential: { auth_type: 'password', secret: 'test-only-password' } } })
    expect(request.mock.calls[1][0].data.cluster_id).toBe(7)
    expect(wrapper.emitted('created')).toEqual([[{ id: 9, connection_tested: true }]])
    expect(wrapper.emitted('update:modelValue')).toEqual([[false]])
    expect(wrapper.text()).toContain('SSH 连接测试通过，机器已保存')
  })

  it('测试失败不保存节点，保留表单并允许重试', async () => {
    request.mockResolvedValueOnce({ success: false, duration_ms: 30, message: '主机公钥不匹配' })
      .mockResolvedValueOnce({ success: true, duration_ms: 20, message: 'SSH连接成功，主机公钥校验通过' })
      .mockResolvedValueOnce({ id: 9 })
    const wrapper = render()
    await validConnectionNode(wrapper)
    await click(wrapper, '保存并测试连接')
    expect(request).toHaveBeenCalledTimes(1)
    expect(request.mock.calls[0][0].url).toBe('/nodes/test-connection')
    expect(wrapper.emitted('created')).toBeUndefined()
    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
    expect(wrapper.text()).toContain('SSH 连接测试未通过，机器尚未保存')
    expect(wrapper.text()).toContain('主机公钥不匹配')
    expect(wrapper.findComponent(ContractFields).props('modelValue').hostname).toBe('node-7')
    await click(wrapper, '保存并测试连接')
    expect(request).toHaveBeenCalledTimes(3)
    expect(request.mock.calls.map((call) => call[0].url)).toEqual(['/nodes/test-connection', '/nodes/test-connection', '/nodes'])
    expect(wrapper.emitted('created')).toEqual([[{ id: 9, connection_tested: true }]])
  })

  it('连接预检接口报错时不保存节点并显示错误', async () => {
    request.mockRejectedValueOnce(new Error('连接测试服务不可用'))
    const wrapper = render()
    await validConnectionNode(wrapper)
    await click(wrapper, '保存并测试连接')
    expect(request).toHaveBeenCalledTimes(1)
    expect(request.mock.calls[0][0].url).toBe('/nodes/test-connection')
    expect(wrapper.emitted('created')).toBeUndefined()
    expect(wrapper.text()).toContain('连接测试服务不可用')
    expect(button(wrapper, '保存并测试连接').props('loading')).toBe(false)
  })
})

describe('NodeCreateDialog 权限和防重', () => {
  it.each(['viewer', 'operator', 'admin'])('%s 权限在界面和提交入口均生效', async (role) => {
    login(role)
    const wrapper = render()
    await validNode(wrapper)
    expect(button(wrapper, '仅保存资产').props('disabled')).toBe(role === 'viewer')
    await click(wrapper, '仅保存资产')
    expect(request).toHaveBeenCalledTimes(role === 'viewer' ? 0 : 1)
  })
  it('打开后权限撤销阻止节点和集群提交', async () => {
    const wrapper = render()
    await click(wrapper, '新建集群')
    await fill(wrapper, { cluster_code: 'prod-7', name: '生产集群' })
    await fill(wrapper, { hostname: 'node-7', ip: '192.0.2.7' }, 1)
    login('viewer')
    await flushPromises()
    expect(wrapper.findAllComponents(ContractFields).every((item) => item.props('disabled'))).toBe(true)
    await click(wrapper, '保存集群')
    await click(wrapper, '仅保存资产')
    expect(request).not.toHaveBeenCalled()
  })
  it.each(['node', 'cluster'])('%s 请求进行中阻止重复及交叉提交、取消，完成后恢复', async (kind) => {
    const pending = deferred()
    request.mockReturnValueOnce(pending.promise)
    const wrapper = render()
    await click(wrapper, '新建集群')
    await fill(wrapper, { cluster_code: 'prod-7', name: '生产集群' })
    await fill(wrapper, { hostname: 'node-7', ip: '192.0.2.7' }, 1)
    const submit = kind === 'node' ? '仅保存资产' : '保存集群'
    await click(wrapper, submit)
    expect(button(wrapper, submit).props('loading')).toBe(true)
    expect(button(wrapper, '取消').props('disabled')).toBe(true)
    await click(wrapper, '仅保存资产')
    await click(wrapper, '保存集群')
    await click(wrapper, '取消')
    expect(request).toHaveBeenCalledTimes(1)
    expect(wrapper.emitted('update:modelValue')).toBeUndefined()
    pending.resolve(kind === 'cluster' ? cluster : { id: 9 })
    await flushPromises()
    expect(button(wrapper, '取消').props('disabled')).toBe(false)
    expect(button(wrapper, '仅保存资产').props('loading')).toBe(false)
  })
})
