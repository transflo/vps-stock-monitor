<template>
  <div class="page-card logs-page">
    <div class="logs-header">
      <div class="page-title">📝 监控日志</div>
      <div class="logs-actions">
        <el-checkbox v-model="autoScroll" label="自动滚动" size="small" />
        <el-button size="small" @click="store.clearLogs()">清空</el-button>
      </div>
    </div>
    <div ref="logContainer" class="log-container">
      <div v-if="store.logs.length === 0" class="log-empty">等待日志...</div>
      <div v-for="entry in store.logs" :key="entry.id" class="log-line" :class="logClass(entry.message)">
        <span class="log-time">{{ entry.time }}</span>
        <span v-html="formatLog(entry.message)"></span>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted, nextTick, watch } from 'vue'
import { useMonitorStore } from '@/stores/monitor'

const store = useMonitorStore()
const autoScroll = ref(true)
const logContainer = ref(null)
let timer = null

function logClass(msg) {
  if (/\[(监控)\]/.test(msg)) return 'log-tag-monitor'
  if (/\[(通知)\]/.test(msg)) return 'log-tag-notify'
  if (/\[(异常|错误|拦截)\]/.test(msg)) return 'log-tag-error'
  if (/\[(代理|直连)\]/.test(msg)) return 'log-tag-proxy'
  if (/\[(安全)\]/.test(msg)) return 'log-tag-security'
  if (/\[(AI)\]/.test(msg)) return 'log-tag-ai'
  if (/\[(新品)\]/.test(msg)) return 'log-tag-watch'
  return 'log-tag-info'
}

function escapeHtml(text) {
  const map = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }
  return text.replace(/[&<>"']/g, c => map[c])
}

function formatLog(msg) {
  return escapeHtml(msg)
    .replace(/\[(监控|通知|异常|错误|拦截|代理|安全|直连|新品|AI)\]/g, '<b>[$1]</b>')
    .replace(/(🟢|🔴|⚪|🚀|🎉|🆕|✓|⚠️)/g, '<span class="log-icon">$1</span>')
}

function scrollToBottom() {
  if (autoScroll.value && logContainer.value) {
    nextTick(() => {
      logContainer.value.scrollTop = logContainer.value.scrollHeight
    })
  }
}

watch(() => store.logs.length, scrollToBottom)

onMounted(() => {
  store.fetchLogs()
  timer = setInterval(() => store.fetchLogs(), 2000)
})

onUnmounted(() => clearInterval(timer))
</script>

<style lang="scss" scoped>
.logs-page {
  display: flex;
  flex-direction: column;
  height: calc(100vh - 110px);
}

.logs-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12px;
}

.logs-actions {
  display: flex;
  align-items: center;
  gap: 10px;
}

.log-container {
  flex: 1;
  background: #1e1e2e;
  border-radius: 8px;
  padding: 14px;
  overflow-y: auto;
  font-family: 'JetBrains Mono', 'Fira Code', 'Consolas', monospace;
  font-size: 13px;
  line-height: 1.7;

  &::-webkit-scrollbar { width: 6px; }
  &::-webkit-scrollbar-thumb { background: #45475a; border-radius: 3px; }
  &::-webkit-scrollbar-track { background: transparent; }
}

.log-line {
  white-space: pre-wrap;
  word-break: break-all;
  padding: 1px 0;
}

.log-time {
  color: #6c7086;
  margin-right: 8px;
  user-select: none;
}

.log-empty {
  color: #6c7086;
  text-align: center;
  padding: 40px 0;
}

.log-tag-monitor { color: #89b4fa; }
.log-tag-notify  { color: #a6e3a1; }
.log-tag-error   { color: #f38ba8; }
.log-tag-proxy   { color: #fab387; }
.log-tag-security { color: #f9e2af; }
.log-tag-ai      { color: #cba6f7; }
.log-tag-watch   { color: #94e2d5; }
.log-tag-info    { color: #cdd6f4; }

:deep(.log-icon) { margin-right: 2px; }
:deep(b) { font-weight: 600; }
</style>
