<template>
  <el-dialog :model-value="modelValue" :title="title" width="760px" :close-on-click-modal="false" :close-on-press-escape="!busy" :show-close="!busy" :before-close="close" @open="handleOpen" @closed="clearSecrets">
    <template v-if="node">
      <p>{{ node.hostname }} · {{ node.ip }} · SSH 用户：{{ node.ssh_user }}（不可编辑）</p>
      <el-alert v-if="error" :title="error" type="error" :closable="false" />
      <template v-if="action === 'edit'">
        <el-form label-position="top">
          <el-form-item label="所属集群" required>
            <el-select v-model="form.cluster_id" :disabled="disabled" filterable>
              <el-option v-for="cluster in clusterOptions" :key="cluster.id" :label="cluster.name" :value="cluster.id" />
            </el-select>
          </el-form-item>
        </el-form>
        <ContractFields v-model="form" :fields="fields" :disabled="disabled" />
      </template>
      <el-form v-else-if="action === 'credential'" label-position="top">
        <el-alert title="仅替换平台保存的 SSH 凭据，不修改远端账号密码，也不验证连通性。" type="info" :closable="false" />
        <el-form-item label="认证方式">
          <el-select v-model="authType" :disabled="disabled" @change="clearSecrets">
            <el-option label="密码" value="password" />
            <el-option label="私钥" value="key" />
          </el-select>
        </el-form-item>
        <el-form-item :label="authType === 'key' ? 'SSH 私钥内容' : 'SSH 密码'" required>
          <el-input v-model="secret" :type="authType === 'key' ? 'textarea' : 'password'" :show-password="authType === 'password'" :rows="5" :maxlength="65536" :disabled="disabled" autocomplete="new-password" />
        </el-form-item>
        <el-form-item v-if="authType === 'key'" label="私钥口令（可选）">
          <el-input v-model="passphrase" type="password" show-password :maxlength="4096" :disabled="disabled" autocomplete="new-password" />
        </el-form-item>
      </el-form>
      <el-alert v-else-if="action === 'delete'" title="确认删除该节点？此操作不可撤销，请核对节点身份。" type="warning" :closable="false" />
      <template v-else-if="action === 'collect'">
        <el-alert type="info" show-icon :closable="false" title="手动采集提交后将在后台执行，期间可继续操作页面；请确认本次采集范围与命令。" />
        <div v-loading="previewLoading" class="collect-preview">
          <el-alert v-if="previewError" :title="previewError" type="error" show-icon :closable="false" />
          <template v-else-if="collectPreview">
            <div class="preview-meta">
              <span>采集模板：{{ collectPreview.policy_name }}（{{ collectPreview.policy_scope_label || '按作用域匹配' }}，{{ collectPreview.policy_version ? `版本 ${collectPreview.policy_version}` : '内置默认' }}）</span>
              <span>单命令超时：{{ collectPreview.timeout_sec }} 秒</span>
              <span>失败重试：{{ collectPreview.retry_times }} 次</span>
              <span>启用项：{{ collectPreview.enabled_count }} / {{ collectPreview.total_count }}</span>
            </div>
            <el-alert v-if="collectPreview.manual_allowed === false || (collectPreview.manual_allowed === undefined && (!collectPreview.cluster_enabled || !collectPreview.policy_enabled))" type="warning" show-icon :closable="false" title="所属集群或采集模板已停用，无法执行采集，请先在“采集模板”中启用。" />
            <el-alert v-else-if="!collectPreview.monitor_enabled" type="info" show-icon :closable="false" title="节点定时采集已关闭，不影响本次手动采集。" />
            <el-alert v-if="collectPreview.enabled_count === 0" type="warning" show-icon :closable="false" title="当前模板未启用任何采集项，本次采集不会产生数据。" />
            <el-table :data="collectPreview.items" border stripe size="small" max-height="300">
              <el-table-column label="状态" width="78" align="center">
                <template #default="{ row }">
                  <el-tag :type="row.enabled ? 'success' : 'info'" effect="plain" size="small">
                    {{ row.enabled ? '启用' : '停用' }}
                  </el-tag>
                </template>
              </el-table-column>
              <el-table-column label="采集项" min-width="150">
                <template #default="{ row }">
                  <div class="preview-item-label">{{ row.label }}</div>
                  <div class="preview-item-desc">{{ row.description }}</div>
                </template>
              </el-table-column>
              <el-table-column label="采集命令" min-width="250" show-overflow-tooltip>
                <template #default="{ row }"><code class="preview-command">{{ row.command_text }}</code></template>
              </el-table-column>
            </el-table>
          </template>
        </div>
      </template>
      <el-alert v-else :title="action === 'test' ? '使用已保存的凭据与可信主机公钥执行真实 SSH 连接测试。' : '立即执行一次真实采集；失败或部分失败不会显示为成功。'" type="info" :closable="false" />
      <el-alert v-if="result" class="action-result" :title="result.message" :type="result.type" :closable="false" />
    </template>
    <el-empty v-else description="未选择节点" />
    <template #footer>
      <el-button :disabled="busy" @click="close">取消</el-button>
      <el-button :type="action === 'delete' ? 'danger' : 'primary'" :loading="busy" :disabled="disabled || !node || collectBlocked" @click="submit">{{ title }}</el-button>
    </template>
  </el-dialog>
