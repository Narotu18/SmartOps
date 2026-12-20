import axios from 'axios'
import { ElLoading, ElMessage } from 'element-plus'
import { clearSession, readSession } from './session.js'
import { errorText } from './contracts.js'

export const http = axios.create({ baseURL: '/api/v1', timeout: 30000 })
let pending = 0
let overlay
let unauthorizedHandler = () => {}

export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = handler
}

http.interceptors.request.use((config) => {
  const session = readSession()
  if (session) config.headers.set('Authorization', `Bearer ${session.access_token}`)
  return config
})

export function errorMessage(error) {
  return errorText(error)
}

export default async function request(config) {
  const { loading = true, silent = false, auth = true, ...options } = config
  const sessionAtStart = readSession()?.access_token
  if (loading) {
    if (pending === 0) overlay = ElLoading.service({ lock: true, text: '加载中…' })
    pending += 1
  }
  try {
    const response = await http.request(options)
    return response.data
  } catch (error) {
    if (error.response?.status === 401 && auth && sessionAtStart === readSession()?.access_token) {
      clearSession()
      unauthorizedHandler()
    }
    if (!silent && !axios.isCancel(error)) ElMessage.error(errorMessage(error))
    throw error
  } finally {
    if (loading) {
      pending -= 1
      if (pending === 0) {
        overlay?.close()
        overlay = undefined
      }
    }
  }
}

for (const method of ['get', 'delete', 'head', 'options']) {
  request[method] = (url, config = {}) => request({ ...config, url, method })
}
for (const method of ['post', 'put', 'patch']) {
  request[method] = (url, data, config = {}) => request({ ...config, url, method, data })
}
