import { defineStore } from 'pinia'
import { ref } from 'vue'
import { getConfig } from '@/api/config'
import { getStocks } from '@/api/stock'
import { getWatch } from '@/api/watch'
import { getLogs } from '@/api/log'

export const useMonitorStore = defineStore('monitor', () => {
  // ── Config ──
  const config = ref({
    frequency: 300,
    telegrambot: '',
    chat_id: '',
    notice_type: 'telegram',
    wechat_key: '',
    custom_url: ''
  })

  async function fetchConfig() {
    const data = await getConfig()
    config.value = { ...config.value, ...data }
  }

  // ── Stocks ──
  const stocks = ref([])

  async function fetchStocks() {
    stocks.value = await getStocks()
  }

  // ── Watch ──
  const watchItems = ref([])

  async function fetchWatch() {
    watchItems.value = await getWatch()
  }

  // ── Logs ──
  const logs = ref([])
  const logSince = ref(0)

  async function fetchLogs() {
    const entries = await getLogs(logSince.value)
    if (entries && entries.length > 0) {
      logs.value.push(...entries)
      // 限制最多 500 条
      if (logs.value.length > 500) {
        logs.value = logs.value.slice(-500)
      }
      logSince.value = entries[entries.length - 1].id
    }
  }

  function clearLogs() {
    logs.value = []
  }

  // ── Computed helpers ──
  function getInStockCount() {
    return stocks.value.filter(s => s.status === true).length
  }

  function getOutOfStockCount() {
    return stocks.value.filter(s => s.status === false).length
  }

  return {
    config, fetchConfig,
    stocks, fetchStocks,
    watchItems, fetchWatch,
    logs, logSince, fetchLogs, clearLogs,
    getInStockCount, getOutOfStockCount
  }
})
