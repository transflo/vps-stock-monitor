<template>
  <div>
    <!-- 添加监控 -->
    <div class="page-card">
      <div class="page-title">➕ 添加库存监控</div>
      <el-form inline>
        <el-form-item label="名称">
          <el-input v-model="newStock.name" placeholder="商品名称" style="width: 200px;" />
        </el-form-item>
        <el-form-item label="链接">
          <el-input v-model="newStock.url" placeholder="https://..." style="width: 360px;" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="handleAdd">添加</el-button>
        </el-form-item>
      </el-form>
    </div>

    <!-- 批量添加 -->
    <div class="page-card">
      <div class="bulk-toggle" @click="showBulk = !showBulk">
        <el-icon><ArrowRight v-if="!showBulk" /><ArrowDown v-else /></el-icon>
        {{ showBulk ? '收起批量添加' : '批量添加监控' }}
      </div>
      <div v-if="showBulk" class="bulk-area">
        <p class="hint">每行一条，支持两种格式：<br/>① <b>名称,链接</b>（英文逗号分隔）<br/>② <b>链接</b>（自动用域名作为名称）</p>
        <el-input v-model="bulkText" type="textarea" :rows="6" placeholder="搬瓦工,https://bwh81.net/cart.php?...&#10;https://example.com/vps" />
        <div class="bulk-bottom">
          <span class="parsed-count">已解析 {{ bulkParsed.length }} 条</span>
          <el-button type="primary" :loading="bulkLoading" @click="handleBulkAdd" :disabled="bulkParsed.length === 0">批量添加</el-button>
          <el-button @click="bulkText = ''">清空</el-button>
        </div>
        <div v-if="bulkResult" class="bulk-result">
          <el-tag type="success" v-if="bulkResult.added?.length">添加 {{ bulkResult.added.length }}</el-tag>
          <el-tag type="warning" v-if="bulkResult.skipped?.length">跳过 {{ bulkResult.skipped.length }}</el-tag>
          <el-tag type="danger" v-if="bulkResult.failed?.length">失败 {{ bulkResult.failed.length }}</el-tag>
        </div>
      </div>
    </div>

    <!-- 监控列表 -->
    <div class="page-card">
      <div class="page-title">📦 监控列表（{{ store.stocks.length }}）</div>
      <el-table :data="store.stocks" stripe style="width: 100%;" empty-text="暂无监控项">
        <el-table-column prop="name" label="名称" min-width="150" />
        <el-table-column label="链接" min-width="300">
          <template #default="{ row }">
            <a :href="safeUrl(row.url)" target="_blank" rel="noopener" class="url-link">{{ row.url }}</a>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="100" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.status === true" type="success" effect="dark" size="small">有货</el-tag>
            <el-tag v-else-if="row.status === false" type="danger" effect="dark" size="small">缺货</el-tag>
            <el-tag v-else type="info" size="small">未知</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="100" align="center">
          <template #default="{ row }">
            <el-button type="danger" text size="small" @click="handleDelete(row.name)">
              <el-icon><Delete /></el-icon> 删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useMonitorStore } from '@/stores/monitor'
import { addStock, deleteStock, bulkAddStocks } from '@/api/stock'

const store = useMonitorStore()

const newStock = ref({ name: '', url: '' })
const showBulk = ref(false)
const bulkText = ref('')
const bulkLoading = ref(false)
const bulkResult = ref(null)

onMounted(() => store.fetchStocks())

function safeUrl(url) {
  try {
    const u = new URL(url)
    return ['http:', 'https:'].includes(u.protocol) ? url : '#'
  } catch { return '#' }
}

// 批量解析
const bulkParsed = computed(() => {
  const lines = bulkText.value.split('\n').filter(l => l.trim())
  const items = []
  const nameCount = {}

  for (const line of lines) {
    let name, url
    const trimmed = line.trim()
    if (trimmed.includes(',')) {
      const idx = trimmed.indexOf(',')
      name = trimmed.slice(0, idx).trim()
      url = trimmed.slice(idx + 1).trim()
    } else if (/^https?:\/\//i.test(trimmed)) {
      url = trimmed
      try {
        name = new URL(url).hostname.replace(/^www\./, '')
      } catch { continue }
    } else {
      continue
    }

    if (!name || !url) continue

    // 去重
    nameCount[name] = (nameCount[name] || 0) + 1
    if (nameCount[name] > 1) {
      name = `${name}-${nameCount[name]}`
    }
    items.push({ name, url })
  }
  return items
})

async function handleAdd() {
  if (!newStock.value.name || !newStock.value.url) {
    ElMessage.warning('请填写名称和链接')
    return
  }
  try {
    await addStock(newStock.value)
    ElMessage.success('监控项已添加')
    newStock.value = { name: '', url: '' }
    await store.fetchStocks()
  } catch { /* interceptor */ }
}

async function handleDelete(name) {
  try {
    await ElMessageBox.confirm(`确定删除监控「${name}」？`, '确认', { type: 'warning' })
    await deleteStock(name)
    ElMessage.success('已删除')
    await store.fetchStocks()
  } catch { /* cancelled or error */ }
}

async function handleBulkAdd() {
  if (bulkParsed.value.length === 0) return
  bulkLoading.value = true
  bulkResult.value = null
  try {
    const res = await bulkAddStocks(bulkParsed.value)
    bulkResult.value = res
    if (res.added?.length) {
      ElMessage.success(`成功添加 ${res.added.length} 项`)
      bulkText.value = ''
    }
    await store.fetchStocks()
  } catch { /* interceptor */ }
  bulkLoading.value = false
}
</script>

<style lang="scss" scoped>
.bulk-toggle {
  cursor: pointer;
  color: #409EFF;
  font-weight: 500;
  display: flex;
  align-items: center;
  gap: 6px;
  &:hover { opacity: 0.8; }
}

.bulk-area {
  margin-top: 12px;
  padding-top: 12px;
  border-top: 1px dashed #e4e7ed;
}

.hint {
  font-size: 12px;
  color: #909399;
  margin-bottom: 8px;
  line-height: 1.6;
}

.bulk-bottom {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-top: 10px;
}

.parsed-count {
  font-size: 12px;
  color: #909399;
}

.bulk-result {
  margin-top: 10px;
  display: flex;
  gap: 8px;
}

.url-link {
  color: #409EFF;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  display: block;
  max-width: 400px;
}
</style>
