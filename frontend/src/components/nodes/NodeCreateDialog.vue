<template>
  <el-dialog :model-value="modelValue" title="新增机器" width="840px" top="5vh" class="node-create-dialog" :close-on-click-modal="false" :close-on-press-escape="!busy" :show-close="!busy" :before-close="close" @closed="clearSecrets">
    <div class="dialog-summary">
      <div class="summary-title">录入资产，并选择是否立即验证</div>
      <div class="summary-description">仅保存资产不会连接机器；保存并测试连接会先执行真实 SSH 验证，测试通过后才保存资产。可信主机公钥可留空，首次连接时自动获取并记录。</div>
    </div>

    <section class="form-section">
      <div class="section-header">
        <span class="section-index">1</span>
        <div>
          <h3>基本信息</h3>
          <p>确定机器的归属和 SSH 连接地址。</p>
        </div>
      </div>
      <div class="cluster-row">
        <el-form label-position="top" class="cluster-select-form">
          <el-form-item label="所属集群" required>
            <el-select v-model="clusterId" :disabled="disabled" filterable placeholder="请选择集群">
              <el-option v-for="cluster in clusterOptions" :key="cluster.id" :label="`${cluster.name}（${cluster.cluster_code}）`" :value="cluster.id" />
            </el-select>
          </el-form-item>
        </el-form>
        <el-button class="cluster-create-button" :disabled="disabled" @click="showCluster = !showCluster">{{ showCluster ? '收起集群录入' : '新建集群' }}</el-button>
      </div>
      <el-empty v-if="!clusterOptions.length" description="暂无集群，请先创建集群" :image-size="56" />
      <section v-if="showCluster" class="cluster-create-panel">
        <ContractFields v-model="clusterForm" :fields="clusterFields" :columns="2" :disabled="disabled" />
        <el-alert v-if="clusterError" :title="clusterError" type="error" :closable="false" />
        <el-button :loading="clusterBusy" :disabled="disabled" @click="saveCluster">保存集群</el-button>
      </section>
      <ContractFields v-model="form" :fields="basicFields" :columns="2" :disabled="disabled" />
    </section>

    <section class="form-section">
      <div class="section-header">
        <span class="section-index">2</span>
        <div>
          <h3>登录与机器身份验证</h3>
          <p>登录凭据和可信主机公钥用途不同，分别填写。</p>
        </div>
      </div>
      <el-form label-position="top" class="credential-grid">
        <el-form-item label="SSH 认证方式">
          <el-select v-model="authType" :disabled="disabled" @change="clearSecrets">
            <el-option label="暂不录入凭据" value="none" />
            <el-option label="密码" value="password" />
            <el-option label="私钥" value="key" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="authType === 'password'" label="SSH 密码" required>
          <el-input v-model="secret" type="password" show-password :maxlength="65536" :disabled="disabled" autocomplete="new-password" />
        </el-form-item>
        <div v-if="authType === 'none'" class="credential-note">仅保存资产可暂不填写；连接测试必须录入凭据。</div>
        <el-form-item v-if="authType === 'key'" label="SSH 私钥内容" required class="field-full">
          <el-input v-model="secret" type="textarea" :rows="4" :maxlength="65536" :disabled="disabled" autocomplete="new-password" />
        </el-form-item>
        <el-form-item v-if="authType === 'key'" label="私钥口令（可选）">
          <el-input v-model="passphrase" type="password" show-password :maxlength="4096" :disabled="disabled" autocomplete="new-password" />
        </el-form-item>
      </el-form>
      <div class="subsection-title">
        <span>可信主机公钥（可选）</span>
        <span class="subsection-hint">可留空，首次连接自动获取并记录；也可粘贴整行固定校验</span>
      </div>
      <ContractFields v-model="form" :fields="securityFields" :columns="2" :disabled="disabled" />
      <div class="fingerprint-row">
        <span class="fingerprint-label">主机指纹</span>
        <span class="fingerprint-value">{{ hostKeyFingerprint || '粘贴公钥后自动生成' }}</span>
      </div>
      <div class="fingerprint-tip">获取方式：在目标机执行 cat /etc/ssh/ssh_host_ed25519_key.pub，或运行 ssh-keyscan -t ed25519 目标IP</div>
    </section>

    <section class="form-section advanced-section" :class="{ expanded: showAdvanced }">
      <button type="button" class="advanced-header" :disabled="disabled" @click="showAdvanced = !showAdvanced">
        <span class="section-index">3</span>
        <span class="advanced-heading">
          <strong>更多设置</strong>
          <small>采集周期、机房、机架、角色和标签，均为可选</small>
        </span>
        <span class="advanced-action">{{ showAdvanced ? '收起' : '展开' }}</span>
      </button>
      <div v-if="showAdvanced" class="advanced-body">
        <ContractFields v-model="form" :fields="advancedFields" :columns="2" :disabled="disabled" />
      </div>
    </section>

    <template #footer>
      <div class="dialog-footer-wrap">
        <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" class="footer-alert" />
        <el-alert
          v-if="testResult"
          :title="testResult.success ? 'SSH 连接测试通过，机器已保存' : 'SSH 连接测试未通过，机器尚未保存'"
          :description="testResult.success ? testResult.message : `${testResult.message}。请检查 SSH 凭据、可信主机公钥与网络连通性后重试。`"
          :type="testResult.success ? 'success' : 'error'"
          :closable="false"
          show-icon
          class="footer-alert"
        />
        <div class="dialog-footer">
          <span class="footer-hint">带 * 为必填；连接测试需填写 SSH 密码或私钥之一，可信主机公钥可留空自动获取</span>
          <div class="footer-actions">
            <el-button :disabled="busy" @click="close">取消</el-button>
            <el-button :loading="saving && saveMode === 'asset'" :disabled="disabled || !clusterId" @click="save(false)">仅保存资产</el-button>
            <el-button type="primary" :loading="saving && saveMode === 'test'" :disabled="disabled || !clusterId" @click="save(true)">保存并测试连接</el-button>
          </div>
        </div>
      </div>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import ContractFields from '../ContractFields.vue'
