<template>
  <div class="ai-knowledge-page">
    <div class="page-header">
      <div>
        <h2 class="page-title">知识库</h2>
        <p class="page-subtitle">沉淀运维手册、历史故障案例与厂商文档，供智能分析按需引用；不会自动随对话外发</p>
      </div>
      <div class="header-actions">
        <el-button :loading="loading" @click="loadList">刷新</el-button>
        <el-button type="primary" :disabled="!store.canOperate" @click="openCreate">新增知识</el-button>
      </div>
    </div>

    <el-card shadow="never" class="filter-card">
      <el-form inline @submit.prevent="search">
        <el-form-item label="关键字">
          <el-input v-model="keyword" clearable placeholder="标题、标签或正文" style="width: 240px" @keyup.enter="search" />
        </el-form-item>
        <el-form-item label="分类">
          <el-select v-model="category" clearable placeholder="全部分类" style="width: 160px">
            <el-option v-for="item in CATEGORY_OPTIONS" :key="item.value" :label="item.label" :value="item.value" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" native-type="submit" :loading="loading">查询</el-button>
          <el-button @click="reset">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-alert v-if="error" :title="error" type="error" show-icon :closable="false" class="page-alert" />

    <el-card shadow="never" class="table-card">
      <el-table v-loading="loading" :data="items" border stripe>
        <template #empty><el-empty description="暂无知识条目，可新增运维手册或历史案例" /></template>
        <el-table-column label="标题" min-width="260">
          <template #default="{ row }">
            <div class="knowledge-title">
              {{ row.title }}
              <el-tag :type="categoryTagType(row.category)" effect="plain" size="small" class="category-tag">{{ categoryLabel(row.category) }}</el-tag>
            </div>
            <div class="knowledge-tags" v-if="row.tags">
              <el-tag v-for="tag in splitTags(row.tags)" :key="tag" type="info" effect="plain" size="small">{{ tag }}</el-tag>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="内容摘要" min-width="320">
          <template #default="{ row }">
            <div class="knowledge-summary">{{ knowledgeSummary(row.content) }}</div>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="86" align="center">
          <template #default="{ row }">
            <el-tag :type="row.enabled ? 'success' : 'info'" effect="plain" size="small">{{ row.enabled ? '启用' : '停用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="更新时间" min-width="165">
          <template #default="{ row }">{{ formatTime(row.updated_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="150" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openView(row)">查看</el-button>
            <el-button link type="primary" :disabled="!store.canOperate" @click="openEdit(row)">编辑</el-button>
            <el-button link type="danger" :disabled="!store.canOperate" @click="remove(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
      <div class="table-foot">共 {{ items.length }} 条知识；智能分析中可通过“引用知识库”手动选择需要带入的内容。</div>
    </el-card>

    <el-dialog v-model="dialogOpen" :title="editingId ? '编辑知识' : '新增知识'" width="min(760px, 94vw)" :close-on-click-modal="false">
      <el-form ref="formRef" :model="form" :rules="formRules" label-position="top">
        <el-form-item label="标题" prop="title">
          <el-input v-model="form.title" maxlength="120" placeholder="例如：磁盘 SMART 自检失败处置手册" />
        </el-form-item>
        <div class="form-row">
          <el-form-item label="分类" prop="category">
            <el-select v-model="form.category" class="full-width">
              <el-option v-for="item in CATEGORY_OPTIONS" :key="item.value" :label="item.label" :value="item.value" />
            </el-select>
          </el-form-item>
          <el-form-item label="标签">
            <el-input v-model="form.tags" maxlength="255" placeholder="例如：磁盘,RAID,硬件" />
          </el-form-item>
        </div>
        <el-form-item label="正文内容" prop="content">
          <div class="content-actions">
            <el-button size="small" :loading="docParsing" :disabled="!store.canOperate" @click="triggerDocUpload">上传文档</el-button>
            <el-button size="small" :disabled="!store.canOperate" @click="triggerImageUpload">插入图片</el-button>
            <span class="content-hint">支持 TXT、日志、Markdown、PDF、DOCX 导入；正文可直接粘贴截图</span>
            <input
              ref="docInputRef"
              class="hidden-input"
              type="file"
              accept=".txt,.log,.json,.md,.csv,.conf,.yaml,.yml,.pdf,.docx"
              @change="onDocChange"
            />
            <input
              ref="imageInputRef"
              class="hidden-input"
              type="file"
              accept="image/*"
              @change="onImageChange"
            />
          </div>
          <el-input
            ref="contentInputRef"
            v-model="form.content"
            type="textarea"
            :rows="12"
            maxlength="300000"
            show-word-limit
            placeholder="填写排查步骤、判断依据、处置方案、验证方式或厂商注意事项；可直接粘贴截图"
            @paste="onContentPaste"
          />
        </el-form-item>
        <div v-if="form.content" class="content-preview">
          <div class="preview-label">正文预览</div>
          <div class="preview-body markdown-body" v-html="renderMarkdownLite(form.content)"></div>
        </div>
        <el-form-item label="启用状态">
          <el-switch v-model="form.enabled" active-text="启用" inactive-text="停用" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogOpen = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">{{ editingId ? '保存修改' : '新增知识' }}</el-button>
      </template>
    </el-dialog>

    <el-drawer v-model="viewOpen" :title="viewItem?.title || '知识详情'" size="560px">
      <template v-if="viewItem">
        <div class="view-meta">
          <el-tag :type="categoryTagType(viewItem.category)" effect="plain" size="small">{{ categoryLabel(viewItem.category) }}</el-tag>
          <template v-if="viewItem.tags">
            <el-tag v-for="tag in splitTags(viewItem.tags)" :key="tag" type="info" effect="plain" size="small">{{ tag }}</el-tag>
          </template>
          <span class="view-time">更新于 {{ formatTime(viewItem.updated_at) }}</span>
        </div>
        <div class="view-content markdown-body" v-html="renderMarkdownLite(viewItem.content)"></div>
      </template>
    </el-drawer>
  </div>
</template>

<script setup>
import { nextTick, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { errorText, formatTime } from '../utils/contracts.js'
import { renderMarkdownLite } from '../utils/aiPrototype.js'
import { useUserStore } from '../stores/user.js'
import { createAiKnowledge, deleteAiKnowledge, listAiKnowledge, parseAiAttachment, updateAiKnowledge } from '../api/ai.js'

const CATEGORY_OPTIONS = [
  { value: 'runbook', label: '运维手册' },
  { value: 'case', label: '故障案例' },
  { value: 'vendor', label: '厂商文档' },
  { value: 'other', label: '其他' },
]
const store = useUserStore()
const loading = ref(false)
const error = ref('')
const items = ref([])
const keyword = ref('')
const category = ref('')
const dialogOpen = ref(false)
const saving = ref(false)
const editingId = ref(null)
const formRef = ref(null)
const viewOpen = ref(false)
const viewItem = ref(null)
const contentInputRef = ref(null)
const docInputRef = ref(null)
const imageInputRef = ref(null)
const docParsing = ref(false)
const form = reactive({ title: '', category: 'runbook', tags: '', content: '', enabled: true })
const formRules = {
  title: [{ required: true, message: '请填写标题', trigger: 'blur' }],
  category: [{ required: true, message: '请选择分类', trigger: 'change' }],
  content: [{ required: true, message: '请填写正文内容', trigger: 'blur' }],
}

function categoryLabel(value) {
  return CATEGORY_OPTIONS.find((item) => item.value === value)?.label || value || '其他'
}
function categoryTagType(value) {
  return { runbook: 'primary', case: 'warning', vendor: 'success', other: 'info' }[value] || 'info'
}
function splitTags(value) {
  return String(value || '').split(/[,，]/).map((item) => item.trim()).filter(Boolean)
}
function knowledgeSummary(content) {
  return String(content || '').replace(/!\[([^\]]*)\]\(data:image\/[^)]+\)/g, '[图片]').trim()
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
function insertContent(text) {
  const el = contentInputRef.value?.textarea
  const current = form.content || ''
  if (el && typeof el.selectionStart === 'number') {
    const start = el.selectionStart
    const end = el.selectionEnd
    form.content = current.slice(0, start) + text + current.slice(end)
    nextTick(() => {
      el.focus()
      const position = start + text.length
      el.setSelectionRange(position, position)
    })
    return
  }
  form.content = current ? `${current}\n${text}` : text
}
function compressImage(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = () => reject(new Error('图片读取失败'))
    reader.onload = () => {
      const image = new Image()
      image.onerror = () => reject(new Error('图片解析失败'))
      image.onload = () => {
        const maxSize = 1200
        let ratio = Math.min(1, maxSize / Math.max(image.width, image.height))
        const canvas = document.createElement('canvas')
        const context = canvas.getContext('2d')
        if (!context) {
          reject(new Error('当前浏览器不支持图片处理'))
          return
        }
        const render = (scale, quality) => {
          canvas.width = Math.max(1, Math.round(image.width * scale))
          canvas.height = Math.max(1, Math.round(image.height * scale))
          context.fillStyle = '#ffffff'
          context.fillRect(0, 0, canvas.width, canvas.height)
          context.drawImage(image, 0, 0, canvas.width, canvas.height)
          return canvas.toDataURL('image/jpeg', quality)
        }
        let dataUrl = render(ratio, 0.75)
        if (dataUrl.length > 220000) {
          ratio *= 0.75
          dataUrl = render(ratio, 0.62)
        }
        resolve(dataUrl)
      }
      image.src = String(reader.result || '')
    }
    reader.readAsDataURL(file)
  })
}
async function insertImageFiles(files) {
  if (!store.canOperate) {
    ElMessage.warning('当前账号为只读权限，不能编辑知识')
    return
  }
  for (const file of files) {
    if (!file.type.startsWith('image/')) continue
    if (file.size > 5 * 1024 * 1024) {
      ElMessage.warning(`图片“${file.name}”超过 5MB，已跳过`)
      continue
    }
    try {
      const dataUrl = await compressImage(file)
      insertContent(`\n![${file.name || '粘贴图片'}](${dataUrl})\n`)
    } catch (reason) {
      ElMessage.error(reason?.message || '图片插入失败')
    }
  }
}
function triggerImageUpload() {
  if (!store.canOperate) return
  imageInputRef.value?.click()
}
function onImageChange(event) {
  const files = Array.from(event.target.files || [])
  event.target.value = ''
  if (files.length) insertImageFiles(files)
}
function onContentPaste(event) {
  if (!store.canOperate) return
  const itemFiles = Array.from(event.clipboardData?.items || [])
    .filter((item) => item.kind === 'file' && item.type.startsWith('image/'))
    .map((item) => item.getAsFile())
    .filter(Boolean)
  const files = itemFiles.length ? itemFiles : Array.from(event.clipboardData?.files || []).filter((file) => file.type.startsWith('image/'))
  if (!files.length) return
  event.preventDefault()
  insertImageFiles(files)
}
function triggerDocUpload() {
  if (!store.canOperate || docParsing.value) return
  docInputRef.value?.click()
}
async function onDocChange(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  if (file.size > 5 * 1024 * 1024) {
    ElMessage.warning('文档超过 5MB 解析上限')
    return
  }
  docParsing.value = true
  try {
    const parsed = await parseAiAttachment({
      name: file.name,
      content_base64: await readFileAsBase64(file),
    })
    const chunks = parsed.chunks || []
    const text = chunks.map((chunk) => chunk.text).join('\n\n').trim()
    if (!text) {
      ElMessage.warning(parsed.note || '文档未解析到可读文本')
      return
    }
    const prefix = (form.content || '').trim() ? '\n\n' : ''
    insertContent(`${prefix}${text}`)
    if (parsed.note) ElMessage.info(parsed.note)
    ElMessage.success(`已导入文档“${file.name}”，共 ${parsed.total_chars} 字符`)
  } catch (reason) {
    ElMessage.error(`文档解析失败：${errorText(reason)}`)
  } finally {
    docParsing.value = false
  }
}

