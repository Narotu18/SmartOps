<template>
  <div class="ai-settings-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">模型配置</h2>
        <p class="page-subtitle">管理已接入的本地与供应商模型；API Key 由后端加密保存，不会回显到浏览器</p>
      </div>
      <div class="header-actions">
        <el-button :loading="loading" @click="loadAll">刷新</el-button>
        <el-button type="primary" :disabled="!store.canOperate" @click="openCreate">添加模型</el-button>
      </div>
    </div>

    <el-alert v-if="loadError" :title="loadError" type="error" show-icon :closable="false" class="page-alert" />

    <el-card shadow="never" class="main-card">
      <el-tabs v-model="activeTab">
        <el-tab-pane label="模型列表" name="models">
          <div class="list-toolbar">
            <div class="list-summary">
              已添加 <strong>{{ models.length }}</strong> 个模型
              <span v-if="defaultModel" class="summary-sep">·</span>
              <span v-if="defaultModel">默认模型：{{ modelOptionText(defaultModel) }}</span>
            </div>
            <el-button size="small" :loading="loading" @click="loadModels">刷新列表</el-button>
          </div>

          <el-empty v-if="!models.length && !loading" description="还没有任何模型，点击右上角“添加模型”开始配置" :image-size="70">
            <el-button type="primary" :disabled="!store.canOperate" @click="openCreate">添加模型</el-button>
          </el-empty>

          <div v-else v-loading="loading" class="model-grid">
            <div
              v-for="item in models"
              :key="item.id"
              class="model-card"
              :class="{ 'is-default': item.is_default }"
            >
              <div class="model-card-head">
                <div class="model-title-row">
                  <span class="model-name" :title="item.name">{{ item.name }}</span>
                  <el-tag v-if="item.is_default" type="success" effect="plain" size="small">默认</el-tag>
                  <el-tag v-if="item.mode === 'provider' && !item.has_api_key" type="warning" effect="plain" size="small">未配置密钥</el-tag>
                </div>
                <div class="model-card-actions">
                  <el-button
                    v-if="!item.is_default"
                    link
                    type="primary"
                    size="small"
                    :disabled="!store.canOperate || actingId === item.id"
                    @click="setDefaultModel(item)"
                  >设为默认</el-button>
                  <el-button link type="primary" size="small" :loading="testingId === item.id" :disabled="!store.canOperate" @click="testModelItem(item)">测试连接</el-button>
                  <el-button link type="primary" size="small" :disabled="!store.canOperate" @click="openEdit(item)">编辑</el-button>
                  <el-button link type="danger" size="small" :disabled="!store.canOperate || actingId === item.id" @click="removeModel(item)">删除</el-button>
                </div>
              </div>
              <div class="model-card-sub">
                <span class="model-source">{{ modelSourceLabel(item) }}</span>
                <template v-if="modelSecondaryText(item)">
                  <span class="sub-sep">·</span>
                  <span class="model-id" :title="item.model">{{ modelSecondaryText(item) }}</span>
                </template>
              </div>
            </div>
          </div>

          <div class="prototype-note">
            模型记录由后端统一管理；供应商 API Key 使用 AES-GCM 加密存储，接口只返回是否已配置，不返回密钥内容；模型调用记录与耗时、Token 用量写入调用日志用于审计与可观测。
          </div>
        </el-tab-pane>

        <el-tab-pane label="安全与上下文策略" name="security">
          <div class="policy-list">
            <div class="policy-item">
              <div>
                <div class="policy-title">自动脱敏敏感信息</div>
                <div class="policy-desc">发送前对密码、Token、密钥、连接串等敏感字段做掩码处理</div>
              </div>
              <el-switch v-model="policy.mask_sensitive" :disabled="!store.canOperate" />
            </div>
            <div class="policy-item">
              <div>
                <div class="policy-title">仅携带必要上下文</div>
                <div class="policy-desc">只带入当前告警与用户明确选择的日志、附件，避免整库数据外发</div>
              </div>
              <el-switch v-model="policy.only_necessary_context" :disabled="!store.canOperate" />
            </div>
            <div class="policy-item">
              <div>
                <div class="policy-title">允许上传文件与图片</div>
                <div class="policy-desc">智能分析对话可上传日志、配置文件、截图等附件</div>
              </div>
              <el-switch v-model="policy.allow_upload" :disabled="!store.canOperate" />
            </div>
            <div class="policy-item">
              <div>
                <div class="policy-title">保留本地会话记录</div>
                <div class="policy-desc">在当前浏览器保留历史会话，便于继续追问和复盘</div>
              </div>
              <el-switch v-model="policy.retain_history" :disabled="!store.canOperate" />
            </div>
          </div>
          <div class="policy-actions">
            <el-button :disabled="!store.canOperate || savingPolicy" @click="restorePolicyDefaults">恢复默认策略</el-button>
            <el-button type="primary" :loading="savingPolicy" :disabled="!store.canOperate" @click="savePolicy">保存策略</el-button>
          </div>
          <div class="security-notes">
            <div class="note-title">已由后端提供的安全能力</div>
            <ul>
              <li>API Key 使用 AES-GCM 加密存储，前端只提交、不回显完整密钥</li>
              <li>模型调用统一经后端代理，供应商密钥不会下发浏览器</li>
              <li>每次模型调用记录调用元数据、耗时与 Token 用量，并写入审计日志</li>
              <li>发送外部模型前按策略执行敏感信息脱敏</li>
            </ul>
          </div>
        </el-tab-pane>

        <el-tab-pane label="调用统计" name="usage">
          <div class="list-toolbar">
            <div class="list-summary">统计后端模型网关的对话调用次数、成功率、耗时、Token 用量与反馈，仅记录元数据，不保存完整对话内容。</div>
            <el-button size="small" :loading="usageLoading" @click="loadUsage">刷新统计</el-button>
          </div>
          <div v-loading="usageLoading" class="usage-grid">
            <div class="usage-card">
              <span>对话调用次数</span>
              <strong>{{ usage.calls_total }}</strong>
              <small>成功 {{ usage.calls_success }} / 失败 {{ usage.calls_failed }}</small>
            </div>
            <div class="usage-card">
              <span>调用成功率</span>
              <strong>{{ usageSuccessRate }}</strong>
              <small>失败率 {{ (usage.failure_rate * 100).toFixed(1) }}%</small>
            </div>
            <div class="usage-card">
              <span>平均耗时</span>
              <strong>{{ usage.avg_latency_ms ? `${usage.avg_latency_ms} ms` : '—' }}</strong>
              <small>按已完成调用统计</small>
            </div>
            <div class="usage-card">
              <span>总 Token 用量</span>
              <strong>{{ usage.total_tokens }}</strong>
              <small>输入 {{ usage.prompt_tokens }} / 输出 {{ usage.completion_tokens }}</small>
            </div>
            <div class="usage-card">
              <span>回答反馈</span>
              <strong>{{ usage.feedback_up }} / {{ usage.feedback_down }}</strong>
              <small>有帮助 / 待改进</small>
            </div>
          </div>
          <el-table :data="usage.by_model" border stripe class="usage-table">
            <template #empty><el-empty description="暂无调用记录" :image-size="56" /></template>
            <el-table-column prop="model_name" label="模型" min-width="180" />
            <el-table-column label="调用 / 失败" width="120" align="center">
              <template #default="{ row }">{{ row.calls }} / <span :class="row.failed > 0 ? 'error-text' : ''">{{ row.failed }}</span></template>
            </el-table-column>
            <el-table-column label="总 Token" width="130" align="center">
              <template #default="{ row }">{{ row.total_tokens }}</template>
            </el-table-column>
            <el-table-column label="平均耗时" width="130" align="center">
              <template #default="{ row }">{{ row.avg_latency_ms ? `${row.avg_latency_ms} ms` : '—' }}</template>
            </el-table-column>
          </el-table>
        </el-tab-pane>
      </el-tabs>
    </el-card>

    <el-dialog
      v-model="dialogOpen"
      :title="editingId ? '编辑模型' : '添加模型'"
      width="min(680px, 94vw)"
      :close-on-click-modal="false"
      @closed="resetForm"
    >
      <el-form ref="formRef" :model="form" :rules="formRules" label-position="top" class="model-form">
        <el-form-item label="模型来源">
          <div class="mode-selector">
            <div class="mode-option" :class="{ active: form.mode === 'local' }" @click="setMode('local')">
              <div class="mode-title">本地离线模型</div>
              <div class="mode-desc">随服务启动，适合内网环境，日志不出本机</div>
            </div>
            <div class="mode-option" :class="{ active: form.mode === 'provider' }" @click="setMode('provider')">
              <div class="mode-title">供应商模型</div>
              <div class="mode-desc">填写 API Key 接入外部模型服务</div>
            </div>
          </div>
        </el-form-item>

        <div class="form-row-2">
          <el-form-item v-if="form.mode === 'provider'" label="供应商" prop="provider">
            <el-select v-model="form.provider" class="full-width" @change="onProviderChange">
              <el-option v-for="item in AI_PROVIDERS" :key="item.value" :label="item.label" :value="item.value" />
            </el-select>
          </el-form-item>
          <el-form-item label="API 格式">
            <el-input :model-value="'OpenAI Chat Completions 兼容'" disabled />
          </el-form-item>
        </div>

        <el-form-item prop="baseUrl">
          <template #label>
            <div class="label-row">
              <span>{{ form.mode === 'provider' ? '自定义请求地址' : '本地服务地址' }}</span>
              <span class="full-url-toggle">
                <span>完整 URL</span>
                <el-switch v-model="form.fullUrl" size="small" />
              </span>
            </div>
          </template>
          <el-input
            v-model="form.baseUrl"
            :placeholder="form.mode === 'local' ? '例如 http://127.0.0.1:11434/v1' : '例如 https://api.deepseek.com/v1'"
          />
          <div class="field-hint">
            {{ form.fullUrl ? '已开启完整 URL，将直接请求该地址' : '填写兼容 OpenAI 的服务地址，/chat/completions 会自动补充到地址末尾' }}
          </div>
          <div v-if="chatUrlPreview" class="url-preview">实际请求地址：{{ chatUrlPreview }}</div>
        </el-form-item>

        <el-form-item v-if="form.mode === 'provider'" label="API 密钥" prop="apiKey">
          <el-input
            v-model="form.apiKey"
            type="password"
            show-password
            autocomplete="off"
            :disabled="form.clearApiKey"
            :placeholder="editingHasKey ? '已加密保存，留空表示不修改' : '请输入供应商 API 密钥'"
          />
          <el-checkbox v-if="editingHasKey" v-model="form.clearApiKey" class="clear-key-check">清除已保存的 API 密钥</el-checkbox>
        </el-form-item>

        <div class="form-row-2">
          <el-form-item label="模型 ID" prop="model">
            <el-input v-model="form.model" :placeholder="form.mode === 'local' ? '例如 qwen2.5:7b' : '例如 deepseek-chat'" />
          </el-form-item>
          <el-form-item label="模型展示名称" prop="name">
            <el-input v-model="form.name" maxlength="80" show-word-limit placeholder="留空默认使用模型 ID" />
          </el-form-item>
        </div>

        <el-collapse v-model="advancedOpen" class="advanced-collapse">
          <el-collapse-item name="advanced" title="高级配置">
            <el-form-item label="模型系列">
              <el-select v-model="form.modelSeries" class="full-width" @change="onSeriesChange">
                <el-option v-for="item in MODEL_SERIES_OPTIONS" :key="item.value" :label="item.label" :value="item.value" />
              </el-select>
              <div class="field-hint">选择模型系列会套用推荐采样参数，可在下方继续微调</div>
            </el-form-item>

            <div class="advanced-block">
              <div class="block-title">上下文窗口（Token）</div>
              <div class="token-row">
                <div class="token-field">
                  <span class="token-label">输入</span>
                  <el-input-number
                    v-model="form.inputTokens"
                    :min="1024"
                    :max="2000000"
                    :step="1024"
                    :controls="false"
                    :value-on-clear="null"
                    class="full-width"
                    placeholder="留空使用默认值"
                  />
                  <div class="token-presets">
                    <button
                      v-for="item in INPUT_TOKEN_PRESETS"
                      :key="item.value"
                      type="button"
                      :class="{ active: form.inputTokens === item.value }"
                      @click="form.inputTokens = item.value"
                    >{{ item.label }}</button>
                    <button v-if="form.inputTokens" type="button" class="clear-btn" @click="form.inputTokens = null">清空</button>
                  </div>
                </div>
                <div class="token-field">
                  <span class="token-label">输出</span>
                  <el-input-number
                    v-model="form.maxTokens"
                    :min="256"
                    :max="131072"
                    :step="256"
                    :controls="false"
                    class="full-width"
                  />
                  <div class="token-presets">
                    <button
                      v-for="item in OUTPUT_TOKEN_PRESETS"
                      :key="item.value"
                      type="button"
                      :class="{ active: form.maxTokens === item.value }"
                      @click="form.maxTokens = item.value"
                    >{{ item.label }}</button>
                  </div>
                </div>
              </div>
              <div class="field-hint">输入窗口控制发送给模型的历史上下文长度，输出窗口作为最大输出 Token 请求参数</div>
            </div>

            <div class="advanced-grid">
              <el-form-item label="温度">
                <el-input-number v-model="form.temperature" :min="0" :max="1" :step="0.1" :precision="2" :controls="false" class="full-width" />
              </el-form-item>
              <el-form-item label="Top P">
                <el-input-number v-model="form.topP" :min="0" :max="1" :step="0.05" :precision="2" :controls="false" class="full-width" />
              </el-form-item>
              <el-form-item label="存在惩罚">
                <el-input-number v-model="form.presencePenalty" :min="-2" :max="2" :step="0.1" :precision="2" :controls="false" class="full-width" />
              </el-form-item>
              <el-form-item label="频率惩罚">
                <el-input-number v-model="form.frequencyPenalty" :min="-2" :max="2" :step="0.1" :precision="2" :controls="false" class="full-width" />
              </el-form-item>
              <el-form-item label="单次分析超时 / 秒">
                <el-input-number v-model="form.timeoutSec" :min="10" :max="300" :controls="false" class="full-width" />
              </el-form-item>
            </div>

            <el-form-item label="支持图片输入">
              <el-radio-group v-model="form.supportsVision">
                <el-radio :value="true">支持</el-radio>
                <el-radio :value="false">不支持</el-radio>
              </el-radio-group>
              <div class="field-hint">支持时图片会以 OpenAI 多模态格式随消息发送；不支持时仅记录图片文件名</div>
            </el-form-item>

            <div class="advanced-block">
              <div class="block-title">思考模式</div>
              <div class="form-row-2">
                <el-form-item label="推理参数名">
                  <el-input v-model="form.reasoningParam" maxlength="64" placeholder="例如 reasoning_effort 或 reasoning.effort" />
                </el-form-item>
                <el-form-item label="默认强度">
                  <el-select
                    v-model="form.defaultReasoningEffort"
                    clearable
                    class="full-width"
                    :disabled="!form.reasoningParam.trim() || !form.reasoningEfforts.length"
                    placeholder="自动"
                  >
                    <el-option v-for="effort in form.reasoningEfforts" :key="effort" :label="effort" :value="effort" />
                  </el-select>
                </el-form-item>
              </div>
              <el-form-item label="可选强度">
                <el-select
                  v-model="form.reasoningEfforts"
                  multiple
                  filterable
                  allow-create
                  default-first-option
                  :reserve-keyword="false"
                  class="full-width"
                  :disabled="!form.reasoningParam.trim()"
                  placeholder="输入强度后按回车添加，例如 low、medium、high"
                >
                  <el-option v-for="effort in REASONING_EFFORT_SUGGESTIONS" :key="effort" :label="effort" :value="effort" />
                </el-select>
                <div class="field-hint">配置后按推理参数路径写入所选强度；默认强度为“自动”时使用模型服务默认行为</div>
              </el-form-item>
            </div>
          </el-collapse-item>
        </el-collapse>

        <el-form-item label="备注">
          <el-input v-model="form.note" placeholder="例如：仅用于内网排障、备用模型" maxlength="80" />
        </el-form-item>
      </el-form>

      <template #footer>
        <span class="dialog-foot-hint">连通性测试会发起一次真实请求，可能消耗少量模型 Token</span>
        <el-button :loading="testingId === editingId" :disabled="!editingId" @click="testCurrent">{{ editingId ? '测试连接' : '保存后可测试' }}</el-button>
        <el-button @click="dialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="savingModel" @click="saveModel">{{ editingId ? '保存模型' : '添加模型' }}</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="discoverOpen" title="发现可用模型" width="min(620px, 94vw)" :close-on-click-modal="false">
      <div class="discover-source">
        <div>
          <strong>{{ discoverSource?.name }}</strong>
          <span class="discover-url">{{ discoverSource?.baseUrl }}</span>
        </div>
        <el-tag type="success" effect="plain" size="small">连接成功 · {{ discoverSource?.latency }}ms</el-tag>
      </div>
      <div class="discover-tip">
        该 API 共发现 {{ discoveredModels.length }} 个模型；勾选后会用同一个服务地址和已加密的 API Key 一次添加，无需重复填写密钥。
      </div>
      <div class="discover-toolbar">
        <el-checkbox v-model="discoverAllChecked" :disabled="!discoverSelectable.length">全选未添加模型</el-checkbox>
        <span>已选 {{ discoverSelected.length }} 个 · 已存在 {{ discoverExistingNames.size }} 个</span>
      </div>
      <el-checkbox-group v-model="discoverSelected" class="discover-list">
        <el-checkbox
          v-for="modelName in discoveredModels"
          :key="modelName"
          :value="modelName"
          :disabled="discoverExistingNames.has(modelName)"
          class="discover-item"
        >
          <span class="discover-model-name">{{ modelName }}</span>
          <el-tag v-if="discoverExistingNames.has(modelName)" type="info" effect="plain" size="small">已添加</el-tag>
        </el-checkbox>
      </el-checkbox-group>
      <template #footer>
        <el-button @click="discoverOpen = false">取消</el-button>
        <el-button type="primary" :loading="addingDiscovered" :disabled="!discoverSelected.length" @click="addDiscoveredModels">添加所选模型 · {{ discoverSelected.length }}</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { errorText } from '../utils/contracts.js'
