const STORAGE_KEY = 'smartops.ai.config.v1'

export const AI_PROVIDERS = [
  {
    value: 'deepseek',
    label: 'DeepSeek',
    baseUrl: 'https://api.deepseek.com/v1',
    model: 'deepseek-chat',
    hint: '适合日志排障与运维问答，按量计费',
  },
  {
    value: 'qwen',
    label: '通义千问',
    baseUrl: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    model: 'qwen-plus',
    hint: '兼容 OpenAI 协议，适合中文运维场景',
  },
  {
    value: 'openai',
    label: 'OpenAI',
    baseUrl: 'https://api.openai.com/v1',
    model: 'gpt-4o-mini',
    hint: '兼容 OpenAI 协议，可按需填写中转地址',
  },
  {
    value: 'custom',
    label: '自定义 OpenAI',
    baseUrl: '',
    model: '',
    hint: '填写任意兼容 OpenAI Chat Completions 协议的服务地址',
  },
]

export const MODEL_SERIES_OPTIONS = [
  { value: 'default', label: '通用默认', temperature: 0.2, topP: 1.0 },
  { value: 'deepseek', label: 'DeepSeek', temperature: 0.2, topP: 0.95 },
  { value: 'qwen', label: '通义千问', temperature: 0.2, topP: 0.9 },
  { value: 'openai', label: 'OpenAI', temperature: 0.2, topP: 1.0 },
  { value: 'glm', label: '智谱 GLM', temperature: 0.2, topP: 0.9 },
  { value: 'kimi', label: 'Kimi', temperature: 0.2, topP: 0.9 },
  { value: 'minimax', label: 'MiniMax', temperature: 0.2, topP: 0.9 },
  { value: 'other', label: '其他', temperature: 0.2, topP: 1.0 },
]

export const REASONING_EFFORT_SUGGESTIONS = ['low', 'medium', 'high']

export const LOCAL_MODEL_ID = 'local-default'

function nowIso() {
  return new Date().toISOString()
}

export function defaultAiConfig() {
  const created = nowIso()
  return {
    defaultModelId: LOCAL_MODEL_ID,
    models: [
      {
        id: LOCAL_MODEL_ID,
        name: '本地离线模型',
        mode: 'local',
        provider: 'local',
        baseUrl: 'http://127.0.0.1:11434/v1',
        model: 'qwen2.5:7b',
        apiKey: '',
        timeoutSec: 60,
        temperature: 0.2,
        maxTokens: 8192,
        note: '随服务启动的本地离线模型',
        createdAt: created,
        updatedAt: created,
      },
    ],
    security: {
      maskSensitive: true,
      onlyNecessaryContext: true,
      allowUpload: true,
      retainHistory: true,
    },
  }
}

export function normalizeModel(raw, index = 0) {
  const mode = raw?.mode === 'provider' ? 'provider' : 'local'
  const preset = providerPreset(raw?.provider || (mode === 'local' ? 'local' : 'custom'))
  return {
    id: raw?.id || `model_${Date.now().toString(36)}_${index}_${Math.random().toString(36).slice(2, 6)}`,
    name: String(raw?.name || (mode === 'local' ? `本地模型 ${index + 1}` : `${preset.label} 模型`)).trim(),
    mode,
    provider: mode === 'local' ? 'local' : (raw?.provider || 'custom'),
    baseUrl: String(raw?.baseUrl ?? (mode === 'local' ? 'http://127.0.0.1:11434/v1' : preset.baseUrl)).trim(),
    model: String(raw?.model ?? (mode === 'local' ? 'qwen2.5:7b' : preset.model)).trim(),
    apiKey: mode === 'provider' ? String(raw?.apiKey || '') : '',
    timeoutSec: Number(raw?.timeoutSec) > 0 ? Number(raw.timeoutSec) : 60,
    temperature: Number.isFinite(Number(raw?.temperature)) ? Math.min(1, Math.max(0, Number(raw.temperature))) : 0.2,
    maxTokens: Number(raw?.maxTokens) > 0 ? Number(raw.maxTokens) : 8192,
    note: String(raw?.note || '').trim(),
    createdAt: raw?.createdAt || nowIso(),
    updatedAt: raw?.updatedAt || raw?.createdAt || nowIso(),
  }
}

