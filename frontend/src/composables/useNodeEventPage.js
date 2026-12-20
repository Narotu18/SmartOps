import { reactive, ref, watch } from 'vue'
import { useQueryPage } from './useQueryPage.js'

export function useNodeEventPage(props, loader, initialFilters) {
  const filters = reactive({ ...initialFilters })
  const range = ref(null)
  const validationError = ref('')
  const resource = useQueryPage((params) => loader(props.nodeId, params))
  function search() {
    validationError.value = ''
    if (range.value && range.value[0] >= range.value[1]) {
      validationError.value = '开始时间必须早于结束时间'
      return
    }
    const params = { ...filters }
    if (range.value) Object.assign(params, { start: range.value[0].toISOString(), end: range.value[1].toISOString() })
    return resource.load(1, params)
  }
  function clearFilters() {
    Object.assign(filters, initialFilters)
    range.value = null
    return search()
  }
  watch(() => props.nodeId, () => { resource.reset(); search() }, { immediate: true })
  return { ...resource, filters, range, validationError, search, clearFilters }
}
