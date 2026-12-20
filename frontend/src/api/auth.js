import request from '../utils/request.js'

export function login(credentials) {
  return request({ url: '/login', method: 'post', data: credentials, auth: false })
}