function migrateLegacy(parsed) {
  const config = defaultAiConfig()
  const models = []
  const local = parsed?.local
  if (local && (local.baseUrl || local.model)) {
    const localRecord = normalizeModel({
      id: LOCAL_MODEL_ID,
      name: local.name || '本地离线模型',
      mode: 'local',
      provider: 'local',
      baseUrl: local.baseUrl || 'http://127.0.0.1:11434/v1',
      model: local.model || 'qwen2.5:7b',
      timeoutSec: local.timeoutSec || 60,
      note: '随服务启动的本地离线模型',
    })
    if (!local.enabled) localRecord.note = '原型阶段标记为未启用'
    models.push(localRecord)
  }
  const provider = parsed?.provider
  if (provider && (provider.baseUrl || provider.model || provider.apiKey)) {
    const providerRecord = normalizeModel({
      id: 'provider-default',
      name: `${providerPreset(provider.provider || 'custom').label} 模型`,
      mode: 'provider',
      provider: provider.provider || 'custom',
      baseUrl: provider.baseUrl || '',
      model: provider.model || '',
      apiKey: provider.apiKey || '',
      temperature: provider.temperature,
      maxTokens: provider.maxTokens,
      note: '由旧版模型配置迁移',
    })
    models.push(providerRecord)
  }
  if (!models.length) models.push(...config.models)
  return {
    defaultModelId: parsed?.defaultModel === 'provider' && models.some((item) => item.id === 'provider-default')
      ? 'provider-default'
      : models[0].id,
    models,
    security: { ...config.security, ...(parsed?.security || {}) },
  }
}

export function readAiConfig() {
  const fallback = defaultAiConfig()
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return fallback
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object') return fallback
    if (!Array.isArray(parsed.models)) return migrateLegacy(parsed)
    const models = parsed.models.map(normalizeModel).filter((item) => item.id)
    if (!models.length) models.push(...fallback.models)
    const defaultModelId = models.some((item) => item.id === parsed.defaultModelId)
      ? parsed.defaultModelId
      : models[0].id
    return {
      defaultModelId,
      models,
      security: { ...fallback.security, ...(parsed.security || {}) },
    }
  } catch {
    return fallback
  }
}

export function saveAiConfig(config) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(config))
}

export function providerPreset(value) {
  return AI_PROVIDERS.find((item) => item.value === value) || AI_PROVIDERS[0]
}

export function modelProviderLabel(record) {
  if (!record || record.mode === 'local') return '本地离线模型'
  return providerPreset(record.provider).label
}

export function modelDisplayName(record) {
  if (!record) return '未选择模型'
  if (record.mode === 'local') return `本地模型 · ${record.model || record.name || '本地离线模型'}`
  return `${modelProviderLabel(record)} · ${record.model || '未命名模型'}`
}

export function modelSourceLabel(record) {
  if (!record) return '未配置'
  if (record.mode === 'local') return '本地'
  return providerPreset(record.provider).label
}

export function modelOptionText(record) {
  if (!record) return '未选择模型'
  return `${record.name || record.model || '未命名模型'} · ${modelSourceLabel(record)}`
}

export function nextModelName(config, mode = 'provider', provider = 'custom') {
  const base = mode === 'local' ? '本地离线模型' : `${providerPreset(provider).label} 模型`
  const names = new Set((config.models || []).map((item) => item.name))
  if (!names.has(base)) return base
  let index = 2
  while (names.has(`${base} ${index}`)) index += 1
  return `${base} ${index}`
}

export function createModelRecord(config, mode = 'provider', provider = 'custom') {
  const preset = providerPreset(provider)
  return normalizeModel({
    name: nextModelName(config, mode, provider),
    mode,
    provider: mode === 'local' ? 'local' : provider,
    baseUrl: mode === 'local' ? 'http://127.0.0.1:11434/v1' : preset.baseUrl,
    model: mode === 'local' ? 'qwen2.5:7b' : preset.model,
    apiKey: '',
    timeoutSec: 60,
    temperature: 0.2,
    maxTokens: 8192,
  })
}
