<template>
  <el-form label-position="top" class="contract-fields" :class="{ 'fields-two': columns === 2 }">
    <el-form-item v-for="field in fields" :key="field.key" :label="field.label" :required="field.required" :class="{ 'field-full': field.full }">
      <el-switch v-if="field.type === 'boolean'" :model-value="Boolean(modelValue[field.key])" :disabled="disabled || field.disabled" @update:model-value="update(field.key, $event)" />
      <el-select v-else-if="field.type === 'select'" :model-value="modelValue[field.key]" :disabled="disabled || field.disabled" clearable @update:model-value="update(field.key, $event)">
        <el-option v-for="option in field.options" :key="optionValue(option)" :label="optionLabel(option)" :value="optionValue(option)" />
      </el-select>
      <el-date-picker v-else-if="field.type === 'datetime'" :model-value="modelValue[field.key]" type="datetime" :disabled="disabled || field.disabled" @update:model-value="update(field.key, $event)" />
      <el-input-number v-else-if="field.type === 'number'" :model-value="modelValue[field.key]" :min="field.min" :max="field.max" :precision="0" :disabled="disabled || field.disabled || (field.key === 'scope_id' && modelValue.scope_type === 'global')" @update:model-value="update(field.key, $event)" />
      <el-input v-else :model-value="modelValue[field.key]" :type="['json', 'textarea'].includes(field.type) ? 'textarea' : field.type === 'password' ? 'password' : 'text'" :rows="field.type === 'json' ? 5 : 2" :maxlength="field.max" :show-password="field.type === 'password'" :disabled="disabled || field.disabled" autocomplete="off" @update:model-value="update(field.key, $event)" />
      <div v-if="field.hint" class="field-hint">{{ field.hint }}</div>
    </el-form-item>
  </el-form>
</template>
<script setup>
const props = defineProps({
  fields: { type: Array, required: true },
  modelValue: { type: Object, required: true },
  disabled: { type: Boolean, default: false },
  columns: { type: Number, default: 0 },
})
const emit = defineEmits(['update:modelValue'])
function optionValue(option) {
  return option !== null && typeof option === 'object' ? option.value : option
}
function optionLabel(option) {
  return option !== null && typeof option === 'object' ? option.label : option
}
function update(key, value) {
  emit('update:modelValue', { ...props.modelValue, [key]: value, ...(key === 'scope_type' ? { scope_id: null } : {}) })
}
</script>
<style scoped>
.contract-fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 0 20px; }
.contract-fields.fields-two { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.contract-fields .field-full { grid-column: 1 / -1; }
.contract-fields :deep(.el-select), .contract-fields :deep(.el-input-number), .contract-fields :deep(.el-date-editor) { width: 100%; }
.field-hint { margin-top: 4px; color: #86909c; font-size: 12px; line-height: 16px; }
@media (max-width: 640px) {
  .contract-fields.fields-two { grid-template-columns: 1fr; }
  .contract-fields .field-full { grid-column: auto; }
}
</style>
