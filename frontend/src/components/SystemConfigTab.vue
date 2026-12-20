<template>
  <div class="config-tab">
    <el-alert type="info" show-icon :closable="false" class="tab-alert" title="同一 config_key 使用后端 upsert 接口覆盖，不存在独立更新接口。" />
    <el-alert v-if="successMessage" type="success" show-icon :closable="false" :title="successMessage" class="tab-alert" />
    <el-card shadow="never" class="filter-card">
      <el-form inline class="query-form" @submit.prevent="search">
        <el-form-item label="配置键"><el-input v-model="filters.config_key" maxlength="64" clearable placeholder="请输入配置键" /></el-form-item>
        <el-form-item>
          <el-button type="primary" native-type="submit" :loading="loading">查询</el-button>
          <el-button :disabled="!store.canOperate || saving" @click="openEditor()">新增 / 覆盖配置</el-button>
        </el-form-item>
      </el-form>
    </el-card>
    <el-alert v-if="error" type="error" show-icon :title="error" :closable="false" class="tab-alert" />
    <el-card shadow="never" class="table-card">
      <el-table v-loading="loading" :data="items" border stripe>
        <template #empty><el-empty description="暂无配置" /></template>
        <el-table-column label="配置键" min-width="230">
          <template #default="{ row }">
            <span class="config-key">{{ row.config_key }}</span>
            <span class="config-type">{{ labelOf(VALUE_TYPE_LABELS, row.value_type) }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="config_value" label="配置值" min-width="260" show-overflow-tooltip />
        <el-table-column prop="description" label="描述" min-width="200" show-overflow-tooltip />
        <el-table-column label="更新时间" width="170"><template #default="{ row }">{{ formatTime(row.updated_at) }}</template></el-table-column>
        <el-table-column label="操作" width="100" fixed="right"><template #default="{ row }"><el-button link type="primary" :disabled="saving" @click="openEditor(row)">{{ store.canOperate ? '覆盖编辑' : '查看' }}</el-button></template></el-table-column>
      </el-table>
      <div class="pagination">
        <el-pagination v-model:current-page="page" v-model:page-size="pageSize" :page-sizes="[20, 50, 100]" :total="total" layout="total, sizes, prev, pager, next, jumper" @current-change="refresh" @size-change="search" />
      </div>
    </el-card>
    <el-dialog v-model="editorOpen" :title="editing ? '覆盖配置' : '新增配置'" width="620px" :before-close="closeEditor" :close-on-click-modal="!saving">
      <ContractFields v-model="form" :fields="configFields" :disabled="saving || !store.canOperate" />
      <el-alert v-if="formError" :title="formError" type="error" show-icon :closable="false" />
      <template #footer><el-button :disabled="saving" @click="editorOpen = false">关闭</el-button><el-button type="primary" :loading="saving" :disabled="!store.canOperate" @click="save">提交</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import ContractFields from './ContractFields.vue'
import { usePagedResource } from '../composables/usePagedResource.js'
import { useUserStore } from '../stores/user.js'
import request from '../utils/request.js'
import { configFields, errorText, formatTime, formValues, payloadFor, VALUE_TYPE_LABELS, labelOf } from '../utils/contracts.js'
const store = useUserStore()
const { items, total, page, pageSize, loading, error, load } = usePagedResource('/system/configs')
const filters = reactive({ config_key: '' })
const editorOpen = ref(false)
const editing = ref(null)
const form = ref({})
const formError = ref('')
const saving = ref(false)
const successMessage = ref('')
function refresh() { return load(filters) }
function search() { page.value = 1; return refresh() }
function openEditor(row) {
  editing.value = row ?? null
  form.value = formValues(configFields, row ?? { value_type: 'string' })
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
    const data = payloadFor(configFields, form.value)
    data.operator_id = requireOperator()
    const result = await request({ url: '/system/configs', method: 'post', data })
    successMessage.value = `配置 ${result.config_key} 已保存；保存成功不代表运行时已生效，实际生效取决于对应服务读取配置。`
    editorOpen.value = false
    await refresh()
  } catch (reason) { formError.value = errorText(reason) }
  finally { saving.value = false }
}
onMounted(refresh)
</script>

<style scoped>
.config-tab { padding: 0; }
.tab-alert { margin-bottom: 12px; }
.filter-card { margin-bottom: 16px; }
.filter-card :deep(.el-form-item) { margin-bottom: 0; }
.table-card { min-height: 260px; }
.config-key {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 12px;
  color: #1d2129;
}

.config-type {
  margin-left: 6px;
  padding: 1px 5px;
  border-radius: 3px;
  background: #f2f3f5;
  color: #86909c;
  font-size: 11px;
}

.pagination { display: flex; justify-content: flex-end; margin-top: 16px; }
</style>
