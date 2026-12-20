import { computed, onMounted, reactive, ref } from 'vue'
import { useUserStore } from '../stores/user.js'
import request from '../utils/request.js'
import { errorText } from '../utils/contracts.js'
import { listClusters, listNodes } from '../api/ops.js'
import { usePagedResource } from './usePagedResource.js'

export function useAlerts() {
  const store = useUserStore()
  const resource = usePagedResource('/alerts')
  const filters = reactive({ cluster_id: null, node_id: null, severity: '', push_status: '', ack_status: '', channel: '' })
  const detail = ref(null)
  const detailOpen = ref(false)
  const detailLoading = ref(false)
  const detailError = ref('')
  const actionError = ref('')
  const ackOpen = ref(false)
  const ackTarget = ref(null)
  const ackNote = ref('')
  const ackError = ref('')
  const busy = ref(false)
  const retryResult = ref(null)
  const clusters = ref([])
  const nodes = ref([])
  const clusterOptions = computed(() => clusters.value.map((item) => ({ value: item.id, label: `${item.name}（${item.cluster_code}）` })))
  const nodeOptions = computed(() => nodes.value.map((item) => ({ value: item.id, label: `${item.hostname}（${item.ip}）` })))
  const clusterNames = computed(() => Object.fromEntries(clusters.value.map((item) => [item.id, item.name])))
  const nodeNames = computed(() => Object.fromEntries(nodes.value.map((item) => [item.id, item.hostname])))
  const nodeIps = computed(() => Object.fromEntries(nodes.value.map((item) => [item.id, item.ip])))
  async function loadAssets() {
    try {
      const [clusterPage, nodePage] = await Promise.all([listClusters({ page: 1, page_size: 100 }), listNodes({ page: 1, page_size: 100 })])
      clusters.value = clusterPage.items || []
      nodes.value = nodePage.items || []
    } catch {
      clusters.value = []
      nodes.value = []
    }
  }
  let detailSequence = 0
  async function loadAlerts() {
    actionError.value = ''
    try {
      await resource.load({ ...filters })
    } catch (reason) { actionError.value = errorText(reason) }
  }
  function search() { resource.page.value = 1; return loadAlerts() }
  function reset() {
    Object.assign(filters, { cluster_id: null, node_id: null, severity: '', push_status: '', ack_status: '', channel: '' })
    return search()
  }
  async function openDetail(row) {
    const current = ++detailSequence
    detailOpen.value = true
    detail.value = null
    detailError.value = ''
    detailLoading.value = true
    try {
      const data = await request({ url: `/alerts/${row.id}` })
      if (current === detailSequence) detail.value = data
    } catch (reason) {
      if (current === detailSequence) detailError.value = errorText(reason)
    } finally { if (current === detailSequence) detailLoading.value = false }
  }
  function openAck(row) {
    ackTarget.value = row
    ackNote.value = ''
    ackError.value = ''
    ackOpen.value = true
  }
  function closeAck(done) { if (!busy.value) done() }
  function requireOperator() {
    if (!store.canOperate || !store.user?.id) throw new Error('当前用户无操作权限或未登录')
    return store.user.id
  }
  async function ack() {
    if (busy.value) return
    ackError.value = ''
    busy.value = true
    try {
      const data = await request({ url: `/alerts/${ackTarget.value.id}/ack`, method: 'post', data: { ack_by: requireOperator(), ack_note: ackNote.value.trim() || null } })
      if (detail.value?.id === data.id) detail.value = data
      ackOpen.value = false
      await loadAlerts()
    } catch (reason) { ackError.value = errorText(reason) }
    finally { busy.value = false }
  }
  async function retry(row) {
    if (busy.value) return
    busy.value = true
    retryResult.value = null
    actionError.value = ''
    try {
      const data = await request({ url: `/alerts/${row.id}/retry`, method: 'post', data: { operator_id: requireOperator() } })
      retryResult.value = data
      if (detail.value?.id === row.id) detail.value = data.alert
      await loadAlerts()
    } catch (reason) { actionError.value = errorText(reason) }
    finally { busy.value = false }
  }
  onMounted(loadAlerts)
  onMounted(() => { loadAssets() })
  return { ...resource, store, filters, detail, detailOpen, detailLoading, detailError, actionError, ackOpen, ackNote, ackError, busy, retryResult, clusterOptions, nodeOptions, clusterNames, nodeNames, nodeIps, loadAlerts, search, reset, openDetail, openAck, closeAck, ack, retry }
}
