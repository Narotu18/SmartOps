import request from '../utils/request.js'

export const updateNode = (id, data) => request({ url: `/nodes/${id}`, method: 'patch', data })
export const deleteNode = (id) => request({ url: `/nodes/${id}`, method: 'delete' })
export const rotateNodeCredential = (id, data) => request({ url: `/nodes/${id}/credential`, method: 'put', data, silent: true })
export const testNodeConnection = (id) => request({ url: `/nodes/${id}/test-connection`, method: 'post' })
export const testNodeConnectionCandidate = (data) => request({ url: '/nodes/test-connection', method: 'post', data })
export const collectNode = (id) => request({ url: `/nodes/${id}/collect`, method: 'post', loading: false, silent: true, timeout: 0 })
