import { getCurrentScope, onScopeDispose, ref } from 'vue'

export function useAsyncResource(loader) {
  const data = ref(null)
  const loading = ref(false)
  const error = ref('')
  let sequence = 0

  function invalidate() {
    sequence += 1
    loading.value = false
  }

  async function load(...args) {
    const token = ++sequence
    loading.value = true
    error.value = ''
    try {
      const result = await loader(...args)
      if (token !== sequence) return undefined
      data.value = result
      return result
    } catch (err) {
      if (token !== sequence) return undefined
      data.value = null
      error.value = err instanceof Error ? err.message : String(err)
      return null
    } finally {
      if (token === sequence) loading.value = false
    }
  }

  async function refreshSilently(...args) {
    const token = ++sequence
    error.value = ''
    try {
      const result = await loader(...args)
      if (token !== sequence) return undefined
      data.value = result
      return result
    } catch (err) {
      if (token !== sequence) return undefined
      error.value = err instanceof Error ? err.message : String(err)
      return null
    }
  }

  function reset() {
    invalidate()
    data.value = null
    error.value = ''
  }

  if (getCurrentScope()) {
    onScopeDispose(invalidate)
  }

  return { data, loading, error, load, refreshSilently, reset, invalidate }
}