import {
  AI_PROVIDERS,
  MODEL_SERIES_OPTIONS,
  REASONING_EFFORT_SUGGESTIONS,
  modelOptionText,
  modelSourceLabel,
  providerPreset,
} from '../utils/aiConfig.js'
import { useUserStore } from '../stores/user.js'
import {
  createAiModel,
  createAiModelsFromDiscovered,
  deleteAiModel,
  getAiPolicy,
  getAiUsage,
  listAiModels,
  setDefaultAiModel,
  testAiModel,
  updateAiModel,
  updateAiPolicy,
} from '../api/ai.js'

const store = useUserStore()
const activeTab = ref('models')
const loading = ref(false)
const loadError = ref('')
const models = ref([])
const policy = reactive({ mask_sensitive: true, only_necessary_context: true, allow_upload: true, retain_history: true })
const savingPolicy = ref(false)
const actingId = ref(null)
const testingId = ref(null)
const dialogOpen = ref(false)
const editingId = ref('')
const editingHasKey = ref(false)
const savingModel = ref(false)
const advancedOpen = ref([])
const formRef = ref(null)

const INPUT_TOKEN_PRESETS = [
  { label: '32k', value: 32768 },
  { label: '128k', value: 131072 },
  { label: '256k', value: 262144 },
  { label: '512k', value: 524288 },
  { label: '1M', value: 1048576 },
]
const OUTPUT_TOKEN_PRESETS = [
  { label: '4k', value: 4096 },
  { label: '8k', value: 8192 },
  { label: '16k', value: 16384 },
  { label: '32k', value: 32768 },
  { label: '128k', value: 131072 },
]

