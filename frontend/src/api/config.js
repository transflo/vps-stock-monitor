import request from '@/utils/request'

export function getConfig() {
  return request.get('/api/config')
}

export function updateConfig(data) {
  return request.post('/api/config', data)
}

export function exportConfigUrl() {
  return '/api/config/export'
}

export function importConfig(file) {
  const formData = new FormData()
  formData.append('file', file)
  return request.post('/api/config/import', formData, {
    headers: { 'Content-Type': 'multipart/form-data' }
  })
}

export function getSecurityStatus() {
  return request.get('/api/security/status')
}
