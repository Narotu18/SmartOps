<template>
  <div class="ai-analysis-page">
    <aside class="session-panel">
      <div class="session-head">
        <span>分析会话</span>
        <el-button type="primary" size="small" @click="newSession">新建分析</el-button>
      </div>
      <div class="session-search">
        <el-input v-model="sessionKeyword" size="small" clearable placeholder="搜索会话" />
      </div>
      <div class="session-list">
        <el-empty v-if="!filteredSessions.length" :description="sessionKeyword ? '未找到匹配会话' : '暂无历史会话'" :image-size="56" />
        <div
          v-for="item in filteredSessions"
          :key="item.id"
          class="session-item"
          :class="{ active: item.id === activeId }"
          @click="selectSession(item.id)"
        >
          <div class="session-title">{{ item.title }}</div>
          <div class="session-meta">{{ item.modelShort || '智能分析' }} · {{ shortTime(item.updatedAt) }}</div>
          <el-button link type="danger" size="small" class="session-delete" @click.stop="deleteSession(item)">删除</el-button>
        </div>
      </div>
      <div class="session-foot">
        <span>当前模型：{{ modelLabel }}</span>
        <el-tag :type="selectedModel ? 'success' : 'warning'" effect="plain" size="small">{{ selectedModel ? '模型网关' : '未配置' }}</el-tag>
      </div>
    </aside>

    <section class="chat-panel">
      <div class="chat-header">
        <div class="chat-title">
          <h3>{{ activeSession?.title || '智能分析' }}</h3>
          <span>告警与日志智能排障工作台</span>
        </div>
        <div class="chat-controls">
          <el-select v-model="selectedModelId" size="small" class="model-select" placeholder="选择模型" :loading="loadingModels">
            <el-option v-for="item in models" :key="item.id" :label="modelOptionLabel(item)" :value="item.id" />
          </el-select>
          <el-select
            v-if="reasoningEffortOptions.length"
            v-model="selectedReasoningEffort"
            size="small"
            class="reasoning-select"
            placeholder="推理强度"
          >
            <el-option label="推理强度：自动" value="" />
            <el-option v-for="effort in reasoningEffortOptions" :key="effort" :label="`推理强度：${effort}`" :value="effort" />
          </el-select>
          <el-button size="small" :disabled="!displayMessages.length" @click="exportSession">导出记录</el-button>
          <el-button size="small" @click="goSettings">模型配置</el-button>
        </div>
      </div>

      <div ref="messageListRef" class="chat-body" @dragover.prevent @drop.prevent="onDrop">
        <div v-if="!displayMessages.length" class="welcome">
          <div class="welcome-badge">智能助手</div>
          <h2>告警与日志智能分析</h2>
          <p>粘贴告警或日志内容，或从告警中心一键导入；支持引用节点实时上下文、上传日志文件、配置文件和截图，由后端模型网关调用已配置模型辅助判断故障原因并给出处置建议。</p>
          <div class="quick-grid">
            <div v-for="item in quickPrompts" :key="item.title" class="quick-card" @click="sendQuickPrompt(item.prompt)">
              <div class="quick-title">{{ item.title }}</div>
              <div class="quick-desc">{{ item.desc }}</div>
            </div>
          </div>
          <div class="welcome-actions">
            <el-button :disabled="!store.canOperate" @click="openNodeDialog">引用节点上下文</el-button>
            <el-button :disabled="!store.canOperate" @click="openKnowledgeDialog">引用知识库</el-button>
            <el-button :disabled="!store.canOperate" @click="openAlertDialog">导入最近告警</el-button>
            <el-button :disabled="!store.canOperate" @click="openLogDialog">录入日志内容</el-button>
            <el-button @click="triggerUpload" :disabled="!policy.allow_upload || !store.canOperate">上传附件</el-button>
          </div>
        </div>

        <div v-else class="message-list">
          <div v-for="message in displayMessages" :key="message.id" class="message-row" :class="message.role">
            <div class="avatar">{{ message.role === 'user' ? '我' : 'AI' }}</div>
            <div class="message-main">
              <div v-if="message.attachments?.length" class="message-attachments">
                <template v-for="file in message.attachments" :key="file.id">
                  <img v-if="file.kind === 'image' && file.dataUrl" :src="file.dataUrl" class="attachment-image" :alt="file.name" />
                  <span v-else class="attachment-chip">{{ file.name }}</span>
                </template>
              </div>
              <div v-if="message.role === 'user'" class="bubble user-bubble">{{ message.content }}</div>
              <div v-else class="bubble ai-bubble" :class="{ 'error-bubble': message.error }">
                <div v-if="message.reasoning" class="reasoning-box">
                  <details>
                    <summary>思考过程</summary>
                    <div class="reasoning-text">{{ message.reasoning }}</div>
                  </details>
                </div>
                <div v-if="message.content" class="markdown-body" v-html="renderMarkdownLite(message.content)"></div>
                <div v-if="message.streaming" class="typing-row">
                  <span>{{ message.reasoning ? '正在整理回答' : '正在分析中' }}</span>
                  <i></i><i></i><i></i>
                </div>
                <div class="ai-meta">
                  <span>{{ message.modelLabel || modelLabel }}</span>
                  <span v-if="message.usage?.total_tokens">消耗 {{ message.usage.total_tokens }} Token</span>
                  <span v-if="message.latencyMs">{{ message.latencyMs }}ms</span>
                  <span v-if="message.masked" title="发送给模型前已对密码、Token、API Key、连接串中的凭据等敏感信息做脱敏处理">发送前已脱敏</span>
                </div>
                <div v-if="!message.streaming && message.content" class="message-actions">
                  <el-button link type="primary" size="small" @click="copyMessage(message)">复制</el-button>
                  <el-button v-if="isLastAssistant(message)" link type="primary" size="small" @click="regenerate">重新生成</el-button>
                  <el-button
                    v-if="activeSession?.alertId && store.canOperate && !message.error"
                    link
                    type="success"
                    size="small"
                    :loading="savingNoteId === message.id"
                    @click="saveToAlertNote(message)"
                  >保存到告警备注</el-button>
                  <el-button link size="small" :type="message.feedback === 'up' ? 'success' : 'primary'" @click="setFeedback(message, 'up')">有帮助</el-button>
                  <el-button link size="small" :type="message.feedback === 'down' ? 'danger' : 'primary'" @click="setFeedback(message, 'down')">待改进</el-button>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="composer-area">
        <div v-if="!store.canOperate" class="model-warning">当前账号为只读权限，只能查看历史会话，不能发起或重新生成智能分析。</div>
        <div v-if="modelWarning" class="model-warning">{{ modelWarning }}</div>
        <div v-if="visionWarning" class="model-warning">{{ visionWarning }}</div>
        <div v-if="uploadError" class="model-warning">{{ uploadError }}</div>
        <div class="composer">
          <div v-if="composerAttachments.length" class="attachment-bar">
            <div v-for="file in composerAttachments" :key="file.id" class="attachment-preview">
              <img v-if="file.kind === 'image' && file.dataUrl" :src="file.dataUrl" :alt="file.name" />
              <div v-else class="file-preview">
                <span class="file-name">{{ file.name }}</span>
                <span class="file-size">
                  {{ formatSize(file.size) }}
                  <template v-if="file.chunks?.length > 1"> · 分片 {{ file.chunkIndex + 1 }}/{{ file.chunks.length }}</template>
                </span>
                <el-select
                  v-if="file.kind === 'text' && file.chunks?.length > 1"
                  v-model="file.chunkIndex"
                  size="small"
                  class="chunk-select"
                  @click.stop
                  @change="onChunkChange(file)"
                >
                  <el-option v-for="(chunk, index) in file.chunks" :key="chunk.index" :label="`分片 ${index + 1} · ${chunk.chars} 字符`" :value="index" />
                </el-select>
              </div>
              <button type="button" class="remove-attachment" @click="removeAttachment(file.id)">×</button>
            </div>
          </div>
          <el-input
            v-model="composerText"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 5 }"
            resize="none"
            maxlength="12000"
            placeholder="描述故障现象，或粘贴告警/日志内容；Enter 发送，Shift + Enter 换行，支持拖拽、粘贴图片或上传附件"
            @keydown="onComposerKeydown"
            @paste="onPaste"
          />
          <div class="composer-toolbar">
            <div class="tool-left">
              <el-button size="small" :disabled="!policy.allow_upload || !store.canOperate" @click="triggerUpload">上传附件</el-button>
              <el-button size="small" :disabled="!store.canOperate" @click="openAlertDialog">导入告警</el-button>
              <el-button size="small" :disabled="!store.canOperate" @click="openLogDialog">录入日志</el-button>
              <el-button size="small" :disabled="!store.canOperate" @click="openNodeDialog">引用节点</el-button>
              <el-button size="small" :disabled="!store.canOperate" @click="openKnowledgeDialog">引用知识库</el-button>
              <input
                ref="fileInputRef"
                class="hidden-file-input"
                type="file"
                multiple
                accept="image/*,.txt,.log,.json,.md,.csv,.conf,.yaml,.yml,.pdf,.docx"
                @change="onFileChange"
              />
            </div>
            <div class="tool-right">
              <span class="engine-chip">{{ selectedModel ? '模型网关' : '未配置' }}</span>
              <el-button v-if="isStreaming" type="danger" plain size="small" @click="stopGenerating">停止生成</el-button>
              <el-button v-else type="primary" :disabled="!canSend || !selectedModel || !store.canOperate" @click="send">发送</el-button>
            </div>
          </div>
        </div>
      </div>
    </section>

    <el-dialog v-model="alertDialogOpen" title="导入告警" width="min(920px, 94vw)">
      <div class="dialog-toolbar">
        <span class="dialog-tip">选择一条告警，可直接发起分析或填入输入框继续补充说明。</span>
        <el-button size="small" :loading="alertLoading" @click="loadAlerts">刷新</el-button>
      </div>
      <el-alert v-if="alertError" :title="alertError" type="error" show-icon :closable="false" class="dialog-alert" />
      <el-table v-loading="alertLoading" :data="alertItems" border stripe max-height="420">
        <template #empty><el-empty description="暂无告警" :image-size="60" /></template>
        <el-table-column label="等级" width="76" align="center">
          <template #default="{ row }">
            <el-tag :type="row.severity === 'P0' || row.severity === 'P1' ? 'danger' : (row.severity === 'P2' ? 'warning' : 'info')" effect="plain" size="small">{{ row.severity }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="title" label="标题" min-width="220" show-overflow-tooltip />
        <el-table-column label="发生时间" min-width="170">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="170" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" :disabled="alertAnalyzing" @click="analyzeAlert(row)">一键分析</el-button>
            <el-button link type="primary" :disabled="alertAnalyzing" @click="fillAlertToInput(row)">填入输入框</el-button>
          </template>
        </el-table-column>
      </el-table>
      <template #footer>
        <el-button @click="alertDialogOpen = false">关闭</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="logDialogOpen" title="录入日志内容" width="min(760px, 94vw)">
      <el-form label-position="top">
        <el-form-item label="日志来源">
          <el-input v-model="logSource" placeholder="例如 node-01 / /var/log/messages / dmesg" />
        </el-form-item>
        <el-form-item label="日志内容">
          <el-input v-model="logText" type="textarea" :rows="12" placeholder="粘贴需要分析的日志内容或报错堆栈" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="logDialogOpen = false">取消</el-button>
        <el-button @click="fillLogToInput">填入输入框</el-button>
        <el-button type="primary" @click="analyzeLog">一键分析</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="nodeDialogOpen" title="引用节点上下文" width="min(780px, 94vw)">
      <div class="node-picker-row">
        <span class="dialog-tip">选择节点后自动读取节点概览、最近采集结果与异常信息。</span>
        <el-button size="small" :loading="nodeLoading" @click="loadNodes">刷新节点</el-button>
      </div>
      <el-alert v-if="nodeError" :title="nodeError" type="error" show-icon :closable="false" class="dialog-alert" />
      <el-select
        v-model="selectedNodeId"
        filterable
        clearable
        :loading="nodeLoading"
        placeholder="请选择需要引用上下文的节点"
        class="node-select"
        @change="onNodeChange"
      >
        <el-option
          v-for="node in nodeList"
          :key="node.id"
          :label="`${node.hostname} · ${node.ip} · ${node.status === 'online' ? '在线' : node.status}`"
          :value="node.id"
        />
      </el-select>

      <div v-if="selectedNodeId" class="node-option-row">
        <span class="option-label">日志/事件时间范围</span>
        <el-select v-model.number="nodeWindowMinutes" size="small" class="window-select" @change="reloadNodeExtras">
          <el-option label="最近 15 分钟" :value="15" />
          <el-option label="最近 1 小时" :value="60" />
          <el-option label="最近 6 小时" :value="360" />
          <el-option label="最近 24 小时" :value="1440" />
        </el-select>
        <el-checkbox v-model="includeKernelEvents" @change="reloadNodeExtras">包含最近内核错误日志</el-checkbox>
        <el-checkbox v-model="includeRiskEvents" @change="reloadNodeExtras">包含最近风险事件</el-checkbox>
      </div>
      <div v-if="selectedNodeId" v-loading="nodeContextLoading" class="node-preview">
        <el-empty v-if="!nodeContext && !nodeContextLoading" description="未读取到节点上下文" :image-size="56" />
        <template v-else-if="nodeContext">
          <div class="node-preview-head">
            <div>
              <strong>{{ nodeContext.summary.hostname }}</strong>
              <span class="node-ip">{{ nodeContext.summary.ip }}</span>
              <el-tag type="info" effect="plain" size="small">集群 {{ nodeContext.summary.cluster_name || '—' }}</el-tag>
              <el-tag :type="nodeContext.summary.status === 'online' ? 'success' : 'warning'" effect="plain" size="small">
                {{ nodeContext.summary.status === 'online' ? '在线' : nodeContext.summary.status }}
              </el-tag>
            </div>
            <span class="node-collect-time">最近采集：{{ nodeContext.summary.last_collect_status === 'success' ? '成功' : (nodeContext.summary.last_collect_status || '未知') }} · {{ formatTime(nodeContext.summary.last_collect_at) }}</span>
          </div>
          <div class="node-metric-grid">
            <div class="node-metric-item">
              <span>CPU 使用</span>
              <strong>{{ nodeContext.summary.cpu_text }}</strong>
            </div>
            <div class="node-metric-item">
              <span>内存使用率</span>
              <strong>{{ nodeContext.summary.memory_text }}</strong>
            </div>
            <div class="node-metric-item">
              <span>最高文件系统</span>
              <strong>{{ nodeContext.summary.fs_text }}</strong>
            </div>
            <div class="node-metric-item">
              <span>服务状态</span>
              <strong>{{ nodeContext.summary.service_text }}</strong>
            </div>
            <div class="node-metric-item">
              <span>内核事件</span>
              <strong>{{ nodeContext.summary.kernel_text }}</strong>
            </div>
            <div class="node-metric-item">
              <span>活跃风险事件</span>
              <strong>{{ nodeContext.summary.risk_text }}</strong>
            </div>
          </div>
          <div class="node-option-row">
            <span class="dialog-tip">已生成 {{ nodeContext.char_count }} 字符，估算 {{ nodeContext.estimated_tokens }} Token；请选择“填入输入框”或“一键分析”。</span>
            <el-tag v-if="nodeContext.truncated" type="warning" effect="plain" size="small">已按长度上限裁剪</el-tag>
            <div class="evidence-tags">
              <el-tag v-for="item in nodeContext.evidence" :key="item" type="info" effect="plain" size="small">{{ item }}</el-tag>
            </div>
          </div>
        </template>
      </div>

      <template #footer>
        <el-button @click="nodeDialogOpen = false">取消</el-button>
        <el-button :disabled="!nodeContext || !store.canOperate" @click="confirmNodeContext('fill')">填入输入框</el-button>
        <el-button type="primary" :disabled="!nodeContext || isStreaming || !store.canOperate" @click="confirmNodeContext('analyze')">一键分析</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="knowledgeDialogOpen" title="引用知识库" width="min(860px, 94vw)">
      <div class="dialog-toolbar">
        <el-input v-model="knowledgeQuery" size="small" clearable placeholder="搜索标题、标签或正文" style="width: 260px" @keyup.enter="loadKnowledge" @clear="loadKnowledge" />
        <el-button size="small" :loading="knowledgeLoading" @click="loadKnowledge">搜索</el-button>
      </div>
      <el-alert v-if="knowledgeError" :title="knowledgeError" type="error" show-icon :closable="false" class="dialog-alert" />
      <el-table
        v-loading="knowledgeLoading"
        :data="knowledgeItems"
        border
        stripe
        max-height="380"
        @selection-change="onKnowledgeSelectionChange"
      >
        <template #empty>
          <el-empty description="暂无可用知识，请先到“知识库”页面新增" :image-size="60" />
        </template>
        <el-table-column type="selection" width="46" />
        <el-table-column label="标题" min-width="190">
          <template #default="{ row }">
            <div class="knowledge-row-title">{{ row.title }}</div>
            <div class="knowledge-row-tags">
              <el-tag type="info" effect="plain" size="small">{{ KNOWLEDGE_CATEGORY_LABELS[row.category] || row.category }}</el-tag>
              <el-tag v-for="tag in String(row.tags || '').split(/[,，]/).map((item) => item.trim()).filter(Boolean)" :key="tag" type="info" effect="plain" size="small">{{ tag }}</el-tag>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="正文摘要" min-width="320">
          <template #default="{ row }">
            <div class="knowledge-row-summary">{{ row.content }}</div>
          </template>
        </el-table-column>
      </el-table>
      <div class="dialog-tip knowledge-dialog-tip">已选择 {{ selectedKnowledge.length }} 条知识；仅所选内容会带入本次对话，单次最多引用 3 条。</div>
      <template #footer>
        <el-button @click="knowledgeDialogOpen = false">取消</el-button>
        <el-button :disabled="!selectedKnowledge.length || !store.canOperate" @click="confirmKnowledge('fill')">填入输入框</el-button>
        <el-button type="primary" :disabled="!selectedKnowledge.length || isStreaming || !store.canOperate" @click="confirmKnowledge('analyze')">一键分析</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import request from '../utils/request.js'
import { listNodes } from '../api/ops.js'
import { errorText, formatTime } from '../utils/contracts.js'
import { modelOptionText, modelSourceLabel } from '../utils/aiConfig.js'
import { renderMarkdownLite } from '../utils/aiPrototype.js'
import { useUserStore } from '../stores/user.js'
import {
  buildNodeContext as fetchNodeContext,
  createAiFeedback,
  getAiPolicy,
  listAiKnowledge,
  listAiModels,
  parseAiAttachment,
  saveAlertAnalysisNote,
  streamAiChat,
} from '../api/ai.js'

const SESSIONS_KEY = 'smartops.ai.sessions.v1'
const KNOWLEDGE_CATEGORY_LABELS = { runbook: '运维手册', case: '故障案例', vendor: '厂商文档', other: '其他' }
const router = useRouter()
const route = useRoute()
const store = useUserStore()
const models = ref([])
const loadingModels = ref(false)
const modelLoadError = ref('')
const selectedModelId = ref('')
const selectedReasoningEffort = ref('')
const policy = ref({ mask_sensitive: true, only_necessary_context: true, allow_upload: true, retain_history: true })
const sessions = ref(loadSessions())
const activeId = ref(sessions.value[0]?.id || '')
const composerText = ref('')
const composerAttachments = ref([])
const uploadError = ref('')
const messageListRef = ref(null)
const fileInputRef = ref(null)
const isStreaming = ref(false)
let streamAbort = null
let streamingMessage = null
let messageSeq = 0

const alertDialogOpen = ref(false)
const alertLoading = ref(false)
const alertError = ref('')
const alertItems = ref([])
const alertAnalyzing = ref(false)
const logDialogOpen = ref(false)
const logSource = ref('')
const logText = ref('')
const sessionKeyword = ref('')
const nodeDialogOpen = ref(false)
const nodeLoading = ref(false)
const nodeError = ref('')
const nodeList = ref([])
const selectedNodeId = ref('')
const nodeContext = ref(null)
const nodeContextLoading = ref(false)
const nodeWindowMinutes = ref(60)
const includeKernelEvents = ref(true)
const includeRiskEvents = ref(true)
const pendingAlert = ref(null)
const savingNoteId = ref(null)
const knowledgeDialogOpen = ref(false)
const knowledgeLoading = ref(false)
const knowledgeError = ref('')
const knowledgeQuery = ref('')
const knowledgeItems = ref([])
const selectedKnowledge = ref([])

const quickPrompts = [
  { title: '磁盘健康异常', desc: 'SMART 自检失败、RAID 降级排查', prompt: '请分析磁盘健康检查异常：SMART 自检失败，请给出原因判断、排查步骤和处置建议。' },
  { title: 'CPU 使用率过高', desc: '定位高负载进程与 IO 等待', prompt: '请分析 CPU 使用率过高告警，给出排查思路与处置建议。' },
  { title: '内核错误日志', desc: '分析新增 dmesg 错误的根因', prompt: '请分析以下内核错误日志，判断故障原因并给出处置建议：' },
  { title: '内存 ECC 错误', desc: 'EDAC 可纠正/不可纠正错误分析', prompt: '请分析内存 EDAC 纠错告警，说明风险与处置建议。' },
]

const selectedModel = computed(() => (
  models.value.find((item) => item.id === selectedModelId.value) || models.value[0] || null
))
const modelLabel = computed(() => modelOptionText(selectedModel.value))
const modelWarning = computed(() => {
  if (modelLoadError.value) return `模型配置加载失败：${modelLoadError.value}`
  if (loadingModels.value) return '正在加载模型配置…'
  if (!models.value.length) return '尚未配置可用模型，请前往“模型配置”添加模型。'
  const model = selectedModel.value
  if (!model) return '请选择需要使用的模型。'
  if (!model.base_url) return `模型“${model.name}”未填写服务地址，请前往“模型配置”完善。`
  if (model.mode === 'provider' && !model.has_api_key) {
    return `模型“${model.name}”未配置 API 密钥，调用可能失败；请前往“模型配置”完善。`
  }
  return ''
})
const reasoningEffortOptions = computed(() => {
  const model = selectedModel.value
  if (!model?.reasoning_param || !model?.reasoning_efforts) return []
  const options = []
  String(model.reasoning_efforts).split(/[,，]/).forEach((raw) => {
    const item = raw.trim()
    if (item && !options.includes(item)) options.push(item)
  })
  return options
})
const visionWarning = computed(() => {
  const model = selectedModel.value
  if (!model || model.supports_vision) return ''
  if (!composerAttachments.value.some((file) => file.kind === 'image')) return ''
  return '当前模型未开启图片输入，图片附件只会发送文件名提示，不会识别图片内容。'
})
watch(selectedModelId, () => {
  selectedReasoningEffort.value = ''
})
function modelOptionLabel(item) {
  return modelOptionText(item)
}

const activeSession = computed(() => sessions.value.find((item) => item.id === activeId.value) || null)
const displayMessages = computed(() => activeSession.value?.messages || [])
const canSend = computed(() => Boolean(composerText.value.trim() || composerAttachments.value.length))
const filteredSessions = computed(() => {
  const keyword = sessionKeyword.value.trim().toLowerCase()
  if (!keyword) return sessions.value
  return sessions.value.filter((item) => String(item.title || '').toLowerCase().includes(keyword))
})

function uid(prefix = 'm') {
  messageSeq += 1
  return `${prefix}_${Date.now().toString(36)}_${messageSeq}`
}
function shortTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  const now = new Date()
  const sameDay = date.toDateString() === now.toDateString()
  return sameDay
    ? date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
    : date.toLocaleDateString('zh-CN', { month: '2-digit', day: '2-digit' })
}
function formatSize(size = 0) {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}
function loadSessions() {
  try {
    const raw = localStorage.getItem(SESSIONS_KEY)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    if (!Array.isArray(parsed)) return []
    return parsed.map((session) => ({
      ...session,
      messages: (session.messages || []).map((message) => ({
        ...message,
        streaming: false,
        error: false,
        attachments: message.attachments || [],
      })),
    }))
  } catch {
    return []
  }
}
function persistSessions() {
  try {
    if (!policy.value.retain_history) {
      localStorage.removeItem(SESSIONS_KEY)
      return
    }
    const snapshot = sessions.value.map((session) => ({
      ...session,
      messages: session.messages.map((message) => ({
        ...message,
        streaming: false,
        attachments: (message.attachments || []).map((file) => ({
          id: file.id,
          name: file.name,
          size: file.size,
          kind: file.kind,
          dataUrl: undefined,
          text: undefined,
        })),
      })),
    }))
    localStorage.setItem(SESSIONS_KEY, JSON.stringify(snapshot))
  } catch {
    // 本地存储容量不足时忽略持久化，不影响当前会话使用
  }
}