const emptyForm = () => ({
  name: '',
  mode: 'provider',
  provider: 'deepseek',
  baseUrl: providerPreset('deepseek').baseUrl,
  fullUrl: false,
  model: providerPreset('deepseek').model,
  apiKey: '',
  clearApiKey: false,
  timeoutSec: 60,
  temperature: 0.2,
  topP: 1,
  presencePenalty: 0,
  frequencyPenalty: 0,
  maxTokens: 8192,
  inputTokens: null,
  supportsVision: false,
  modelSeries: 'default',
  reasoningParam: '',
  reasoningEfforts: [],
  defaultReasoningEffort: '',
  note: '',
})
const form = reactive(emptyForm())

const formRules = {
  provider: [{ required: true, message: '请选择供应商', trigger: 'change' }],
  apiKey: [{
    validator: (rule, value, callback) => {
      if (form.mode === 'provider' && !editingHasKey.value && !form.clearApiKey && !String(value || '').trim()) {
        callback(new Error('请填写 API 密钥'))
      } else {
        callback()
      }
    },
    trigger: 'blur',
  }],
  baseUrl: [{ required: true, message: '请填写服务地址', trigger: 'blur' }],
  model: [{ required: true, message: '请填写模型 ID', trigger: 'blur' }],
}

const chatUrlPreview = computed(() => {
  const base = String(form.baseUrl || '').trim().replace(/\/+$/, '')
  if (!base) return ''
  return form.fullUrl ? base : `${base}/chat/completions`
})