</template>
<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import ContractFields from '../ContractFields.vue'
import { useUserStore } from '../../stores/user.js'
import { errorText, formValues, payloadFor, splitHostKey } from '../../utils/contracts.js'
import { updateNode, deleteNode, rotateNodeCredential, testNodeConnection } from '../../api/node-actions.js'
import { getCollectPreview } from '../../api/ops.js'

const props = defineProps({ modelValue: Boolean, node: { type: Object, default: null }, action: { type: String, default: 'edit' }, clusters: { type: Array, default: () => [] } })
const emit = defineEmits(['update:modelValue', 'changed', 'collect-request'])
const store = useUserStore()
const titles = { edit: '保存编辑', delete: '确认删除', credential: '轮换凭据', test: '连接测试', collect: '手动采集' }
const title = computed(() => titles[props.action] || '节点操作')
const field = (key, label, type = 'text', options = {}) => ({ key, label, type, ...options })
const fields = [
  field('hostname', '主机名', 'text', { required: true, max: 128 }),
  field('ip', 'IP 地址（IPv4 / IPv6）', 'text', { required: true }),
  field('ssh_port', 'SSH 端口', 'number', { required: true, min: 1, max: 65535 }),
  field('monitor_enabled', '开启定时采集', 'boolean'),
  field('collect_interval_sec', '采集周期（秒）', 'number', { required: true, min: 60, max: 3600 }),
  field('node_role', '节点角色', 'text', { max: 32 }),
  field('room', '机房', 'text', { max: 64 }),
  field('rack', '机架', 'text', { max: 64 }),
  field('tags', '标签（逗号分隔）', 'text', { max: 255 }),
  field('host_key_public', '可信主机公钥（粘贴完整一行）', 'textarea', { max: 16384 }),
]
const form = ref({})
const busy = ref(false)
const error = ref('')
const result = ref(null)
const collectPreview = ref(null)
const previewLoading = ref(false)
const previewError = ref('')
const authType = ref('password')
const secret = ref('')
const passphrase = ref('')
const disabled = computed(() => busy.value || !store.canOperate)
const collectBlocked = computed(() => {
  if (props.action !== 'collect' || !collectPreview.value) return false
  const preview = collectPreview.value
  if (typeof preview.manual_allowed === 'boolean') return !preview.manual_allowed
  return !preview.cluster_enabled || !preview.policy_enabled || preview.enabled_count === 0
})
const clusterOptions = computed(() => props.clusters.some((item) => item.id === props.node?.cluster_id) ? props.clusters : [...props.clusters, ...(props.node ? [{ id: props.node.cluster_id, name: `集群 #${props.node.cluster_id}` }] : [])])
let generation = 0
let alive = true
function clearSecrets() { secret.value = ''; passphrase.value = '' }
function close() {
  if (busy.value) return
  clearSecrets()
  emit('update:modelValue', false)
}
async function loadCollectPreview(nodeId, current) {
  collectPreview.value = null
  previewError.value = ''
  previewLoading.value = true
  try {
    const data = await getCollectPreview(nodeId)
    if (current !== generation || !alive) return
    collectPreview.value = data
  } catch (reason) {
    if (current !== generation || !alive) return
    previewError.value = errorText(reason)
  } finally {
    if (current === generation && alive) previewLoading.value = false
  }
}
watch([() => props.modelValue, () => props.node?.id, () => props.action], () => {
  generation += 1
  clearSecrets()
  error.value = ''; result.value = null; authType.value = 'password'
  collectPreview.value = null
  previewError.value = ''
  previewLoading.value = false
  form.value = { ...formValues(fields, props.node || {}), cluster_id: props.node?.cluster_id }
  if (props.node?.host_key_algorithm && props.node?.host_key_public) {
    form.value.host_key_public = `${props.node.host_key_algorithm} ${props.node.host_key_public}`
  }
}, { immediate: true })
function handleOpen() {
  if (props.action === 'collect' && Number.isSafeInteger(props.node?.id)) {
    void loadCollectPreview(props.node.id, generation)
  }
}
watch(() => store.canOperate, (allowed) => { if (!allowed) clearSecrets() })
onBeforeUnmount(() => { alive = false; generation += 1; clearSecrets() })
async function submit() {
  if (disabled.value || !props.modelValue || !Number.isSafeInteger(props.node?.id) || props.node.id < 1) return
  const id = props.node.id
  const action = props.action
  const current = generation
  error.value = ''; result.value = null
  if (action === 'collect') {
    if (collectBlocked.value) return
    clearSecrets()
    emit('collect-request', { id, node: { ...props.node } })
    emit('update:modelValue', false)
    return
  }
  let credential
  try {
    let data
    if (action === 'edit') {
      if (!Number.isSafeInteger(form.value.cluster_id) || form.value.cluster_id < 1) throw new Error('请选择所属集群')
      data = { ...payloadFor(fields, form.value), cluster_id: form.value.cluster_id }
      const hostKeyLine = String(form.value.host_key_public || '').trim()
      if (hostKeyLine) {
        const hostKey = splitHostKey(hostKeyLine)
        data.host_key_algorithm = hostKey.algorithm
        data.host_key_public = hostKey.publicKey
        data.host_key_fingerprint = null
      } else {
        delete data.host_key_public
      }
    } else if (action === 'credential') {
      if (!['password', 'key'].includes(authType.value) || !secret.value.trim()) throw new Error('请填写 SSH 凭据')
      if (secret.value.length > 65536 || passphrase.value.length > 4096) throw new Error('SSH 凭据超出长度限制')
      credential = { auth_type: authType.value, secret: secret.value }
      if (authType.value === 'key' && passphrase.value) credential.passphrase = passphrase.value
    }
    const handlers = { edit: () => updateNode(id, data), delete: () => deleteNode(id), credential: () => rotateNodeCredential(id, credential), test: () => testNodeConnection(id) }
    if (!handlers[action]) return
    busy.value = true
    const response = await handlers[action]()
    if (!alive || current !== generation) return
    if (action === 'test') {
      if (typeof response?.success !== 'boolean' || !Number.isFinite(response.duration_ms) || response.duration_ms < 0 || typeof response.message !== 'string') throw new Error('连接测试响应格式无效')
      result.value = { type: response.success ? 'success' : 'error', message: `${response.success ? '连接成功' : '连接失败'} · ${response.duration_ms} ms · ${response.message}` }
    } else {
      clearSecrets()
      emit('update:modelValue', false)
      emit('changed', { action, id })
    }
  } catch (reason) {
    if (alive && current === generation) error.value = action === 'credential' ? '凭据轮换失败，请检查认证信息、权限及服务状态后重试。' : errorText(reason)
  } finally {
    if (credential) { credential.secret = ''; delete credential.passphrase }
    clearSecrets()
    busy.value = false
  }
}
</script>

<style scoped>
.action-result { margin-top: 16px; }

.collect-preview {
  margin-top: 12px;
  min-height: 120px;
}

.preview-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  margin-bottom: 10px;
  color: #4e5969;
  font-size: 12px;
}

.preview-item-label {
  color: #1d2129;
  font-weight: 500;
}

.preview-item-desc {
  margin-top: 2px;
  color: #86909c;
  font-size: 12px;
}

.preview-command {
  color: #4e5969;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
}
</style>