import { useUserStore } from '../../stores/user.js'
import request from '../../utils/request.js'
import { testNodeConnectionCandidate } from '../../api/node-actions.js'
import { errorText, formValues, payloadFor, splitHostKey, hostKeyFingerprint as computeFingerprint, ENV_OPTIONS } from '../../utils/contracts.js'

const props = defineProps({ modelValue: Boolean, clusters: { type: Array, default: () => [] }, initialClusterId: { type: Number, default: null } })
const emit = defineEmits(['update:modelValue', 'created', 'cluster-created'])
const store = useUserStore()
const field = (key, label, type = 'text', options = {}) => ({ key, label, type, ...options })
const clusterFields = [
  field('cluster_code', '集群编码', 'text', { required: true, max: 32 }),
  field('name', '集群名称', 'text', { required: true, max: 64 }),
  field('env', '环境', 'select', { required: true, options: ENV_OPTIONS }),
  field('region', '区域', 'text', { max: 64 }),
  field('owner', '负责人', 'text', { max: 64 }),
  field('description', '描述', 'text', { max: 255 }),
]
const basicFields = [
  field('hostname', '主机名', 'text', { required: true, max: 128 }),
  field('ip', 'IP 地址（IPv4 / IPv6）', 'text', { required: true }),
  field('ssh_user', 'SSH 用户', 'select', { required: true, options: ['root', 'cloud'] }),
  field('ssh_port', 'SSH 端口', 'number', { required: true, min: 1, max: 65535 }),
]
const securityFields = [
  field('host_key_public', '可信主机公钥（可选，粘贴完整一行）', 'textarea', { max: 16384, full: true }),
]
const advancedFields = [
  field('monitor_enabled', '开启定时采集', 'boolean'),
  field('collect_interval_sec', '采集周期（秒）', 'number', { required: true, min: 60, max: 3600 }),
  field('node_role', '节点角色', 'text', { max: 32 }),
  field('room', '机房', 'text', { max: 64 }),
  field('rack', '机架', 'text', { max: 64 }),
  field('tags', '标签（逗号分隔）', 'text', { max: 255 }),
]
const nodeFields = [...basicFields, ...securityFields, ...advancedFields]
const form = ref({})
const clusterForm = ref({})
const clusterId = ref(null)
const addedClusters = ref([])
const clusterOptions = computed(() => [...new Map([...props.clusters, ...addedClusters.value].map((item) => [item.id, item])).values()])
const showCluster = ref(false)
const showAdvanced = ref(false)
const saving = ref(false)
const saveMode = ref('asset')
const clusterBusy = ref(false)
const error = ref('')
const clusterError = ref('')
const testResult = ref(null)
const authType = ref('none')
const secret = ref('')
const passphrase = ref('')
const hostKeyFingerprint = ref('')
const busy = computed(() => saving.value || clusterBusy.value)
const disabled = computed(() => busy.value || !store.canOperate)
function clearSecrets() { secret.value = ''; passphrase.value = '' }
watch(() => form.value.host_key_public, async (line) => {
  hostKeyFingerprint.value = ''
  const text = String(line || '').trim()
  if (!text) return
  try {
    const { publicKey } = splitHostKey(text)
    hostKeyFingerprint.value = await computeFingerprint(publicKey)
  } catch {
    hostKeyFingerprint.value = ''
  }
})
function close() { if (!busy.value) emit('update:modelValue', false) }
watch(() => props.modelValue, (open) => {
  if (!open) { clearSecrets(); return }
  form.value = formValues(nodeFields, { ssh_user: 'cloud', ssh_port: 22, monitor_enabled: true, collect_interval_sec: 300 })
  clusterForm.value = formValues(clusterFields, { env: 'test' })
  clusterId.value = props.initialClusterId
  showCluster.value = false
  showAdvanced.value = false
  testResult.value = null
  error.value = ''; clusterError.value = ''; authType.value = 'none'; hostKeyFingerprint.value = ''; clearSecrets()
}, { immediate: true })
async function saveCluster() {
  if (disabled.value) return
  clusterError.value = ''
  try {
    const data = payloadFor(clusterFields, clusterForm.value)
    clusterBusy.value = true
    const cluster = await request({ url: '/clusters', method: 'post', data })
    addedClusters.value.push(cluster)
    clusterId.value = cluster.id
    showCluster.value = false
    emit('cluster-created', cluster)
  } catch (reason) { clusterError.value = errorText(reason) }
  finally { clusterBusy.value = false }
}
async function save(verify) {
  if (disabled.value) return
  error.value = ''
  testResult.value = null
  try {
    if (!Number.isInteger(clusterId.value) || clusterId.value < 1) throw new Error('请选择所属集群')
    if (verify && authType.value === 'none') throw new Error('连接测试需要先录入 SSH 密码或私钥')
    const hostKeyLine = String(form.value.host_key_public || '').trim()
    const data = { ...payloadFor(nodeFields, form.value), cluster_id: clusterId.value }
    if (hostKeyLine) {
      const hostKey = splitHostKey(hostKeyLine)
      data.host_key_algorithm = hostKey.algorithm
      data.host_key_public = hostKey.publicKey
      data.host_key_fingerprint = hostKeyFingerprint.value || null
    }
    if (authType.value !== 'none') {
      if (!secret.value.trim()) throw new Error('请填写 SSH 凭据')
      data.credential = { auth_type: authType.value, secret: secret.value }
      if (authType.value === 'key' && passphrase.value) data.credential.passphrase = passphrase.value
    }
    saveMode.value = verify ? 'test' : 'asset'
    saving.value = true
    if (verify) {
      const probePayload = {
        ip: data.ip,
        ssh_user: data.ssh_user,
        ssh_port: data.ssh_port,
        credential: data.credential,
      }
      if (hostKeyLine) {
        probePayload.host_key_algorithm = data.host_key_algorithm
        probePayload.host_key_public = data.host_key_public
      }
      const probe = await testNodeConnectionCandidate(probePayload)
      if (!probe || typeof probe.success !== 'boolean' || typeof probe.message !== 'string') throw new Error('连接测试响应格式无效')
      testResult.value = { success: probe.success, message: probe.message }
      if (!probe.success) return
      if (!hostKeyLine) {
        if (!probe.host_key_algorithm || !probe.host_key_public) throw new Error('连接测试未返回主机公钥，无法保存节点')
        data.host_key_algorithm = probe.host_key_algorithm
        data.host_key_public = probe.host_key_public
        data.host_key_fingerprint = probe.host_key_fingerprint || null
        form.value = { ...form.value, host_key_public: `${probe.host_key_algorithm} ${probe.host_key_public}` }
        hostKeyFingerprint.value = probe.host_key_fingerprint || ''
      }
    }
    const node = await request({ url: '/nodes', method: 'post', data })
    clearSecrets()
    emit('created', verify ? { ...node, connection_tested: true } : node)
    emit('update:modelValue', false)
  } catch (reason) { error.value = errorText(reason) }
  finally { saving.value = false }
}
</script>