const discoverOpen = ref(false)
const discoverSource = ref(null)
const discoveredModels = ref([])
const discoverSelected = ref([])
const addingDiscovered = ref(false)
const discoverExistingNames = computed(() => {
  const baseUrl = discoverSource.value?.baseUrl
  return new Set(
    models.value.filter((item) => item.base_url === baseUrl).map((item) => item.model),
  )
})
const discoverSelectable = computed(() => (
  discoveredModels.value.filter((name) => !discoverExistingNames.value.has(name))
))
const discoverAllChecked = computed({
  get: () => (
    discoverSelectable.value.length > 0
    && discoverSelectable.value.every((name) => discoverSelected.value.includes(name))
  ),
  set: (checked) => {
    discoverSelected.value = checked ? [...discoverSelectable.value] : []
  },
})
const usageLoading = ref(false)
const usage = reactive({
  calls_total: 0,
  calls_success: 0,
  calls_failed: 0,
  failure_rate: 0,
  avg_latency_ms: null,
  prompt_tokens: 0,
  completion_tokens: 0,
  total_tokens: 0,
  feedback_up: 0,
  feedback_down: 0,
  by_model: [],
})
const usageSuccessRate = computed(() => {
  if (!usage.calls_total) return '—'
  return `${((1 - usage.failure_rate) * 100).toFixed(1)}%`
})
const defaultModel = computed(() => models.value.find((item) => item.is_default) || models.value[0] || null)

