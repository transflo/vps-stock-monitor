import request from '@/utils/request'

export function getLogs(since = 0) {
  return request.get('/api/logs', { params: { since } })
}
