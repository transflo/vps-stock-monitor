<template>
  <div>
    <!-- 说明 -->
    <div class="page-card">
      <div class="page-title">🆕 新品监控</div>
      <p class="desc-text">
        监控商品列表页（如 WHMCS 产品页），当发现新商品上架时自动通知。
        规则：列表页 URL 为 A，则页面中所有 <code>A/xxx</code> 格式的链接视为独立商品。
      </p>
      <el-form inline>
        <el-form-item label="名称">
          <el-input v-model="newWatch.name" placeholder="监控名称" style="width: 180px;" />
        </el-form-item>
        <el-form-item label="列表页链接">
          <el-input v-model="newWatch.url" placeholder="https://example.com/store/vps" style="width: 380px;" />
        </el-form-item>
        <el-form-item>
          <el-button type="primary" @click="handleAdd">添加监控</el-button>
        </el-form-item>
      </el-form>
    </div>

    <!-- 监控列表 -->
    <div class="page-card">
      <div class="page-title">📋 监控列表（{{ store.watchItems.length }}）</div>
      <el-table :data="store.watchItems" stripe style="width: 100%;" empty-text="暂无新品监控">
        <el-table-column prop="name" label="名称" min-width="150" />
        <el-table-column label="链接" min-width="280">
          <template #default="{ row }">
            <a :href="safeUrl(row.url)" target="_blank" rel="noopener" class="url-link">{{ row.url }}</a>
          </template>
        </el-table-column>
        <el-table-column label="已知商品" width="110" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.initialized" type="primary" size="small">{{ row.product_count }} 个</el-tag>
            <el-tag v-else type="info" size="small">待扫描</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="上次检测" width="100" align="center">
          <template #default="{ row }">
            <span class="check-time">{{ row.last_check ? row.last_check.split(' ')[1] : '-' }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="100" align="center">
          <template #default="{ row }">
            <el-button text type="danger" size="small" @click="handleDelete(row.name)">
              <el-icon><Delete /></el-icon> 删除
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useMonitorStore } from '@/stores/monitor'
import { addWatch, deleteWatch } from '@/api/watch'

const store = useMonitorStore()
const newWatch = ref({ name: '', url: '' })

onMounted(() => store.fetchWatch())

function safeUrl(url) {
  try {
    const u = new URL(url)
    return ['http:', 'https:'].includes(u.protocol) ? url : '#'
  } catch { return '#' }
}

async function handleAdd() {
  if (!newWatch.value.name || !newWatch.value.url) {
    ElMessage.warning('请填写名称和链接')
    return
  }
  try {
    await addWatch(newWatch.value)
    ElMessage.success('新品监控已添加，下次检测时首次扫描')
    newWatch.value = { name: '', url: '' }
    await store.fetchWatch()
  } catch { /* interceptor */ }
}

async function handleDelete(name) {
  try {
    await ElMessageBox.confirm(`确定删除新品监控「${name}」？`, '确认', { type: 'warning' })
    await deleteWatch(name)
    ElMessage.success('已删除')
    await store.fetchWatch()
  } catch { /* cancelled or error */ }
}
</script>

<style lang="scss" scoped>
.desc-text {
  font-size: 13px;
  color: #909399;
  margin-bottom: 16px;
  line-height: 1.6;
  code {
    background: #f5f7fa;
    padding: 2px 6px;
    border-radius: 3px;
    font-size: 12px;
  }
}

.url-link {
  color: #409EFF;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  display: block;
  max-width: 350px;
}

.check-time {
  font-size: 12px;
  color: #909399;
}
</style>