function modelSecondaryText(record) {
  if (!record?.model) return ''
  return record.model === record.name ? '' : record.model
}
function splitEfforts(value) {
  const result = []
  String(value || '').split(/[,，]/).forEach((raw) => {
    const item = raw.trim()
    if (item && !result.includes(item)) result.push(item)
  })
  return result
}
function onSeriesChange(value) {
  const preset = MODEL_SERIES_OPTIONS.find((item) => item.value === value)
  if (!preset) return
  form.temperature = preset.temperature
  form.topP = preset.topP
}

async function loadModels() {
  loading.value = true
  loadError.value = ''
  try {
    const data = await listAiModels()
    models.value = Array.isArray(data) ? data : []
  } catch (reason) {
    loadError.value = errorText(reason)
  } finally {
    loading.value = false
  }
}
async function loadPolicy() {
  try {
    const data = await getAiPolicy()
    Object.assign(policy, data || {})
  } catch (reason) {
    loadError.value = errorText(reason)
  }
}
async function loadUsage() {
  usageLoading.value = true
  try {
    const data = await getAiUsage()
    Object.assign(usage, data || {})
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    usageLoading.value = false
  }
}
async function loadAll() {
  await Promise.all([loadModels(), loadPolicy()])
}
watch(activeTab, (tab) => {
  if (tab === 'usage') loadUsage()
})

