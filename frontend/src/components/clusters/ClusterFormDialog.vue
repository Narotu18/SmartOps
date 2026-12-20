<template>
  <el-dialog :model-value="modelValue" :title="cluster ? '编辑集群' : '新建集群'" width="680px" :close-on-click-modal="false" :close-on-press-escape="!saving" :show-close="!saving" :before-close="close">
    <div class="dialog-description">集群用于按环境组织机器。停用后，该集群下的机器将不能执行采集。</div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <ContractFields v-model="form" :fields="editableFields" :columns="2" :disabled="saving || !store.canOperate" />
    <el-alert v-if="cluster && form.status === false" title="停用集群会影响其下机器的自动和手动采集，请确认后再保存。" type="warning" :closable="false" />
    <template #footer>
      <el-button :disabled="saving" @click="close">取消</el-button>
      <el-button type="primary" :loading="saving" :disabled="saving || !store.canOperate" @click="save">{{ cluster ? '保存修改' : '创建集群' }}</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import ContractFields from '../ContractFields.vue'
import { createCluster, updateCluster } from '../../api/ops.js'
import { useUserStore } from '../../stores/user.js'
import { errorText, formValues, payloadFor, ENV_OPTIONS } from '../../utils/contracts.js'

const props = defineProps({ modelValue: Boolean, cluster: { type: Object, default: null } })
const emit = defineEmits(['update:modelValue', 'saved'])
const store = useUserStore()
const field = (key, label, type = 'text', options = {}) => ({ key, label, type, ...options })
const baseFields = [
  field('cluster_code', '集群编码', 'text', { required: true, max: 32 }),
  field('name', '集群名称', 'text', { required: true, max: 64 }),
  field('env', '环境', 'select', { required: true, options: ENV_OPTIONS }),
  field('region', '区域', 'text', { max: 64 }),
  field('owner', '负责人', 'text', { max: 64 }),
  field('description', '描述', 'text', { max: 255, full: true }),
]
const editableFields = computed(() => props.cluster ? [...baseFields, field('status', '启用集群', 'boolean')] : baseFields)
const form = ref({})
const saving = ref(false)
const error = ref('')
function close() { if (!saving.value) emit('update:modelValue', false) }
watch(() => props.modelValue, (open) => {
  if (!open) return
  form.value = formValues(editableFields.value, props.cluster || { env: 'prod', status: true })
  error.value = ''
}, { immediate: true })
async function save() {
  if (saving.value || !store.canOperate) return
  error.value = ''
  try {
    const data = payloadFor(editableFields.value, form.value)
    saving.value = true
    const result = props.cluster ? await updateCluster(props.cluster.id, data) : await createCluster(data)
    emit('saved', result)
    emit('update:modelValue', false)
  } catch (reason) {
    error.value = errorText(reason)
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.dialog-description {
  margin-bottom: 16px;
  padding: 12px 14px;
  border-radius: 6px;
  background: #f2f6fc;
  color: #4e5969;
  font-size: 13px;
  line-height: 20px;
}

.el-alert {
  margin-bottom: 14px;
}
</style>
