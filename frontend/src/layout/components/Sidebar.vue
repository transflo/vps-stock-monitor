<template>
  <div class="sidebar-container">
    <div class="sidebar-logo">
      <span class="logo-icon">📡</span>
      <span class="logo-text">VPS Monitor</span>
    </div>
    <el-menu
      :default-active="activeMenu"
      :collapse="appStore.sidebarCollapsed"
      :collapse-transition="false"
      router
    >
      <el-menu-item
        v-for="route in menuRoutes"
        :key="route.path"
        :index="route.path"
      >
        <el-icon><component :is="route.meta.icon" /></el-icon>
        <template #title>{{ route.meta.title }}</template>
      </el-menu-item>
    </el-menu>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAppStore } from '@/stores/app'

const route = useRoute()
const router = useRouter()
const appStore = useAppStore()

const menuRoutes = computed(() => {
  const layout = router.options.routes.find(r => r.path === '/')
  return layout ? layout.children : []
})

const activeMenu = computed(() => route.path)
</script>