function resetForm() {
  Object.assign(form, emptyForm())
  editingId.value = ''
  editingHasKey.value = false
  advancedOpen.value = []
  formRef.value?.clearValidate?.()
}
function openCreate() {
  resetForm()
  dialogOpen.value = true
}
function openEdit(item) {
  resetForm()
  editingId.value = item.id
  editingHasKey.value = Boolean(item.has_api_key)
  Object.assign(form, {
    name: item.name,
    mode: item.mode,
    provider: item.mode === 'local' ? 'deepseek' : item.provider,
    baseUrl: item.base_url,
    fullUrl: Boolean(item.full_url),
    model: item.model,
    apiKey: '',
    clearApiKey: false,
    timeoutSec: item.timeout_sec,
    temperature: item.temperature,
    topP: item.top_p ?? 1,
    presencePenalty: item.presence_penalty ?? 0,
    frequencyPenalty: item.frequency_penalty ?? 0,
    maxTokens: item.max_tokens,
    inputTokens: item.input_tokens ?? null,
    supportsVision: Boolean(item.supports_vision),
    modelSeries: item.model_series || 'default',
    reasoningParam: item.reasoning_param || '',
    reasoningEfforts: splitEfforts(item.reasoning_efforts),
    defaultReasoningEffort: item.default_reasoning_effort || '',
    note: item.note || '',
  })
  dialogOpen.value = true
}
function setMode(mode) {
  if (form.mode === mode) return
  form.mode = mode
  form.clearApiKey = false
  if (mode === 'local') {
    form.provider = 'local'
    form.apiKey = ''
    if (!form.name) form.name = '本地离线模型'
    if (!form.baseUrl) form.baseUrl = 'http://127.0.0.1:11434/v1'
    if (!form.model) form.model = 'qwen2.5:7b'
  } else {
    form.provider = 'deepseek'
    onProviderChange('deepseek')
  }
  formRef.value?.clearValidate?.()
}
function onProviderChange(value) {
  if (value === 'custom') {
    if (!form.name) form.name = '自定义模型'
    if (!form.model) form.model = ''
    return
  }
  const preset = providerPreset(value)
  form.baseUrl = preset.baseUrl
  form.model = preset.model
  if (!form.name || form.name === '本地离线模型' || form.name.endsWith(' 模型')) {
    form.name = `${preset.label} 模型`
  }
  formRef.value?.clearValidate?.()
}

function buildPayload() {
  const modelId = form.model.trim()
  const reasoningParam = form.reasoningParam.trim()
  const efforts = reasoningParam ? form.reasoningEfforts.map((item) => String(item).trim()).filter(Boolean) : []
  const defaultEffort = reasoningParam && efforts.includes(form.defaultReasoningEffort) ? form.defaultReasoningEffort : null
  const payload = {
    name: form.name.trim() || modelId,
    mode: form.mode,
    provider: form.mode === 'local' ? 'local' : form.provider,
    base_url: form.baseUrl.trim(),
    model: modelId,
    clear_api_key: form.mode === 'local' ? true : Boolean(form.clearApiKey),
    timeout_sec: Number(form.timeoutSec),
    temperature: Number(form.temperature),
    top_p: Number(form.topP),
    presence_penalty: Number(form.presencePenalty),
    frequency_penalty: Number(form.frequencyPenalty),
    max_tokens: Number(form.maxTokens),
    input_tokens: form.inputTokens ? Number(form.inputTokens) : null,
    full_url: Boolean(form.fullUrl),
    supports_vision: Boolean(form.supportsVision),
    model_series: form.modelSeries || 'default',
    reasoning_param: reasoningParam || null,
    reasoning_efforts: efforts.length ? efforts.join(',') : null,
    default_reasoning_effort: defaultEffort,
    note: form.note.trim() || null,
  }
  if (form.mode === 'provider' && !form.clearApiKey && form.apiKey.trim()) {
    payload.api_key = form.apiKey.trim()
  }
  return payload
}

async function saveModel() {
  try {
    await formRef.value.validate()
  } catch {
    return
  }
  savingModel.value = true
  try {
    if (editingId.value) {
      await updateAiModel(editingId.value, buildPayload())
      ElMessage.success('模型配置已更新')
    } else {
      await createAiModel(buildPayload())
      ElMessage.success('模型已添加')
    }
    dialogOpen.value = false
    await loadModels()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    savingModel.value = false
  }
}

