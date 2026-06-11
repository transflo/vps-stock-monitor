import request from '@/utils/request'

export function getWatch() {
  return request.get('/api/watch')
}

export function addWatch(data) {
  return request.post('/api/watch', data)
}

export function deleteWatch(name) {
  return request.delete('/api/watch', { data: { name } })
}
