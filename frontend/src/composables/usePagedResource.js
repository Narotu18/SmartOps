import { ref } from 'vue'
import request from '../utils/request.js'
import { errorText } from '../utils/contracts.js'

export function usePagedResource(url) {
  const items = ref([])
  const total = ref(0)
  const page = ref(1)
  const pageSize = ref(20)
  const loading = ref(false)
  const error = ref('')
  let sequence = 0
  async function load(filters = {}) {
    const current = ++sequence
    loading.value = true
    error.value = ''
    try {
      const params = Object.fromEntries(Object.entries({ ...filters, page: page.value, page_size: pageSize.value }).filter(([, value]) => value !== '' && value !== null && value !== undefined))
      const data = await request({ url, params })
      if (current !== sequence) return
      items.value = data.items
      total.value = data.total
    } catch (reason) {
      if (current !== sequence) return
      items.value = []
      total.value = 0
      error.value = errorText(reason)
    } finally {
      if (current === sequence) loading.value = false
    }
  }
  return { items, total, page, pageSize, loading, error, load }
}