function testCurrent() {
  if (!editingId.value) return
  testModelItem({ id: editingId.value, name: form.name }, false)
}

async function testModelItem(item, allowDiscovery = true) {
  if (testingId.value) return
  testingId.value = item.id
  try {
    const result = await testAiModel(item.id)
    if (result.ok) {
      const found = result.models || []
      if (allowDiscovery && found.length) {
        discoverSource.value = {
          id: item.id,
          name: item.name,
          baseUrl: item.base_url,
          latency: result.latency_ms,
        }
        discoveredModels.value = found
        discoverSelected.value = []
        discoverOpen.value = true
        ElMessage.success(`连接成功 ${result.latency_ms}ms，发现 ${found.length} 个模型，请选择要添加的模型`)
      } else if (found.length) {
        ElMessage.success(`连接成功 ${result.latency_ms}ms，发现 ${found.length} 个可用模型`)
      } else {
        ElMessage.success(`连接成功 ${result.latency_ms}ms`)
      }
    } else {
      ElMessage.error(result.detail || '连接失败')
    }
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    testingId.value = null
  }
}

async function addDiscoveredModels() {
  if (!discoverSelected.value.length || !discoverSource.value) return
  addingDiscovered.value = true
  try {
    const result = await createAiModelsFromDiscovered(discoverSource.value.id, {
      models: discoverSelected.value,
    })
    const createdCount = result.created?.length || 0
    const skippedCount = result.skipped?.length || 0
    ElMessage.success(`已添加 ${createdCount} 个模型${skippedCount ? `，跳过 ${skippedCount} 个已存在模型` : ''}`)
    discoverOpen.value = false
    await loadModels()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    addingDiscovered.value = false
  }
}

async function setDefaultModel(item) {
  if (!store.canOperate) return
  actingId.value = item.id
  try {
    await setDefaultAiModel(item.id)
    ElMessage.success(`已将“${item.name}”设为默认模型`)
    await loadModels()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    actingId.value = null
  }
}

