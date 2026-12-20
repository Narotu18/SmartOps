import { computed, ref } from 'vue'
import { useAsyncResource } from './useAsyncResource.js'

export function useQueryPage(loader) {
  const page = ref(1)
  const pageSize = ref(20)
  let filters = {}
  const resource = useAsyncResource(loader)
  const items = computed(() => resource.data.value?.items || [])
  const total = computed(() => resource.data.value?.total || 0)
  const summary = computed(() => resource.data.value?.summary)
  const isEmpty = computed(() => !resource.loading.value && !resource.error.value && items.value.length === 0)

  function load(target = page.value, nextFilters = filters) {
    page.value = Math.max(1, Math.trunc(target) || 1)
    filters = Object.fromEntries(Object.entries(nextFilters).filter(([, value]) => value !== '' && value !== null && value !== undefined))
    return resource.load({ ...filters, page: page.value, page_size: pageSize.value })
  }

  function changePageSize(size, nextFilters = filters) {
    pageSize.value = Math.min(100, Math.max(1, Math.trunc(size) || 20))
    return load(1, nextFilters)
  }

  return { ...resource, items, total, summary, isEmpty, page, pageSize, load, refresh: () => load(), changePage: load, changePageSize }
}