async function loadModels() {
  loadingModels.value = true
  modelLoadError.value = ''
  try {
    const data = await listAiModels()
    models.value = Array.isArray(data) ? data : []
    if (!models.value.some((item) => item.id === selectedModelId.value)) {
      const fallback = models.value.find((item) => item.is_default) || models.value[0]
      selectedModelId.value = fallback?.id || ''
    }
  } catch (reason) {
    models.value = []
    selectedModelId.value = ''
    modelLoadError.value = errorText(reason)
  } finally {
    loadingModels.value = false
  }
}
async function loadPolicy() {
  try {
    const data = await getAiPolicy()
    Object.assign(policy.value, data || {})
  } catch {
    // 策略接口失败时使用默认策略，不影响页面基本使用
  }
}

function modelShortLabel() {
  const model = selectedModel.value
  if (!model) return '未配置模型'
  return model.name || modelSourceLabel(model)
}
function createSession(firstText = '') {
  const title = (firstText || '新对话').replace(/\s+/g, ' ').trim().slice(0, 20) || '新对话'
  const now = new Date().toISOString()
  const session = {
    id: uid('s'),
    title,
    modelId: selectedModelId.value,
    modelShort: modelShortLabel(),
    alertId: pendingAlert.value?.id || null,
    alertNo: pendingAlert.value?.alertNo || null,
    createdAt: now,
    updatedAt: now,
    messages: [],
  }
  sessions.value.unshift(session)
  activeId.value = session.id
  if (sessions.value.length > 20) sessions.value = sessions.value.slice(0, 20)
  return session
}
function ensureSession(firstText) {
  let session = sessions.value.find((item) => item.id === activeId.value)
  if (!session) session = createSession(firstText)
  return session
}
function newSession() {
  stopGenerating()
  activeId.value = ''
  composerText.value = ''
  composerAttachments.value = []
  uploadError.value = ''
  pendingAlert.value = null
}
function selectSession(id) {
  stopGenerating()
  activeId.value = id
  const session = sessions.value.find((item) => item.id === id)
  if (session?.modelId && models.value.some((item) => item.id === session.modelId)) {
    selectedModelId.value = session.modelId
  }
}
async function deleteSession(session) {
  try {
    await ElMessageBox.confirm(`确定删除会话“${session.title}”吗？`, '删除会话', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  if (streamingMessage && activeId.value === session.id) stopGenerating()
  sessions.value = sessions.value.filter((item) => item.id !== session.id)
  if (activeId.value === session.id) activeId.value = sessions.value[0]?.id || ''
  persistSessions()
}
function scrollToBottom() {
  nextTick(() => {
    const container = messageListRef.value
    if (container) container.scrollTop = container.scrollHeight
  })
}
function updateSessionTime(session) {
  session.updatedAt = new Date().toISOString()
  session.modelId = selectedModelId.value
  session.modelShort = modelShortLabel()
}

async function runChat(session, userMessage) {
  if (!selectedModel.value) {
    ElMessage.warning('请先在“模型配置”中添加并选择可用模型')
    return
  }
  const model = selectedModel.value
  const historyMessages = session.messages
    .filter((item) => item.id !== userMessage.id && item.content && !item.streaming && (item.role === 'user' || item.role === 'assistant'))
    .slice(-10)
    .map((item) => ({ role: item.role, content: item.content }))
  const apiMessages = [...historyMessages, { role: 'user', content: userMessage.content }]
  const apiAttachments = (userMessage.attachments || [])
    .slice(0, 5)
    .map((file) => ({
      name: file.name,
      kind: file.kind,
      ...(file.text ? { text: file.text } : {}),
      ...(file.kind === 'image' && model.supports_vision && file.dataUrl ? { image_data_url: file.dataUrl } : {}),
    }))
  const assistant = {
    id: uid('a'),
    role: 'assistant',
    content: '',
    reasoning: '',
    attachments: [],
    modelLabel: modelLabel.value,
    modelId: model.id,
    callId: null,
    createdAt: new Date().toISOString(),
    streaming: true,
    feedback: null,
    usage: null,
    latencyMs: null,
    masked: Boolean(policy.value.mask_sensitive),
    error: false,
  }
  session.messages.push(assistant)
  streamingMessage = assistant
  isStreaming.value = true
  updateSessionTime(session)
  scrollToBottom()
  const controller = new AbortController()
  streamAbort = controller
  try {
    await streamAiChat({
      modelId: model.id,
      messages: apiMessages,
      attachments: apiAttachments,
      sessionId: session.id,
      reasoningEffort: selectedReasoningEffort.value || undefined,
      signal: controller.signal,
      onEvent: (event, data) => {
        if (event === 'meta') {
          assistant.callId = data.call_id || assistant.callId
          assistant.masked = Boolean(data.masked)
          if (data.model_name) assistant.modelLabel = data.model_name
        } else if (event === 'reasoning') {
          const nextReasoning = `${assistant.reasoning || ''}${data.content || ''}`
          assistant.reasoning = nextReasoning.length > 20000 ? `${nextReasoning.slice(0, 20000)}\n…` : nextReasoning
          scrollToBottom()
        } else if (event === 'delta') {
          assistant.content += data.content || ''
          scrollToBottom()
        } else if (event === 'done') {
          if (data.content) assistant.content = data.content
          assistant.callId = data.call_id || assistant.callId
          assistant.usage = data.usage || null
          assistant.latencyMs = data.latency_ms || null
          assistant.streaming = false
        } else if (event === 'error') {
          assistant.error = true
          assistant.content = `模型调用失败：${data.detail || '请检查模型配置与网络连接'}`
          assistant.streaming = false
          ElMessage.error(data.detail || '模型调用失败')
        }
      },
    })
  } catch (reason) {
    if (reason?.name === 'AbortError') {
      if (!assistant.content) assistant.content = '已停止生成'
      else assistant.content += '\n\n已停止生成'
    } else {
      assistant.error = true
      assistant.content = `模型调用失败：${reason?.message || '请检查模型配置与网络连接'}`
      ElMessage.error(reason?.message || '模型调用失败')
    }
  } finally {
    assistant.streaming = false
    if (streamingMessage === assistant) streamingMessage = null
    if (streamAbort === controller) streamAbort = null
    isStreaming.value = false
    updateSessionTime(session)
    persistSessions()
    scrollToBottom()
  }
}

async function send() {
  if (isStreaming.value || !canSend.value) return
  if (!store.canOperate) {
    ElMessage.warning('当前账号为只读权限，不能发起智能分析')
    return
  }
  if (!selectedModel.value) {
    ElMessage.warning('请先在“模型配置”中添加并选择可用模型')
    return
  }
  const text = composerText.value.trim()
  const attachments = composerAttachments.value.map((file) => ({ ...file }))
  const session = ensureSession(text || attachments[0]?.name || '附件分析')
  if (pendingAlert.value) {
    session.alertId = pendingAlert.value.id
    session.alertNo = pendingAlert.value.alertNo || pendingAlert.value.id
    pendingAlert.value = null
  }
  const userMessage = {
    id: uid('u'),
    role: 'user',
    content: text || `请分析附件：${attachments.map((file) => file.name).join('、')}`,
    attachments,
    createdAt: new Date().toISOString(),
  }
  session.messages.push(userMessage)
  if (session.messages.filter((item) => item.role === 'user').length === 1) {
    session.title = (userMessage.content || session.title).replace(/\s+/g, ' ').trim().slice(0, 20)
  }
  composerText.value = ''
  composerAttachments.value = []
  uploadError.value = ''
  await runChat(session, userMessage)
}
function onComposerKeydown(event) {
  if (event.key !== 'Enter' || event.shiftKey || event.isComposing || event.keyCode === 229) return
  event.preventDefault()
  if (!isStreaming.value && store.canOperate) send()
}
function sendQuickPrompt(prompt) {
  if (isStreaming.value) return
  if (!store.canOperate) {
    ElMessage.warning('当前账号为只读权限，不能发起智能分析')
    return
  }
  composerText.value = prompt
  send()
}
async function regenerate() {
  if (isStreaming.value) return
  if (!store.canOperate) {
    ElMessage.warning('当前账号为只读权限，不能重新生成')
    return
  }
  const session = activeSession.value
  if (!session) return
  const lastAssistantIndex = [...session.messages].reverse().findIndex((item) => item.role === 'assistant')
  if (lastAssistantIndex < 0) return
  const index = session.messages.length - 1 - lastAssistantIndex
  const previousUsers = session.messages.slice(0, index).filter((item) => item.role === 'user')
  const lastUser = previousUsers[previousUsers.length - 1]
  if (!lastUser) return
  session.messages.splice(index, 1)
  await runChat(session, lastUser)
}
function isLastAssistant(message) {
  const messages = displayMessages.value
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    if (messages[index].role === 'assistant') return messages[index].id === message.id
  }
  return false
}
async function copyMessage(message) {
  try {
    await navigator.clipboard.writeText(message.content)
    ElMessage.success('已复制分析内容')
  } catch {
    ElMessage.warning('当前浏览器不支持自动复制，请手动选择文本复制')
  }
}
async function setFeedback(message, value) {
  const next = message.feedback === value ? null : value
  if (!next) {
    message.feedback = null
    persistSessions()
    return
  }
  try {
    await createAiFeedback({
      call_id: message.callId || undefined,
      model_id: message.modelId || selectedModel.value?.id,
      session_id: activeSession.value?.id,
      message_id: message.id,
      rating: next,
    })
    message.feedback = next
    persistSessions()
    ElMessage.success('反馈已记录')
  } catch (reason) {
    ElMessage.error(errorText(reason))
  }
}

async function saveToAlertNote(message) {
  const session = activeSession.value
  if (!session?.alertId) {
    ElMessage.warning('当前会话未关联告警，无法保存到告警备注')
    return
  }
  if (!store.canOperate) {
    ElMessage.warning('当前账号为只读权限，不能修改告警备注')
    return
  }
  const text = String(message.content || '')
    .replace(/[#>*`]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 460)
  if (!text) {
    ElMessage.warning('当前回答暂无可保存的内容')
    return
  }
  savingNoteId.value = message.id
  try {
    await saveAlertAnalysisNote(session.alertId, {
      note: text,
      ...(message.callId ? { call_id: message.callId } : {}),
    })
    ElMessage.success(`已保存到告警 ${session.alertNo || session.alertId} 的确认备注`)
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    savingNoteId.value = null
  }
}

async function loadKnowledge() {
  knowledgeLoading.value = true
  knowledgeError.value = ''
  try {
    const keyword = knowledgeQuery.value.trim()
    const data = await listAiKnowledge(keyword ? { keyword } : {})
    knowledgeItems.value = Array.isArray(data) ? data.filter((item) => item.enabled) : []
  } catch (reason) {
    knowledgeItems.value = []
    knowledgeError.value = errorText(reason)
  } finally {
    knowledgeLoading.value = false
  }
}
function openKnowledgeDialog() {
  knowledgeDialogOpen.value = true
  selectedKnowledge.value = []
  loadKnowledge()
}
function onKnowledgeSelectionChange(rows) {
  selectedKnowledge.value = rows || []
}
function buildKnowledgeContext(rows) {
  return rows.slice(0, 3).map((item) => {
    const category = KNOWLEDGE_CATEGORY_LABELS[item.category] || item.category || '知识'
    const plainContent = String(item.content || '').replace(/!\[([^\]]*)\]\(data:image\/[^)]+\)/g, '[图片：$1]')
    return `【知识库 - ${item.title} · ${category}】\n${plainContent}`
  }).join('\n\n').slice(0, 12000)
}
async function confirmKnowledge(mode) {
  if (!selectedKnowledge.value.length) {
    ElMessage.warning('请先选择需要引用的知识条目')
    return
  }
  if (!store.canOperate) {
    ElMessage.warning('当前账号为只读权限，不能发起智能分析')
    return
  }
  if (mode === 'analyze' && isStreaming.value) return
  const context = buildKnowledgeContext(selectedKnowledge.value)
  knowledgeDialogOpen.value = false
  const prefix = composerText.value.trim() ? `${composerText.value.trim()}\n\n` : ''
  if (mode === 'analyze') {
    composerText.value = `${prefix}请结合以下知识库内容分析问题，并说明引用了哪些知识依据：\n${context}`
    await send()
  } else {
    composerText.value = `${prefix}请结合以下知识库内容分析：\n${context}`
  }
}

function triggerUpload() {
  if (!policy.value.allow_upload) {
    ElMessage.warning('已在模型配置中关闭附件上传')
    return
  }
  if (!store.canOperate) {
    ElMessage.warning('当前账号为只读权限，不能上传附件')
    return
  }
  fileInputRef.value?.click()
}
function onFileChange(event) {
  addFiles(Array.from(event.target.files || []))
  event.target.value = ''
}
function onDrop(event) {
  const files = Array.from(event.dataTransfer?.files || [])
  if (files.length) addFiles(files)
}
function onPaste(event) {
  const files = Array.from(event.clipboardData?.files || [])
  if (files.length) {
    event.preventDefault()
    addFiles(files)
  }
}
function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result || ''))
    reader.onerror = () => reject(new Error('read failed'))
    reader.readAsDataURL(file)
  })
}
async function readFileAsBase64(file) {
  const dataUrl = await readFileAsDataUrl(file)
  const index = dataUrl.indexOf(',')
  return index >= 0 ? dataUrl.slice(index + 1) : dataUrl
}
function onChunkChange(file) {
  const chunk = file.chunks?.[file.chunkIndex]
  if (chunk) file.text = chunk.text
}
async function addFiles(files) {
  uploadError.value = ''
  if (!policy.value.allow_upload) {
    ElMessage.warning('已在模型配置中关闭附件上传')
    return
  }
  if (!store.canOperate) {
    ElMessage.warning('当前账号为只读权限，不能上传附件')
    return
  }
  for (const file of files) {
    if (composerAttachments.value.length >= 5) {
      uploadError.value = '一次最多添加 5 个附件，请先移除不需要的附件。'
      break
    }
    if (file.size > 10 * 1024 * 1024) {
      uploadError.value = `附件“${file.name}”超过 10MB，已跳过。`
      continue
    }
    const isImage = file.type.startsWith('image/')
    const isDoc = !isImage && /\.(pdf|docx)$/i.test(file.name)
    const isText = !isImage && !isDoc && (
      file.type.startsWith('text/') ||
      /\.(txt|log|json|md|csv|conf|ya?ml)$/i.test(file.name)
    )
    if (!isImage && !isText && !isDoc) {
      uploadError.value = `附件“${file.name}”类型暂不支持解析，请上传图片、日志、TXT、JSON、Markdown、PDF 或 DOCX。`
      continue
    }
    if (isDoc && file.size > 5 * 1024 * 1024) {
      uploadError.value = `文档“${file.name}”超过 5MB 解析上限，已跳过。`
      continue
    }
    const attachment = {
      id: uid('f'),
      name: file.name,
      size: file.size,
      kind: isImage ? 'image' : 'text',
      dataUrl: '',
      text: '',
      chunks: [],
      chunkIndex: 0,
    }
    try {
      if (isImage) {
        attachment.dataUrl = await readFileAsDataUrl(file)
      } else {
        if (file.size > 5 * 1024 * 1024) {
          uploadError.value = `附件“${file.name}”超过 5MB 解析上限，已跳过。`
          continue
        }
        const parsed = await parseAiAttachment({
          name: file.name,
          content_base64: await readFileAsBase64(file),
        })
        const chunks = parsed.chunks || []
        if (!chunks.length) {
          uploadError.value = `附件“${file.name}”未解析到可读文本：${parsed.note || '内容为空'}`
          continue
        }
        attachment.chunks = chunks
        attachment.totalChars = parsed.total_chars
        attachment.chunkIndex = Math.min(Math.max(parsed.recommended_chunk || 0, 0), chunks.length - 1)
        attachment.text = chunks[attachment.chunkIndex]?.text || ''
        attachment.parseNote = parsed.note || ''
        if (parsed.note && chunks.length > 1) {
          ElMessage.info(`“${file.name}”${parsed.note}`)
        }
      }
    } catch (reason) {
      uploadError.value = `附件“${file.name}”解析失败：${errorText(reason)}`
      continue
    }
    composerAttachments.value.push(attachment)
  }
}
function removeAttachment(id) {
  composerAttachments.value = composerAttachments.value.filter((file) => file.id !== id)
}

