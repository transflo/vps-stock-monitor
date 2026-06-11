import request from '@/utils/request'

export function getStocks() {
  return request.get('/api/stocks')
}

export function addStock(data) {
  return request.post('/api/stocks', data)
}

export function deleteStock(name) {
  return request.delete('/api/stocks', { data: { name } })
}

export function bulkAddStocks(items) {
  return request.post('/api/stocks/bulk', items)
}
