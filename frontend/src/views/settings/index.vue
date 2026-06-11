<template>
  <div>
    <!-- 通知配置 -->
    <div class="page-card">
      <div class="page-title">📡 通知配置</div>
      <el-form label-position="top" style="max-width: 500px;">
        <el-form-item label="监控间隔（秒）">
          <el-input-number v-model="form.frequency" :min="10" :max="86400" />
        </el-form-item>

        <el-form-item label="通知方式">
          <el-select v-model="form.notice_type" style="width: 100%;">
            <el-option label="Telegram" value="telegram" />
            <el-option label="微信（息知）" value="wechat" />
            <el-option label="自定义 URL" value="custom" />
          </el-select>
        </el-form-item>

        <template v-if="form.notice_type === 'telegram'">
          <el-form-item label="Telegram Bot Token">
            <el-input v-model="form.telegrambot" placeholder="输入 Bot Token" />
          </el-form-item>
          <el-form-item label="Telegram Chat ID">
            <el-input v-model="form.chat_id" placeholder="输入 Chat ID" />
          </el-form-item>
        </template>

        <template v-if="form.notice_type === 'wechat'">
          <el-form-item label="息知 KEY">
            <el-input v-model="form.wechat_key" placeholder="输入息知 KEY" />
          </el-form-item>
        </template>

        <template v-if="form.notice_type === 'custom'">
          <el-form-item label="自定义通知 URL">
            <el-input v-model="form.custom_url" placeholder="https://..." />
          </el-form-item>
        </template>
      </el-form>
    </div>

    <!-- 操作按钮 -->
    <div class="page-card actions-card">
      <el-button type="primary" :loading="saving" @click="saveConfig">
        <el-icon><Check /></el-icon> 保存配置
      </el-button>
      <el-button type="success" @click="exportConfig">
        <el-icon><Download /></el-icon> 导出配置
      </el-button>
      <el-button @click="triggerImport">
        <el-icon><Upload /></el-icon> 导入配置
      </el-button>
      <input ref="fileInput" type="file" accept=".json" style="display: none;" @change="handleImport" />
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useMonitorStore } from '@/stores/monitor'
import { updateConfig, exportConfigUrl, importConfig } from '@/api/config'

const store = useMonitorStore()
const saving = ref(false)
const fileInput = ref(null)

const form = ref({
  frequency: 300,
  telegrambot: '',
  chat_id: '',
  notice_type: 'telegram',
  wechat_key: '',
  custom_url: ''
})

onMounted(async () => {
  await store.fetchConfig()
  form.value = { ...form.value, ...store.config }
})

// 当 store.config 变化时同步到表单
watch(() => store.config, (val) => {
  form.value = { ...form.value, ...val }
}, { deep: true })

async function saveConfig() {
  saving.value = true
  try {
    await updateConfig(form.value)
    await store.fetchConfig()
    ElMessage.success('配置已保存')
  } catch { /* interceptor handles */ }
  saving.value = false
}

function exportConfig() {
  window.location.href = exportConfigUrl()
}

function triggerImport() {
  fileInput.value?.click()
}

async function handleImport(event) {
  const file = event.target.files[0]
  if (!file) return

  try {
    await ElMessageBox.confirm('导入将覆盖当前所有配置（包括监控列表），确定继续？', '导入配置', {
      type: 'warning',
      confirmButtonText: '确定导入',
      cancelButtonText: '取消'
    })
  } catch {
    event.target.value = ''
    return
  }

  try {
    await importConfig(file)
    ElMessage.success('配置已导入并生效')
    await store.fetchConfig()
    await store.fetchStocks()
    await store.fetchWatch()
  } catch { /* interceptor handles */ }

  event.target.value = ''
}
</script>

<style lang="scss" scoped>
.desc-text {
  font-size: 13px;
  color: #909399;
  margin-bottom: 16px;
  line-height: 1.6;
}
.actions-card {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
}
</style>
