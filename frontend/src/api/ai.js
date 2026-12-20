import request from '../utils/request.js'
import { clearSession, readSession } from '../utils/session.js'

export function listAiModels() {
  return request.get('/ai/models', { loading: false })
}

export function createAiModel(data) {
  return request.post('/ai/models', data)
}

export function updateAiModel(id, data) {
  return request.put(`/ai/models/${id}`, data)
}

export function deleteAiModel(id) {
  return request.delete(`/ai/models/${id}`)
}

export function setDefaultAiModel(id) {
  return request.post(`/ai/models/${id}/default`)
}

export function testAiModel(id) {
  return request.post(`/ai/models/${id}/test`, undefined, { loading: false, silent: true })
}

export function createAiModelsFromDiscovered(id, data) {
  return request.post(`/ai/models/${id}/batch-models`, data)
}

export function getAiPolicy() {
  return request.get('/ai/policy', { loading: false })
}

export function updateAiPolicy(data) {
  return request.put('/ai/policy', data)
}

export function buildNodeContext(nodeId, data) {
  return request.post(`/ai/context/node/${nodeId}`, data, { loading: false, silent: true })
}

export function createAiFeedback(data) {
  return request.post('/ai/feedback', data, { loading: false, silent: true })
}

export function getAiUsage() {
  return request.get('/ai/usage', { loading: false })
}

export function parseAiAttachment(data) {
  return request.post('/ai/attachments/parse', data, { loading: false, silent: true })
}

export function saveAlertAnalysisNote(alertId, data) {
  return request.post(`/alerts/${alertId}/analysis-note`, data)
}

export function listAiKnowledge(params) {
  return request.get('/ai/knowledge', { params, loading: false, silent: true })
}

export function createAiKnowledge(data) {
  return request.post('/ai/knowledge', data)
}

export function updateAiKnowledge(id, data) {
  return request.put(`/ai/knowledge/${id}`, data)
}

export function deleteAiKnowledge(id) {
  return request.delete(`/ai/knowledge/${id}`)
}

export async function streamAiChat({ modelId, messages, attachments = [], sessionId, reasoningEffort, signal, onEvent }) {
  const session = readSession()
  const headers = { 'Content-Type': 'application/json', Accept: 'text/event-stream' }
  if (session?.access_token) headers.Authorization = `Bearer ${session.access_token}`
  const response = await fetch('/api/v1/ai/chat', {
    method: 'POST',
    headers,
    signal,
    body: JSON.stringify({
      model_id: modelId,
      messages,
      attachments,
      session_id: sessionId || undefined,
      reasoning_effort: reasoningEffort || undefined,
      stream: true,
    }),
  })
  if (response.status === 401) {
    clearSession()
  }
  if (!response.ok || !response.body) {
    let detail = `请求失败（${response.status}）`
    try {
      const data = await response.json()
      if (typeof data?.detail === 'string') detail = data.detail
    } catch {
      // 保留默认错误提示
    }
    throw new Error(detail)
  }
  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  let finished = false
  const handleBlock = (block) => {
    const lines = block.split(/\r?\n/)
    let event = 'message'
    const dataLines = []
    lines.forEach((line) => {
      if (line.startsWith('event:')) event = line.slice(6).trim()
      else if (line.startsWith('data:')) dataLines.push(line.slice(5).trim())
    })
    if (!dataLines.length) return
    let data = {}
    try {
      data = JSON.parse(dataLines.join('\n'))
    } catch {
      data = { content: dataLines.join('\n') }
    }
    if (event === 'done' || event === 'error') finished = true
    onEvent?.(event, data)
  }
  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let index = buffer.indexOf('\n\n')
    while (index >= 0) {
      const block = buffer.slice(0, index)
      buffer = buffer.slice(index + 2)
      if (block.trim()) handleBlock(block)
      index = buffer.indexOf('\n\n')
    }
  }
  if (buffer.trim()) handleBlock(buffer)
  return { finished }
}
