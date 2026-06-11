<template>
  <div class="navbar">
    <!-- 折叠按钮 -->
    <div class="hamburger" @click="appStore.toggleSidebar()">
      <el-icon :size="20">
        <Fold v-if="!appStore.sidebarCollapsed" />
        <Expand v-else />
      </el-icon>
    </div>

    <!-- 面包屑 -->
    <el-breadcrumb separator="/">
      <el-breadcrumb-item :to="{ path: '/' }">首页</el-breadcrumb-item>
      <el-breadcrumb-item v-if="currentTitle">{{ currentTitle }}</el-breadcrumb-item>
    </el-breadcrumb>

    <!-- 右侧：安全状态 -->
    <div class="navbar-right">
      <template v-if="appStore.security.disabled">
        <el-tag type="warning" effect="dark" size="small">⚠️ 公网限制已禁用</el-tag>
      </template>
      <template v-else-if="appStore.security.locked">
        <el-tag type="success" effect="dark" size="small">🔒 仅内网访问</el-tag>
      </template>
      <template v-else-if="appStore.security.remaining > 0">
        <el-tag type="danger" effect="dark" size="small">
          ⏳ 公网访问将在 {{ Math.ceil(appStore.security.remaining) }}s 后关闭
        </el-tag>
      </template>
      <a href="https://github.com/vpslog/vps-stock-monitor" target="_blank" rel="noopener" class="nav-link">
        <el-icon :size="18"><Link /></el-icon>
      </a>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, onUnmounted } from 'vue'
import { useRoute } from 'vue-router'
import { useAppStore } from '@/stores/app'
import { getSecurityStatus } from '@/api/config'

const route = useRoute()
const appStore = useAppStore()

const currentTitle = computed(() => route.meta?.title || '')

let secTimer = null

async function pollSecurity() {
  try {
    const data = await getSecurityStatus()
    appStore.setSecurity(data)
    if (data.locked || data.disabled) {
      clearInterval(secTimer)
    }
  } catch { /* ignore */ }
}

onMounted(() => {
  pollSecurity()
  secTimer = setInterval(pollSecurity, 2000)
})

onUnmounted(() => clearInterval(secTimer))
</script>

<style lang="scss" scoped>
.hamburger {
  cursor: pointer;
  display: flex;
  align-items: center;
  padding: 0 10px;
  &:hover { color: #409EFF; }
}

.el-breadcrumb {
  margin-left: 8px;
}

.navbar-right {
  margin-left: auto;
  display: flex;
  align-items: center;
  gap: 12px;
}

.nav-link {
  color: #606266;
  display: flex;
  align-items: center;
  &:hover { color: #409EFF; text-decoration: none; }
}
</style>
