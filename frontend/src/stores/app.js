import { defineStore } from 'pinia'
import { ref } from 'vue'

export const useAppStore = defineStore('app', () => {
  const sidebarCollapsed = ref(false)

  const security = ref({
    locked: false,
    disabled: false,
    remaining: 0,
    lockdown_delay: 60
  })

  function toggleSidebar() {
    sidebarCollapsed.value = !sidebarCollapsed.value
  }

  function setSecurity(data) {
    security.value = { ...security.value, ...data }
  }

  return { sidebarCollapsed, security, toggleSidebar, setSecurity }
})
