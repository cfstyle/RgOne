import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { useToast } from '@/composables/useToast'

export const useAuthStore = defineStore('auth', () => {
  const empToken = ref(localStorage.getItem('rgone_emp_token') || '')
  const empNo = ref(localStorage.getItem('rgone_emp_no') || '')
  const empName = ref(localStorage.getItem('rgone_emp_name') || '')

  const adminToken = ref(localStorage.getItem('rgone_admin_token') || '')
  const adminUsername = ref(localStorage.getItem('rgone_admin_username') || '')

  const loginModalVisible = ref(false)
  const loginModalMode = ref<'employee' | 'admin'>('employee')
  const isHandlingUnauthorized = ref(false)
  let unauthorizedLockTimer: ReturnType<typeof setTimeout> | null = null

  const isEmployeeLoggedIn = computed(() => !!empToken.value)
  const isAdminLoggedIn = computed(() => !!adminToken.value)

  function openLoginModal(mode: 'employee' | 'admin' = 'employee') {
    loginModalMode.value = mode
    loginModalVisible.value = true
  }

  function closeLoginModal() {
    loginModalVisible.value = false
  }

  function setEmployeeAuth(token: string, no: string, name: string) {
    empToken.value = token
    empNo.value = no
    empName.value = name
    localStorage.setItem('rgone_emp_token', token)
    localStorage.setItem('rgone_emp_no', no)
    localStorage.setItem('rgone_emp_name', name)
    isHandlingUnauthorized.value = false
    if (unauthorizedLockTimer) {
      clearTimeout(unauthorizedLockTimer)
      unauthorizedLockTimer = null
    }
    loginModalVisible.value = false
  }

  function logoutEmployee() {
    empToken.value = ''
    empNo.value = ''
    empName.value = ''
    localStorage.removeItem('rgone_emp_token')
    localStorage.removeItem('rgone_emp_no')
    localStorage.removeItem('rgone_emp_name')
  }

  function handleSessionExpired() {
    if (isHandlingUnauthorized.value) return
    isHandlingUnauthorized.value = true
    logoutEmployee()
    useToast().warning('登录已过期，请重新登录')
    openLoginModal('employee')
    if (typeof window !== 'undefined') {
      window.dispatchEvent(
        new CustomEvent('rgone:open-login', {
          detail: { mode: 'employee' },
        })
      )
    }
    if (unauthorizedLockTimer) {
      clearTimeout(unauthorizedLockTimer)
    }
    unauthorizedLockTimer = setTimeout(() => {
      isHandlingUnauthorized.value = false
      unauthorizedLockTimer = null
    }, 1000)
  }

  function setAdminAuth(token: string, username: string) {
    adminToken.value = token
    adminUsername.value = username
    localStorage.setItem('rgone_admin_token', token)
    localStorage.setItem('rgone_admin_username', username)
  }

  function logoutAdmin() {
    adminToken.value = ''
    adminUsername.value = ''
    localStorage.removeItem('rgone_admin_token')
    localStorage.removeItem('rgone_admin_username')
  }

  return {
    empToken,
    empNo,
    empName,
    adminToken,
    adminUsername,
    loginModalVisible,
    loginModalMode,
    isHandlingUnauthorized,
    isEmployeeLoggedIn,
    isAdminLoggedIn,
    openLoginModal,
    closeLoginModal,
    setEmployeeAuth,
    logoutEmployee,
    handleSessionExpired,
    setAdminAuth,
    logoutAdmin,
  }
})