function buildAlertContext(row, detail) {
  const lines = [
    '【告警信息】',
    `告警编号：${row.alert_no || row.id || '—'}`,
    `标题：${row.title || '—'}`,
    `等级：${row.severity || '—'}`,
    `集群ID：${row.cluster_id ?? '—'}`,
    `节点ID：${row.node_id ?? '—'}`,
    `创建时间：${formatTime(row.created_at)}`,
  ]
  if (detail && typeof detail === 'object') {
    const rest = { ...detail }
    delete rest.ack_by
    delete rest.ack_note
    lines.push(`详情：${JSON.stringify(rest, null, 2).slice(0, 2400)}`)
  }
  return lines.join('\n')
}
async function loadAlerts() {
  alertLoading.value = true
  alertError.value = ''
  try {
    const data = await request({ url: '/alerts', params: { page: 1, page_size: 20 }, loading: false, silent: true })
    alertItems.value = Array.isArray(data) ? data : (data?.items || [])
  } catch (reason) {
    alertItems.value = []
    alertError.value = errorText(reason)
  } finally {
    alertLoading.value = false
  }
}
function openAlertDialog() {
  alertDialogOpen.value = true
  loadAlerts()
}
async function fetchAlertContext(row) {
  let detail = null
  try {
    detail = await request({ url: `/alerts/${row.id}`, loading: false, silent: true })
  } catch {
    detail = null
  }
  return buildAlertContext(row, detail)
}
async function analyzeAlert(row) {
  if (alertAnalyzing.value || isStreaming.value) return
  if (!store.canOperate) {
    ElMessage.warning('当前账号为只读权限，不能发起智能分析')
    return
  }
  alertAnalyzing.value = true
  try {
    const context = await fetchAlertContext(row)
    pendingAlert.value = { id: row.id, alertNo: row.alert_no || row.id }
    alertDialogOpen.value = false
    composerText.value = `请分析以下告警信息，给出可能原因、影响范围、排查步骤和处置建议：\n${context}`
    await send()
  } finally {
    alertAnalyzing.value = false
  }
}
async function fillAlertToInput(row) {
  if (alertAnalyzing.value) return
  alertAnalyzing.value = true
  try {
    const context = await fetchAlertContext(row)
    pendingAlert.value = { id: row.id, alertNo: row.alert_no || row.id }
    const prefix = composerText.value.trim() ? `${composerText.value.trim()}\n\n` : ''
    composerText.value = `${prefix}请分析以下告警信息：\n${context}`
    alertDialogOpen.value = false
  } finally {
    alertAnalyzing.value = false
  }
}
function openLogDialog() {
  logSource.value = ''
  logText.value = ''
  logDialogOpen.value = true
}
function fillLogToInput() {
  if (!logText.value.trim()) {
    ElMessage.warning('请先粘贴日志内容')
    return
  }
  const source = logSource.value.trim() ? `【日志来源：${logSource.value.trim()}】\n` : ''
  const prefix = composerText.value.trim() ? `${composerText.value.trim()}\n\n` : ''
  composerText.value = `${prefix}请分析以下日志内容：\n${source}${logText.value.trim()}`
  logDialogOpen.value = false
}
async function analyzeLog() {
  if (!logText.value.trim()) {
    ElMessage.warning('请先粘贴日志内容')
    return
  }
  if (!store.canOperate) {
    ElMessage.warning('当前账号为只读权限，不能发起智能分析')
    return
  }
  const source = logSource.value.trim() ? `【日志来源：${logSource.value.trim()}】\n` : ''
  composerText.value = `请分析以下日志内容，判断异常原因并给出排查步骤和处置建议：\n${source}${logText.value.trim()}`
  logDialogOpen.value = false
  await send()
}
function goSettings() {
  router.push('/ai-settings')
}
function stopGenerating() {
  if (streamAbort) {
    streamAbort.abort()
  } else if (streamingMessage) {
    streamingMessage.streaming = false
    streamingMessage = null
    isStreaming.value = false
  }
}
function exportSession() {
  const session = activeSession.value
  if (!session?.messages?.length) {
    ElMessage.warning('当前会话暂无可导出的内容')
    return
  }
  const lines = [
    `# ${session.title}`,
    '',
    `导出时间：${new Date().toLocaleString('zh-CN')}`,
    `使用模型：${modelLabel.value}`,
    '',
  ]
  session.messages.forEach((message) => {
    lines.push(`## ${message.role === 'user' ? '我的问题' : '智能分析'}`)
    if (message.attachments?.length) {
      lines.push(`附件：${message.attachments.map((file) => file.name).join('、')}`)
    }
    lines.push(message.content || '')
    lines.push('')
  })
  const safeTitle = String(session.title || '智能分析').replace(/[\\/:*?"<>|]/g, '_').slice(0, 30)
  const stamp = new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')
  const blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = `智能分析_${safeTitle}_${stamp}.md`
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
  ElMessage.success('分析记录已导出为 Markdown 文件')
}

async function loadNodes() {
  nodeLoading.value = true
  nodeError.value = ''
  try {
    const data = await listNodes({ page: 1, page_size: 50 })
    nodeList.value = Array.isArray(data) ? data : (data?.items || [])
  } catch (reason) {
    nodeList.value = []
    nodeError.value = errorText(reason)
  } finally {
    nodeLoading.value = false
  }
}
function openNodeDialog() {
  nodeDialogOpen.value = true
  if (!nodeList.value.length && !nodeLoading.value) loadNodes()
}
async function onNodeChange(nodeId) {
  nodeContext.value = null
  if (!nodeId) return
  await loadNodeContext()
}
async function loadNodeContext() {
  if (!selectedNodeId.value) return
  nodeContextLoading.value = true
  nodeError.value = ''
  try {
    nodeContext.value = await fetchNodeContext(selectedNodeId.value, {
      window_minutes: nodeWindowMinutes.value,
      include_kernel_events: includeKernelEvents.value,
      include_risk_events: includeRiskEvents.value,
      max_chars: 8000,
    })
  } catch (reason) {
    nodeContext.value = null
    nodeError.value = errorText(reason)
  } finally {
    nodeContextLoading.value = false
  }
}
function reloadNodeExtras() {
  if (selectedNodeId.value) loadNodeContext()
}
async function confirmNodeContext(mode) {
  const context = nodeContext.value?.text
  if (!context) {
    ElMessage.warning('请先选择节点并等待上下文生成完成')
    return
  }
  if (mode === 'analyze' && isStreaming.value) return
  if (!store.canOperate) {
    ElMessage.warning('当前账号为只读权限，不能发起智能分析')
    return
  }
  nodeDialogOpen.value = false
  const prefix = composerText.value.trim() ? `${composerText.value.trim()}\n\n` : ''
  if (mode === 'analyze') {
    composerText.value = `${prefix}请结合以下节点实时上下文分析该节点运行状况、潜在风险，并给出排查步骤和处置建议：\n${context}`
    await send()
  } else {
    composerText.value = `${prefix}请分析以下节点上下文：\n${context}`
  }
}

async function applyRouteContext() {
  const nodeId = Number(route.query.node_id)
  if (Number.isInteger(nodeId) && nodeId > 0) {
    nodeDialogOpen.value = true
    if (!nodeList.value.length) await loadNodes()
    selectedNodeId.value = nodeId
    await loadNodeContext()
  }
  const alertId = Number(route.query.alert_id)
  if (Number.isInteger(alertId) && alertId > 0) {
    try {
      const detail = await request({ url: `/alerts/${alertId}`, loading: false, silent: true })
      const context = buildAlertContext(detail, detail)
      pendingAlert.value = { id: alertId, alertNo: detail.alert_no || alertId }
      composerText.value = `请分析以下告警信息，给出可能原因、影响范围、排查步骤和处置建议：\n${context}`
      if (route.query.auto === '1' && store.canOperate && selectedModel.value && !isStreaming.value) {
        await send()
      }
    } catch (reason) {
      ElMessage.error(`加载告警上下文失败：${errorText(reason)}`)
    }
  }
}

onMounted(async () => {
  loadPolicy()
  await loadModels()
  if (activeId.value && !sessions.value.some((item) => item.id === activeId.value)) {
    activeId.value = sessions.value[0]?.id || ''
  }
  await applyRouteContext()
})
onBeforeUnmount(() => {
  if (streamAbort) streamAbort.abort()
})
</script>

<style scoped>
.ai-analysis-page {
  display: flex;
  height: calc(100vh - 100px);
  min-height: 620px;
  margin: -20px;
  background: #f5f7fa;
  --el-color-success: #00b42a;
  --el-color-warning: #ff7d00;
  --el-color-danger: #f53f3f;
}
.session-panel {
  width: 248px;
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  background: #ffffff;
  border-right: 1px solid #e5eaf1;
}
.session-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 14px 12px;
  color: #1d2129;
  font-size: 14px;
  font-weight: 600;
  border-bottom: 1px solid #eef1f6;
}
.session-search { padding: 8px 10px 0; }
.session-list {
  flex: 1;
  overflow-y: auto;
  padding: 8px;
}
.session-item {
  position: relative;
  padding: 10px 10px 10px 12px;
  margin-bottom: 6px;
  border-radius: 8px;
  border: 1px solid transparent;
  cursor: pointer;
  transition: background 0.15s ease, border-color 0.15s ease;
}
.session-item:hover { background: #f5f8fc; }
.session-item.active { background: #eef5ff; border-color: #c9defc; }
.session-title {
  color: #1d2129;
  font-size: 13px;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  padding-right: 34px;
}
.session-meta { margin-top: 5px; color: #86909c; font-size: 12px; }
.session-delete { position: absolute; top: 8px; right: 6px; opacity: 0; transition: opacity 0.15s ease; }
.session-item:hover .session-delete { opacity: 1; }
.session-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 10px 12px;
  border-top: 1px solid #eef1f6;
  color: #86909c;
  font-size: 12px;
}
.session-foot span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

.chat-panel {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  background: #f5f7fa;
}
.chat-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 12px 20px;
  background: #ffffff;
  border-bottom: 1px solid #e5eaf1;
}
.chat-title h3 { margin: 0; color: #1d2129; font-size: 16px; font-weight: 600; }
.chat-title span { display: block; margin-top: 3px; color: #86909c; font-size: 12px; }
.chat-controls { display: flex; align-items: center; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
.model-select { width: 280px; }
.reasoning-select { width: 150px; }
.chat-body {
  flex: 1;
  overflow-y: auto;
  padding: 20px 24px 12px;
}
.welcome {
  max-width: 780px;
  margin: 24px auto 0;
  text-align: center;
}
.welcome-badge {
  display: inline-block;
  padding: 4px 12px;
  border-radius: 999px;
  background: #eaf3ff;
  color: #2f6fde;
  font-size: 12px;
}
.welcome h2 { margin: 14px 0 8px; color: #1d2129; font-size: 22px; }
.welcome p { margin: 0 auto; max-width: 620px; color: #6b7785; font-size: 14px; line-height: 1.7; }
.quick-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 22px;
  text-align: left;
}
.quick-card {
  padding: 14px 16px;
  background: #ffffff;
  border: 1px solid #e5eaf1;
  border-radius: 10px;
  cursor: pointer;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
.quick-card:hover { border-color: #8fc0ff; box-shadow: 0 4px 14px rgba(47, 111, 222, 0.08); }
.quick-title { color: #1d2129; font-size: 14px; font-weight: 600; }
.quick-desc { margin-top: 5px; color: #86909c; font-size: 12px; line-height: 1.5; }
.welcome-actions { display: flex; flex-wrap: wrap; justify-content: center; gap: 10px; margin-top: 20px; }

.message-list { max-width: 920px; margin: 0 auto; }
.message-row { display: flex; gap: 10px; margin-bottom: 18px; }
.message-row.user { flex-direction: row-reverse; }
.avatar {
  flex-shrink: 0;
  width: 32px;
  height: 32px;
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #eaf3ff;
  color: #2f6fde;
  font-size: 12px;
  font-weight: 600;
}
.message-row.user .avatar { background: #142238; color: #ffffff; }
.message-main { min-width: 0; max-width: min(760px, 86%); }
.message-row.user .message-main { display: flex; flex-direction: column; align-items: flex-end; }
.bubble {
  padding: 10px 14px;
  border-radius: 10px;
  font-size: 14px;
  line-height: 1.65;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.user-bubble { background: #2f6fde; color: #ffffff; }
.ai-bubble { background: #ffffff; color: #1d2129; border: 1px solid #e5eaf1; white-space: normal; }
.message-attachments { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 6px; }
.attachment-image { width: 124px; height: 86px; object-fit: cover; border-radius: 8px; border: 1px solid #e5eaf1; }
.attachment-chip { padding: 4px 8px; border-radius: 6px; background: #eef3fa; color: #4e5969; font-size: 12px; }
.ai-bubble.error-bubble { border-color: #ffc9c9; background: #fff6f6; }
.reasoning-box { margin-bottom: 8px; padding: 6px 10px; border-radius: 6px; background: #f7f9fc; border: 1px solid #e5eaf1; color: #6b7785; font-size: 12px; }
.reasoning-box summary { cursor: pointer; user-select: none; color: #4e5969; font-weight: 500; }
.reasoning-text { margin-top: 6px; max-height: 220px; overflow-y: auto; white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.6; color: #6b7785; }
.knowledge-row-title { color: #1d2129; font-size: 13px; font-weight: 500; line-height: 1.5; }
.knowledge-row-tags { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 5px; }
.knowledge-row-summary { color: #4e5969; font-size: 12px; line-height: 1.6; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.knowledge-dialog-tip { margin-top: 10px; }
.ai-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px solid #f0f2f5;
  color: #86909c;
  font-size: 12px;
}
.message-actions { display: flex; align-items: center; gap: 2px; margin-top: 4px; }

.markdown-body h4 { margin: 12px 0 6px; color: #1d2129; font-size: 14px; }
.markdown-body h3 { margin: 12px 0 6px; color: #1d2129; font-size: 15px; }
.markdown-body p { margin: 4px 0; }
.markdown-body .md-gap { height: 6px; }
.markdown-body code { padding: 1px 5px; border-radius: 4px; background: #f2f4f8; color: #c7254e; font-size: 12px; word-break: break-all; }
.markdown-body blockquote { margin: 8px 0; padding: 8px 12px; border-left: 3px solid #ffb454; background: #fff9ef; color: #7a5a18; border-radius: 4px; font-size: 13px; }
.markdown-body .md-bullet { padding-left: 4px; color: #4e5969; }
.markdown-body .md-step { padding-left: 2px; color: #4e5969; }
.typing-row { display: flex; align-items: center; gap: 4px; color: #6b7785; font-size: 13px; padding: 4px 0; }
.typing-row i { width: 4px; height: 4px; border-radius: 50%; background: #86909c; display: inline-block; animation: blink 1.2s infinite ease-in-out; }
.typing-row i:nth-child(3) { animation-delay: 0.2s; }
.typing-row i:nth-child(4) { animation-delay: 0.4s; }
@keyframes blink { 0%, 80%, 100% { opacity: 0.2; } 40% { opacity: 1; } }

.composer-area { padding: 8px 24px 16px; background: #f5f7fa; }
.model-warning {
  max-width: 920px;
  margin: 0 auto 8px;
  padding: 7px 12px;
  border-radius: 6px;
  background: #fff7e8;
  color: #b25a00;
  font-size: 12px;
}
.composer {
  max-width: 920px;
  margin: 0 auto;
  padding: 10px 12px;
  background: #ffffff;
  border: 1px solid #dce3ed;
  border-radius: 12px;
  box-shadow: 0 4px 16px rgba(28, 50, 82, 0.05);
}
.attachment-bar { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 8px; }
.attachment-preview { position: relative; display: flex; align-items: center; }
.attachment-preview img { width: 64px; height: 48px; object-fit: cover; border-radius: 6px; border: 1px solid #e5eaf1; }
.file-preview { display: flex; flex-direction: column; max-width: 240px; padding: 5px 24px 5px 8px; border-radius: 6px; background: #f2f5fa; }
.chunk-select { width: 190px; margin-top: 4px; }
.file-name { color: #4e5969; font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.file-size { color: #86909c; font-size: 11px; }
.remove-attachment {
  position: absolute;
  top: -6px;
  right: -6px;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  border: none;
  background: #4e5969;
  color: #ffffff;
  font-size: 13px;
  line-height: 18px;
  cursor: pointer;
  padding: 0;
}
.composer-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 8px; }
.tool-left, .tool-right { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.hidden-file-input { display: none; }
.engine-chip { color: #86909c; font-size: 12px; margin-right: 2px; }
.dialog-toolbar { display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; }
.dialog-tip { color: #86909c; font-size: 12px; }
.dialog-alert { margin-bottom: 10px; }
.avatar { user-select: none; }

.node-picker-row { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 10px; }
.node-select { width: 100%; }
.node-preview { margin-top: 14px; padding: 12px 14px; border: 1px solid #e5eaf1; border-radius: 10px; background: #fafcff; min-height: 120px; }
.node-preview-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.node-preview-head strong { color: #1d2129; font-size: 15px; margin-right: 8px; }
.node-ip { color: #4e5969; font-size: 13px; margin-right: 8px; }
.node-preview-head .el-tag { margin-right: 6px; }
.node-collect-time { color: #86909c; font-size: 12px; }
.node-metric-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin-top: 12px; }
.node-metric-item { padding: 8px 10px; border-radius: 8px; background: #ffffff; border: 1px solid #eef1f6; }
.node-metric-item span { display: block; color: #86909c; font-size: 12px; }
.node-metric-item strong { display: block; margin-top: 4px; color: #1d2129; font-size: 13px; font-weight: 500; line-height: 1.5; word-break: break-word; }
.node-option-row { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; margin-top: 12px; }
.option-label { color: #4e5969; font-size: 13px; }
.window-select { width: 140px; }
.evidence-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; width: 100%; }

@media (max-width: 1100px) {
  .session-panel { width: 200px; }
  .quick-grid { grid-template-columns: 1fr; }
}
@media (max-width: 780px) {
  .session-panel { display: none; }
  .ai-analysis-page { margin: -12px; }
  .composer-area, .chat-body { padding-left: 12px; padding-right: 12px; }
}
</style>
