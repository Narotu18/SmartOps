const KEY = 'smartops.session'
const listeners = new Set()

export function readSession() {
  try {
    const data = JSON.parse(sessionStorage.getItem(KEY) || 'null')
    if (data && typeof data.access_token === 'string' && data.access_token && Date.parse(data.expires_at) > Date.now() && data.user) {
      return data
    }
  } catch {
    return null
  }
  return null
}

export function saveSession(data) {
  if (!data?.access_token || !data.user || !(Date.parse(data.expires_at) > Date.now())) {
    throw new Error('登录响应缺少有效的令牌、用户或过期时间')
  }
  sessionStorage.setItem(KEY, JSON.stringify(data))
  listeners.forEach((listener) => listener(data))
}

export function clearSession() {
  sessionStorage.removeItem(KEY)
  listeners.forEach((listener) => listener(null))
}

export function onSessionChange(listener) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}
