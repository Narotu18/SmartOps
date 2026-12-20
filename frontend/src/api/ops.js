import request from '../utils/request.js'

export function getDashboardSummary() {
  return request.get('/dashboard/summary')
}

export function getMonitorHealth(params) {
  return request.get('/monitor/health', { params })
}

export function listClusters(params) {
  return request.get('/clusters', { params })
}

export function listRiskMetrics() {
  return request.get('/risk/metrics')
}

export function createCluster(data) {
  return request.post('/clusters', data)
}

export function updateCluster(id, data) {
  return request.patch(`/clusters/${id}`, data)
}

export function deleteCluster(id) {
  return request.delete(`/clusters/${id}`)
}

export function listNodes(params) {
  return request.get('/nodes', { params })
}

export function getNodeOverview(nodeId) {
  return request.get(`/nodes/${nodeId}/overview`)
}

export function getNodeMetrics(nodeId, params) {
  return request.get(`/nodes/${nodeId}/metrics`, { params })
}

export function getNodeRaid(nodeId) {
  return request.get(`/nodes/${nodeId}/raid`)
}

export function listNodeServices(nodeId, params) {
  return request.get(`/nodes/${nodeId}/services`, { params })
}

export function listNodeKernelEvents(nodeId, params) {
  return request.get(`/nodes/${nodeId}/kernel-events`, { params })
}

export function listNodeCollectRuns(nodeId, params) {
  return request.get(`/nodes/${nodeId}/collect-runs`, { params })
}

export function listNodeRiskEvents(nodeId, params) {
  return request.get(`/nodes/${nodeId}/risk-events`, { params })
}

export function listNodeIpmiEvents(nodeId, params) {
  return request.get(`/nodes/${nodeId}/ipmi-events`, { params })
}

export function listNodeCollectRunItems(nodeId, runId, config = {}) {
  return request.get(`/nodes/${nodeId}/collect-runs/${runId}/items`, config)
}

export function getCollectPreview(nodeId) {
  return request.get(`/nodes/${nodeId}/collect-preview`, { loading: false, silent: true })
}

export function getCollectCatalog(includeHidden = false) {
  return request.get('/collect/catalog', includeHidden ? { params: { include_hidden: true } } : {})
}

export function listCollectPolicies() {
  return request.get('/collect/policies')
}

export function createCollectPolicy(data) {
  return request.post('/collect/policies', data)
}

export function updateCollectPolicy(id, data) {
  return request.put(`/collect/policies/${id}`, data)
}

export function ensureDefaultCollectPolicy() {
  return request.post('/collect/policies/default')
}

export function listCustomCollectItems() {
  return request.get('/collect/custom-items')
}

export function createCustomCollectItem(data) {
  return request.post('/collect/custom-items', data)
}

export function updateCustomCollectItem(id, data) {
  return request.put(`/collect/custom-items/${id}`, data)
}

export function deleteCustomCollectItem(id) {
  return request.delete(`/collect/custom-items/${id}`)
}

export function updateBuiltinCollectItem(key, data) {
  return request.put(`/collect/builtin-items/${encodeURIComponent(key)}`, data)
}

export function resetBuiltinCollectItem(key) {
  return request.delete(`/collect/builtin-items/${encodeURIComponent(key)}`)
}

export function removeBuiltinCollectItem(key) {
  return request.post(`/collect/builtin-items/${encodeURIComponent(key)}/remove`)
}

export function restoreBuiltinCollectItem(key) {
  return request.post(`/collect/builtin-items/${encodeURIComponent(key)}/restore`)
}

export function deleteCollectPolicy(id) {
  return request.delete(`/collect/policies/${id}`)
}

export function getCollectScheduler() {
  return request.get('/collect/scheduler')
}

export function batchUpdateNodes(data) {
  return request.post('/nodes/batch-update', data)
}

export function batchCollectNodes(data) {
  return request.post('/nodes/batch-collect', data, { loading: false, silent: true, timeout: 0 })
}

export function listNodeCustomOutputs(nodeId) {
  return request.get(`/nodes/${nodeId}/custom-outputs`)
}