<style>
.node-create-dialog {
  max-width: calc(100vw - 32px);
}

.node-create-dialog .el-dialog__header {
  margin-right: 0;
  padding: 18px 24px 15px;
  border-bottom: 1px solid #e5e6eb;
}

.node-create-dialog .el-dialog__body {
  padding: 18px 24px;
  background: #f5f7fa;
}

.node-create-dialog .el-dialog__footer {
  padding: 14px 24px;
  border-top: 1px solid #e5e6eb;
  background: #fff;
}

.node-create-dialog .contract-fields {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.node-create-dialog .el-form-item {
  margin-bottom: 16px;
}
</style>

<style scoped>
.dialog-summary {
  margin-bottom: 14px;
  padding: 12px 16px;
  border: 1px solid #d9e6ff;
  border-radius: 6px;
  background: #eef4ff;
}

.summary-title {
  color: #1d2129;
  font-size: 14px;
  font-weight: 600;
}

.summary-description {
  margin-top: 4px;
  color: #4e5969;
  font-size: 13px;
}

.dialog-footer-wrap {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.footer-alert {
  margin-bottom: 0;
}

.form-section {
  margin-bottom: 14px;
  padding: 18px 20px 4px;
  border: 1px solid #e5e6eb;
  border-radius: 8px;
  background: #fff;
}

.section-header {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  margin-bottom: 18px;
}

.section-index {
  display: inline-flex;
  flex: 0 0 24px;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background: #165dff;
  color: #fff;
  font-size: 13px;
  font-weight: 600;
}

.section-header h3 {
  margin: 1px 0 0;
  color: #1d2129;
  font-size: 15px;
  line-height: 22px;
}

.section-header p {
  margin: 2px 0 0;
  color: #86909c;
  font-size: 12px;
  line-height: 18px;
}

.cluster-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 16px;
  align-items: end;
}

.cluster-select-form :deep(.el-select) {
  width: 100%;
}

.cluster-create-button {
  margin-bottom: 18px;
}

.cluster-create-panel {
  margin-bottom: 18px;
  padding: 16px 16px 2px;
  border-radius: 6px;
  background: #f7f8fa;
}

.credential-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 0 20px;
}

