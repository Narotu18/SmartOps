<template>
  <div class="silence-tab">
    <el-alert type="info" show-icon :closable="false" class="tab-alert" title="静默规则仅提供列表与新增接口；新增时提交带时区的开始/结束时间，创建人取当前登录用户。" />
    <el-alert v-if="successMessage" type="success" show-icon :closable="false" :title="successMessage" class="tab-alert" />
    <el-card shadow="never" class="filter-card">
      <el-form inline class="query-form" @submit.prevent="search">
        <el-form-item label="启用"><el-select v-model="filters.enabled" clearable placeholder="全部"><el-option label="启用" :value="true" /><el-option label="禁用" :value="false" /></el-select></el-form-item>
        <el-form-item label="生效中"><el-select v-model="filters.active" clearable placeholder="全部"><el-option label="生效中" :value="true" /><el-option label="未生效" :value="false" /></el-select></el-form-item>
        <el-form-item label="作用域"><el-select v-model="filters.scope_type" clearable placeholder="全部作用域"><el-option v-for="option in SCOPE_OPTIONS" :key="option.value" :label="option.label" :value="option.value" /></el-select></el-form-item>
        <el-form-item label="作用域 ID"><el-input-number v-model="filters.scope_id" :min="1" :precision="0" /></el-form-item>
        <el-form-item label="指标编码"><el-input v-model="filters.metric_code" maxlength="64" clearable /></el-form-item>
        <el-form-item label="等级"><el-select v-model="filters.severity" clearable placeholder="全部等级"><el-option v-for="value in severities" :key="value" :value="value" /></el-select></el-form-item>
        <el-form-item>
          <el-button type="primary" native-type="submit" :loading="loading">查询</el-button>
          <el-button :disabled="!store.canOperate || saving" @click="openEditor">新增静默</el-button>
        </el-form-item>
      </el-form>
    </el-card>
    <el-alert v-if="error" type="error" show-icon :title="error" :closable="false" class="tab-alert" />
    <el-card shadow="never" class="table-card">
      <el-table v-loading="loading" :data="items" border stripe>
        <template #empty><el-empty description="暂无静默规则" /></template>
        <el-table-column prop="name" label="名称" min-width="150" show-overflow-tooltip />
        <el-table-column label="作用域" min-width="150">
          <template #default="{ row }">
            {{ labelOf(SCOPE_LABELS, row.scope_type) }}<span v-if="row.scope_id != null" class="muted-text"> #{{ row.scope_id }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="metric_code" label="指标" min-width="140" />
        <el-table-column prop="severity" label="等级" width="80" />
        <el-table-column label="静默窗口" min-width="330">
          <template #default="{ row }">{{ formatTime(row.start_at) }} 至 {{ formatTime(row.end_at) }}</template>
        </el-table-column>
        <el-table-column prop="reason" label="原因" min-width="180" show-overflow-tooltip />
        <el-table-column label="状态" width="95">
          <template #default="{ row }">
            <el-tag :type="row.active ? 'success' : (row.enabled ? 'info' : 'danger')" effect="plain" size="small">
              {{ row.active ? '生效中' : (row.enabled ? '已启用' : '已停用') }}
            </el-tag>
          </template>
        </el-table-column>
      </el-table>
      <div class="pagination">
        <el-pagination v-model:current-page="page" v-model:page-size="pageSize" :page-sizes="[20, 50, 100]" :total="total" layout="total, sizes, prev, pager, next, jumper" @current-change="refresh" @size-change="search" />
      </div>
    </el-card>
    <el-dialog v-model="editorOpen" title="新增静默" width="720px" :before-close="closeEditor" :close-on-click-modal="!saving">
      <ContractFields v-model="form" :fields="activeFields" :disabled="saving || !store.canOperate" />
      <el-alert v-if="formError" :title="formError" type="error" show-icon :closable="false" />
      <template #footer><el-button :disabled="saving" @click="editorOpen = false">关闭</el-button><el-button type="primary" :loading="saving" :disabled="!store.canOperate" @click="save">提交</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import ContractFields from './ContractFields.vue'
import { usePagedResource } from '../composables/usePagedResource.js'
import { useScopeFields } from '../composables/useScopeFields.js'
import { useUserStore } from '../stores/user.js'
import request from '../utils/request.js'
import { errorText, formatTime, formValues, payloadFor, silenceFields, severities, SCOPE_OPTIONS, SCOPE_LABELS, labelOf } from '../utils/contracts.js'
const store = useUserStore()
const { items, total, page, pageSize, loading, error, load } = usePagedResource('/alert-silences')
const filters = reactive({ enabled: null, active: null, scope_type: '', scope_id: null, metric_code: '', severity: '' })
const editorOpen = ref(false)
const form = ref({})
const { scopeIdOptions, scopeIdHint } = useScopeFields(() => form.value.scope_type)
const activeFields = computed(() => silenceFields.map((item) => item.key === 'scope_id'
  ? { ...item, type: 'select', options: scopeIdOptions.value, disabled: form.value.scope_type === 'global', hint: scopeIdHint.value }
  : item))
const formError = ref('')
const saving = ref(false)
const successMessage = ref('')
function refresh() { return load(filters) }
function search() { page.value = 1; return refresh() }
function openEditor() {
  form.value = formValues(silenceFields, { scope_type: 'global', enabled: true })
  formError.value = ''
  successMessage.value = ''
  editorOpen.value = true
}
function closeEditor(done) { if (!saving.value) done() }
function requireOperator() {
  if (!store.canOperate || !store.user?.id) throw new Error('当前用户无操作权限或未登录')
  return store.user.id
}
async function save() {
  if (saving.value) return
  formError.value = ''
  saving.value = true
  successMessage.value = ''
  try {
    const data = payloadFor(activeFields.value, form.value)
    data.created_by = requireOperator()
    const result = await request({ url: '/alert-silences', method: 'post', data })
    successMessage.value = `静默规则已保存；${result.active ? '当前生效中' : '当前未生效'}（以后端返回为准）。`
    editorOpen.value = false
    await refresh()
  } catch (reason) { formError.value = errorText(reason) }
  finally { saving.value = false }
}
onMounted(refresh)
</script>

<style scoped>
.silence-tab { padding: 0; }
.tab-alert { margin-bottom: 12px; }
.filter-card { margin-bottom: 16px; }
.filter-card :deep(.el-form-item) { margin-bottom: 8px; }
.filter-card :deep(.el-select) { width: 140px; }
.table-card { min-height: 260px; }
.muted-text {
  color: #86909c;
  font-size: 12px;
}

.pagination { display: flex; justify-content: flex-end; margin-top: 16px; }
</style>