async function loadList() {
  loading.value = true
  error.value = ''
  try {
    const data = await listAiKnowledge({
      ...(keyword.value.trim() ? { keyword: keyword.value.trim() } : {}),
      ...(category.value ? { category: category.value } : {}),
    })
    items.value = Array.isArray(data) ? data : []
  } catch (reason) {
    items.value = []
    error.value = errorText(reason)
  } finally {
    loading.value = false
  }
}
function search() {
  loadList()
}
function reset() {
  keyword.value = ''
  category.value = ''
  loadList()
}
function resetForm() {
  Object.assign(form, { title: '', category: 'runbook', tags: '', content: '', enabled: true })
  editingId.value = null
  formRef.value?.clearValidate?.()
}
function openCreate() {
  resetForm()
  dialogOpen.value = true
}
function openEdit(row) {
  resetForm()
  editingId.value = row.id
  Object.assign(form, {
    title: row.title,
    category: row.category,
    tags: row.tags || '',
    content: row.content,
    enabled: row.enabled,
  })
  dialogOpen.value = true
}
function openView(row) {
  viewItem.value = row
  viewOpen.value = true
}
async function save() {
  try {
    await formRef.value.validate()
  } catch {
    return
  }
  saving.value = true
  try {
    const payload = {
      title: form.title.trim(),
      category: form.category,
      tags: form.tags.trim() || null,
      content: form.content.trim(),
      enabled: Boolean(form.enabled),
    }
    if (editingId.value) {
      await updateAiKnowledge(editingId.value, payload)
      ElMessage.success('知识已更新')
    } else {
      await createAiKnowledge(payload)
      ElMessage.success('知识已新增')
    }
    dialogOpen.value = false
    await loadList()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  } finally {
    saving.value = false
  }
}
async function remove(row) {
  try {
    await ElMessageBox.confirm(`确定删除知识“${row.title}”吗？`, '删除知识', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    await deleteAiKnowledge(row.id)
    ElMessage.success('知识已删除')
    await loadList()
  } catch (reason) {
    ElMessage.error(errorText(reason))
  }
}

onMounted(loadList)
</script>

<style scoped>
.ai-knowledge-page { padding: 20px; --el-color-success: #00b42a; --el-color-warning: #ff7d00; --el-color-danger: #f53f3f; }
.page-header { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 16px; }
.page-title { margin: 0; font-size: 20px; font-weight: 600; color: #1d2129; }
.page-subtitle { margin: 6px 0 0; color: #86909c; font-size: 13px; }
.header-actions { display: flex; align-items: center; gap: 8px; }
.filter-card { margin-bottom: 16px; }
.filter-card :deep(.el-form-item) { margin-bottom: 0; }
.page-alert { margin-bottom: 16px; }
.category-tag {
  margin-left: 6px;
  vertical-align: middle;
}

.knowledge-title { color: #1d2129; font-size: 14px; font-weight: 500; line-height: 1.5; }
.knowledge-tags { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 5px; }
.knowledge-summary { color: #4e5969; font-size: 13px; line-height: 1.6; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
.table-foot { margin-top: 12px; color: #86909c; font-size: 12px; }
.form-row { display: grid; grid-template-columns: 1fr 1.4fr; gap: 16px; }
.full-width { width: 100%; }
.view-meta { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; padding-bottom: 12px; border-bottom: 1px solid #eef1f6; }
.view-time { color: #86909c; font-size: 12px; margin-left: 6px; }
.view-content { margin-top: 14px; color: #1d2129; font-size: 14px; line-height: 1.8; overflow-wrap: anywhere; }
.content-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; width: 100%; margin-bottom: 8px; }
.content-hint { color: #86909c; font-size: 12px; }
.hidden-input { display: none; }
.content-preview { margin-top: 12px; border: 1px solid #e5eaf1; border-radius: 8px; background: #fafcff; }
.preview-label { padding: 8px 12px; color: #86909c; font-size: 12px; border-bottom: 1px solid #eef1f6; }
.preview-body { max-height: 220px; overflow-y: auto; padding: 10px 12px; }
.markdown-body { color: #1d2129; font-size: 13px; line-height: 1.75; }
.markdown-body :deep(p) { margin: 0 0 6px; }
.markdown-body :deep(h3), .markdown-body :deep(h4) { margin: 10px 0 6px; color: #1d2129; }
.markdown-body :deep(.md-image) { display: block; max-width: 100%; height: auto; margin: 8px 0; border: 1px solid #e5eaf1; border-radius: 6px; }
.markdown-body :deep(.md-gap) { height: 6px; }
.markdown-body :deep(code) { padding: 1px 5px; border-radius: 4px; background: #f2f5fa; font-size: 12px; }
@media (max-width: 760px) { .form-row { grid-template-columns: 1fr; } }
</style>