.credential-grid :deep(.el-select) {
  width: 100%;
}

.credential-grid .field-full {
  grid-column: 1 / -1;
}

.credential-note {
  display: flex;
  align-items: center;
  min-height: 74px;
  margin-bottom: 18px;
  padding: 10px 12px;
  border: 1px dashed #c9cdd4;
  border-radius: 4px;
  color: #86909c;
  font-size: 12px;
  line-height: 18px;
}

.fingerprint-row {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: -4px 0 8px;
  font-size: 12px;
}

.fingerprint-label {
  color: #86909c;
  flex: 0 0 auto;
}

.fingerprint-value {
  color: #1d2129;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  word-break: break-all;
}

.fingerprint-tip {
  margin-bottom: 14px;
  color: #86909c;
  font-size: 12px;
  line-height: 18px;
}

.subsection-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 2px 0 14px;
  padding-top: 14px;
  border-top: 1px solid #f2f3f5;
  color: #4e5969;
  font-size: 13px;
  font-weight: 600;
}

.subsection-hint {
  color: #86909c;
  font-size: 12px;
  font-weight: 400;
}

.advanced-section {
  padding: 0;
}

.advanced-header {
  display: flex;
  align-items: center;
  width: 100%;
  padding: 15px 20px;
  border: 0;
  border-radius: 8px;
  background: transparent;
  text-align: left;
  cursor: pointer;
}

.advanced-header:disabled {
  cursor: not-allowed;
  opacity: 0.6;
}

.advanced-heading {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  margin-left: 10px;
}

.advanced-heading strong {
  color: #1d2129;
  font-size: 14px;
}

.advanced-heading small {
  color: #86909c;
  font-size: 12px;
}

.advanced-action {
  color: #165dff;
  font-size: 13px;
}

.advanced-body {
  padding: 18px 20px 4px;
  border-top: 1px solid #f2f3f5;
}

.dialog-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}

.footer-hint {
  color: #86909c;
  font-size: 12px;
  line-height: 18px;
}

.footer-actions {
  display: flex;
  flex-shrink: 0;
  gap: 10px;
}

.footer-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}

@media (max-width: 720px) {
  .cluster-row,
  .credential-grid {
    grid-template-columns: 1fr;
  }

  .credential-grid .field-full {
    grid-column: auto;
  }

  .cluster-create-button {
    margin-top: -8px;
  }

  .dialog-footer {
    align-items: flex-end;
    flex-direction: column;
  }

  .footer-actions {
    align-self: stretch;
    justify-content: flex-end;
  }
}
</style>