async function removeModel(item) {
  if (models.value.length <= 1) {
    ElMessage.warning('至少保留一个模型，可先添加新模型后再删除')
    return
  }
  try {
    await ElMessageBox.confirm(`确定删除模型“${item.name}”吗？相关历史调用日志会保留。`, '删除模型', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  actingId.value = item.id
  try {
    await deleteAiModel(item.id)
    ElMessage.success('模型已删除')
    await loadModels()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    actingId.value = null
  }
}

async function savePolicy() {
  savingPolicy.value = true
  try {
    const data = await updateAiPolicy({ ...policy })
    Object.assign(policy, data || {})
    ElMessage.success('安全与上下文策略已保存')
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    savingPolicy.value = false
  }
}

function restorePolicyDefaults() {
  Object.assign(policy, {
    mask_sensitive: true,
    only_necessary_context: true,
    allow_upload: true,
    retain_history: true,
  })
  ElMessage.success('已恢复默认策略，点击“保存策略”后生效')
}

onMounted(loadAll)
</script>

<style scoped>
.error-text {
  color: #f53f3f;
}

.ai-settings-page { padding: 20px; --el-color-success: #00b42a; --el-color-warning: #ff7d00; --el-color-danger: #f53f3f; }
.page-header { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 16px; }
.page-title { margin: 0; font-size: 20px; font-weight: 600; color: #1d2129; }
.page-subtitle { margin: 6px 0 0; color: #86909c; font-size: 13px; }
.header-actions { display: flex; align-items: center; gap: 8px; }
.page-alert { margin-bottom: 16px; }
.main-card { min-height: 420px; }
.list-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 14px; }
.list-summary { color: #4e5969; font-size: 13px; line-height: 1.6; }
.list-summary strong { color: #1d2129; }
.summary-sep { margin: 0 6px; color: #c9d2de; }
.model-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.model-card {
  border: 1px solid #e5eaf1;
  border-radius: 10px;
  padding: 12px 14px;
  background: #ffffff;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
.model-card:hover { border-color: #b7cff5; box-shadow: 0 4px 14px rgba(28, 50, 82, 0.06); }
.model-card.is-default { border-color: #9fc4ff; background: #fbfdff; }
.model-card-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.model-title-row { display: flex; align-items: center; gap: 6px; min-width: 0; flex-wrap: wrap; }
.model-name { color: #1d2129; font-size: 14px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 240px; }
.model-card-actions { display: flex; align-items: center; flex-shrink: 0; gap: 2px; }
.model-card-actions :deep(.el-button + .el-button) { margin-left: 8px; }
.model-card-sub { margin-top: 6px; display: flex; align-items: center; gap: 6px; color: #86909c; font-size: 12px; line-height: 1.5; min-width: 0; }
.model-source { color: #4e5969; flex-shrink: 0; }
.sub-sep { color: #c9d2de; flex-shrink: 0; }
.model-id { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.prototype-note { margin-top: 16px; padding: 10px 12px; background: #f7f9fc; border-radius: 6px; color: #86909c; font-size: 12px; line-height: 1.6; }
.policy-list { display: flex; flex-direction: column; gap: 10px; }
.policy-item { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 12px 14px; border: 1px solid #eef1f6; border-radius: 8px; background: #fafbfd; }
.policy-title { color: #1d2129; font-size: 14px; font-weight: 500; }
.policy-desc { margin-top: 4px; color: #86909c; font-size: 12px; line-height: 1.5; }
.policy-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 14px; }
.security-notes { margin-top: 16px; padding: 12px 16px; border-radius: 8px; background: #f7f9fc; color: #4e5969; font-size: 13px; line-height: 1.8; }
.note-title { color: #1d2129; font-weight: 600; margin-bottom: 4px; }
.security-notes ul { margin: 0; padding-left: 18px; }
.mode-selector { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; width: 100%; }
.mode-option { padding: 10px 12px; border: 1px solid #e5eaf1; border-radius: 8px; cursor: pointer; background: #ffffff; transition: all 0.15s ease; }
.mode-option:hover { border-color: #b7cff5; }
.mode-option.active { border-color: #2f6fde; background: #f2f8ff; box-shadow: 0 0 0 2px rgba(47, 111, 222, 0.08); }
.mode-title { color: #1d2129; font-size: 14px; font-weight: 600; }
.mode-desc { margin-top: 4px; color: #86909c; font-size: 12px; line-height: 1.5; }
.model-form { padding-top: 4px; }
.full-width { width: 100%; }
.clear-key-check { margin-top: 6px; }
.form-row-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px 16px; }
.label-row { display: flex; align-items: center; justify-content: space-between; width: 100%; gap: 12px; }
.full-url-toggle { display: inline-flex; align-items: center; gap: 6px; color: #86909c; font-size: 12px; font-weight: 400; }
.field-hint { width: 100%; margin-top: 4px; color: #86909c; font-size: 12px; line-height: 1.55; }
.url-preview { width: 100%; margin-top: 4px; color: #2f6fde; font-size: 12px; line-height: 1.5; word-break: break-all; }
.advanced-collapse { margin-bottom: 16px; border-radius: 8px; }
.advanced-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 16px; }
.advanced-block { margin-bottom: 16px; }
.block-title { margin-bottom: 8px; color: #1d2129; font-size: 13px; font-weight: 600; }
.token-row { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px 16px; }
.token-field { display: flex; flex-direction: column; gap: 6px; }
.token-label { color: #4e5969; font-size: 12px; }
.token-presets { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.token-presets button { padding: 0; border: none; background: none; color: #2f6fde; font-size: 12px; cursor: pointer; text-decoration: underline; text-underline-offset: 2px; }
.token-presets button:hover { color: #1d4fb8; }
.token-presets button.active { color: #1d2129; font-weight: 600; text-decoration: none; }
.token-presets button.clear-btn { color: #86909c; }
.dialog-foot-hint { flex: 1; margin-right: auto; color: #86909c; font-size: 12px; text-align: left; line-height: 1.5; align-self: center; }
.advanced-collapse :deep(.el-collapse-item__content) { padding-bottom: 8px; }
.discover-source { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 10px 12px; border: 1px solid #e5eaf1; border-radius: 8px; background: #fafcff; }
.discover-source strong { color: #1d2129; font-size: 14px; }
.discover-url { margin-left: 8px; color: #86909c; font-size: 12px; word-break: break-all; }
.discover-tip { margin-top: 10px; color: #86909c; font-size: 12px; line-height: 1.6; }
.discover-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 12px; padding-bottom: 8px; border-bottom: 1px solid #eef1f6; color: #4e5969; font-size: 12px; }
.discover-list { margin-top: 8px; max-height: 320px; overflow-y: auto; display: flex; flex-direction: column; gap: 2px; }
.discover-item { height: 34px; margin-right: 0; }
.discover-model-name { color: #1d2129; font-size: 13px; margin-right: 8px; }
.usage-grid { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px; margin-bottom: 16px; }
.usage-card { padding: 14px; border: 1px solid #e5eaf1; border-radius: 10px; background: #fafcff; }
.usage-card span { display: block; color: #86909c; font-size: 12px; }
.usage-card strong { display: block; margin: 6px 0 4px; color: #1d2129; font-size: 20px; font-weight: 600; line-height: 1.2; }
.usage-card small { color: #86909c; font-size: 12px; }
.usage-table { margin-top: 4px; }
@media (max-width: 1100px) { .usage-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 960px) {
  .model-grid { grid-template-columns: 1fr; }
  .mode-selector { grid-template-columns: 1fr; }
  .advanced-grid { grid-template-columns: 1fr; }
  .form-row-2, .token-row { grid-template-columns: 1fr; }
}
</style>
