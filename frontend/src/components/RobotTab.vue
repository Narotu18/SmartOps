<template>
  <div class="robot-tab">
    <el-alert type="info" show-icon :closable="false" class="tab-alert" title="机器人仅提供列表与新增接口；Webhook 与加签密钥不回传明文，修改配置需重新新增。" />
    <el-alert v-if="successMessage" type="success" show-icon :closable="false" :title="successMessage" class="tab-alert" />
    <el-card shadow="never" class="filter-card">
      <el-form inline class="query-form" @submit.prevent="search">
        <el-form-item label="启用"><el-select v-model="filters.enabled" clearable placeholder="全部"><el-option label="启用" :value="true" /><el-option label="禁用" :value="false" /></el-select></el-form-item>
        <el-form-item label="作用域"><el-select v-model="filters.scope_type" clearable placeholder="全部作用域"><el-option v-for="option in SCOPE_OPTIONS" :key="option.value" :label="option.label" :value="option.value" /></el-select></el-form-item>
        <el-form-item label="作用域 ID"><el-input-number v-model="filters.scope_id" :min="1" :precision="0" /></el-form-item>
        <el-form-item>
          <el-button type="primary" native-type="submit" :loading="loading">查询</el-button>
          <el-button :disabled="!store.canOperate || saving" @click="openEditor">新增机器人</el-button>
        </el-form-item>
      </el-form>
    </el-card>
    <el-alert v-if="error" type="error" show-icon :title="error" :closable="false" class="tab-alert" />
    <el-card shadow="never" class="table-card">
      <el-table v-loading="loading" :data="items" border stripe>
        <template #empty><el-empty description="暂无机器人" /></template>
        <el-table-column prop="name" label="名称" min-width="140" show-overflow-tooltip />
        <el-table-column label="Webhook" min-width="250" show-overflow-tooltip>
          <template #default="{ row }">
            <span>{{ row.webhook_masked }}</span>
            <el-tag :type="row.secret_configured ? 'success' : 'info'" effect="plain" size="small" class="secret-tag">
              {{ row.secret_configured ? '已加签' : '未加签' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="@ 通知" min-width="160" show-overflow-tooltip>
          <template #default="{ row }">{{ row.at_all ? '全体成员' : (row.at_mobiles || '—') }}</template>
        </el-table-column>
        <el-table-column label="作用域" min-width="150">
          <template #default="{ row }">
            {{ labelOf(SCOPE_LABELS, row.scope_type) }}<span v-if="row.scope_id != null" class="muted-text"> #{{ row.scope_id }}</span>
          </template>
        </el-table-column>
        <el-table-column label="启用" width="80">
          <template #default="{ row }">
            <el-tag :type="row.enabled ? 'success' : 'info'" effect="plain" size="small">{{ row.enabled ? '启用' : '停用' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="限流/分" width="90" align="right">
          <template #default="{ row }">{{ row.rate_limit_per_min }}</template>
        </el-table-column>
        <el-table-column label="最近测试" min-width="250">
          <template #default="{ row }">
            <span>{{ row.last_test_result || '—' }}</span>
            <span v-if="row.last_test_at" class="muted-text"> · {{ formatTime(row.last_test_at) }}</span>
          </template>
        </el-table-column>
      </el-table>
      <div class="pagination">
        <el-pagination v-model:current-page="page" v-model:page-size="pageSize" :page-sizes="[20, 50, 100]" :total="total" layout="total, sizes, prev, pager, next, jumper" @current-change="refresh" @size-change="search" />
      </div>
    </el-card>
    <el-dialog v-model="editorOpen" title="新增机器人" width="720px" :before-close="closeEditor" :close-on-click-modal="!saving">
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
import { errorText, formatTime, formValues, payloadFor, robotFields, SCOPE_OPTIONS, SCOPE_LABELS, labelOf } from '../utils/contracts.js'
const store = useUserStore()
const { items, total, page, pageSize, loading, error, load } = usePagedResource('/dingtalk/robots')
const filters = reactive({ enabled: null, scope_type: '', scope_id: null })
const editorOpen = ref(false)
const form = ref({})
const { scopeIdOptions, scopeIdHint } = useScopeFields(() => form.value.scope_type)
const activeFields = computed(() => robotFields.map((item) => item.key === 'scope_id'
  ? { ...item, type: 'select', options: scopeIdOptions.value, disabled: form.value.scope_type === 'global', hint: scopeIdHint.value }
  : item))
const formError = ref('')
const saving = ref(false)
const successMessage = ref('')
function refresh() { return load(filters) }
function search() { page.value = 1; return refresh() }
function openEditor() {
  form.value = formValues(robotFields, { scope_type: 'global', enabled: true, at_all: false, rate_limit_per_min: 15 })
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
    data.operator_id = requireOperator()
    const result = await request({ url: '/dingtalk/robots', method: 'post', data })
    successMessage.value = `机器人已保存（${result.enabled ? '启用' : '禁用'}）；尚未验证通知发送结果。`
    editorOpen.value = false
    await refresh()
  } catch (reason) { formError.value = errorText(reason) }
  finally { saving.value = false }
}
onMounted(refresh)
</script>

<style scoped>
.robot-tab { padding: 0; }
.tab-alert { margin-bottom: 12px; }
.filter-card { margin-bottom: 16px; }
.filter-card :deep(.el-form-item) { margin-bottom: 0; }
.filter-card :deep(.el-select) { width: 140px; }
.table-card { min-height: 260px; }
.secret-tag {
  margin-left: 6px;
  vertical-align: middle;
}

.muted-text {
  color: #86909c;
  font-size: 12px;
}

.pagination { display: flex; justify-content: flex-end; margin-top: 16px; }
</style>
