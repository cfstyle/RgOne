import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import { useToast } from '@/composables/useToast'
import { getOneChatUrl, setRuntimeOneChatUrl } from '@/utils/onechat'

export type AdminRole = 'super_admin' | 'operator' | 'auditor' | ''

export const useAuthStore = defineStore('auth', () => {
  const empToken = ref(localStorage.getItem('rgone_emp_token') || '')
  const empNo = ref(localStorage.getItem('rgone_emp_no') || '')
  const empName = ref(localStorage.getItem('rgone_emp_name') || '')

  const adminToken = ref(localStorage.getItem('rgone_admin_token') || '')
  const adminUsername = ref(localStorage.getItem('rgone_admin_username') || '')
  const adminRole = ref<AdminRole>((localStorage.getItem('rgone_admin_role') as AdminRole) || '')
  const adminDisplayName = ref(localStorage.getItem('rgone_admin_display_name') || '')

  const loginModalVisible = ref(false)
  const loginModalMode = ref<'employee' | 'admin'>('employee')
  const isHandlingUnauthorized = ref(false)
  const isHandlingAdminUnauthorized = ref(false)
  let unauthorizedLockTimer: ReturnType<typeof setTimeout> | null = null
  let adminUnauthorizedLockTimer: ReturnType<typeof setTimeout> | null = null

  const isEmployeeLoggedIn = computed(() => !!empToken.value)
  const isAdminLoggedIn = computed(() => !!adminToken.value)
  const isSuperAdmin = computed(() => adminRole.value === 'super_admin')
  const isAuditor = computed(() => adminRole.value === 'auditor')
  const canViewAuditLogs = computed(() => adminRole.value === 'super_admin' || adminRole.value === 'auditor')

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
    if (typeof window !== 'undefined') {
      const oidcNext = new URLSearchParams(window.location.search).get('oidc_next') || ''
      if (oidcNext.startsWith('/api/v1/oidc/authorize') && !/[\r\n\\]/.test(oidcNext)) {
        window.location.assign(oidcNext)
      }
    }
  }

  function clearEmployeeLocalOnly() {
    const currentEmp = empNo.value
    empToken.value = ''
    empNo.value = ''
    empName.value = ''
    localStorage.removeItem('rgone_emp_token')
    localStorage.removeItem('rgone_emp_no')
    localStorage.removeItem('rgone_emp_name')
    // 同一工号退出时同步清理管理会话，防止公用浏览器残留旧 Token
    if (currentEmp && adminUsername.value === currentEmp) {
      logoutAdmin()
    }
  }

  async function syncEmployeeSession() {
    if (typeof window === 'undefined') return
    try {
      const res = await fetch('/api/v1/auth/session', {
        method: 'GET',
        credentials: 'same-origin',
        cache: 'no-store',
      })
      if (!res.ok) return
      const data = await res.json() as {
        authenticated?: boolean
        access_token?: string
        emp_no?: string
        name?: string
        onechat_public_url?: string
      }
      if (typeof data.onechat_public_url === 'string') {
        setRuntimeOneChatUrl(data.onechat_public_url)
      }
      if (data.authenticated && data.access_token && data.emp_no) {
        empToken.value = data.access_token
        empNo.value = data.emp_no
        empName.value = data.name || data.emp_no
        localStorage.setItem('rgone_emp_token', data.access_token)
        localStorage.setItem('rgone_emp_no', data.emp_no)
        localStorage.setItem('rgone_emp_name', empName.value)
      } else if (data.authenticated === false && empToken.value) {
        clearEmployeeLocalOnly()
      }
    } catch {
      // 网络波动时保持现有前端状态，避免误踢
    }
  }

  function logoutEmployee() {
    const prevToken = empToken.value
    clearEmployeeLocalOnly()
    if (typeof window !== 'undefined') {
      const headers: Record<string, string> = {}
      if (prevToken) {
        headers.Authorization = `Bearer ${prevToken}`
      }
      void fetch('/api/v1/auth/logout', {
        method: 'POST',
        credentials: 'same-origin',
        headers,
      }).catch(() => undefined)
      // Best-effort 同步触发 OneChat 静默退出（与后端 revoke_employee 构成双重保障）
      void fetch(`${getOneChatUrl()}/api/auth/logout`, {
        method: 'POST',
        mode: 'no-cors',
        credentials: 'include',
      }).catch(() => undefined)
    }
  }

  function syncFromStorageEvent(event: StorageEvent) {
    if (
      event.key !== null &&
      event.key !== 'rgone_emp_token' &&
      event.key !== 'rgone_emp_no' &&
      event.key !== 'rgone_emp_name'
    ) {
      return
    }
    const prevEmp = empNo.value
    const nextToken = localStorage.getItem('rgone_emp_token') || ''
    const nextNo = localStorage.getItem('rgone_emp_no') || ''
    const nextName = localStorage.getItem('rgone_emp_name') || ''
    empToken.value = nextToken
    empNo.value = nextNo
    empName.value = nextName
    if (!nextToken && prevEmp && adminUsername.value === prevEmp) {
      logoutAdmin()
    }
  }

  function handleSessionExpired() {
    if (isHandlingUnauthorized.value) return
    isHandlingUnauthorized.value = true
    // 被动收到 401 仅清理当前端本地缓存，严禁调用 /logout 误杀其他端会话
    clearEmployeeLocalOnly()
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

  function handleAdminSessionExpired() {
    if (isHandlingAdminUnauthorized.value) return
    isHandlingAdminUnauthorized.value = true
    logoutAdmin()
    useToast().warning('管理员登录已过期，请重新登录')
    openLoginModal('admin')
    if (typeof window !== 'undefined') {
      window.dispatchEvent(
        new CustomEvent('rgone:open-login', {
          detail: { mode: 'admin' },
        })
      )
    }
    if (adminUnauthorizedLockTimer) {
      clearTimeout(adminUnauthorizedLockTimer)
    }
    adminUnauthorizedLockTimer = setTimeout(() => {
      isHandlingAdminUnauthorized.value = false
      adminUnauthorizedLockTimer = null
    }, 1000)
  }

  function setAdminAuth(token: string, username: string, role: AdminRole = '', displayName = '') {
    adminToken.value = token
    adminUsername.value = username
    adminRole.value = role
    adminDisplayName.value = displayName || username
    localStorage.setItem('rgone_admin_token', token)
    localStorage.setItem('rgone_admin_username', username)
    if (role) {
      localStorage.setItem('rgone_admin_role', role)
    } else {
      localStorage.removeItem('rgone_admin_role')
    }
    if (displayName || username) {
      localStorage.setItem('rgone_admin_display_name', displayName || username)
    }
  }

  function setAdminMeta(role: AdminRole, displayName = '') {
    adminRole.value = role
    if (role) {
      localStorage.setItem('rgone_admin_role', role)
    }
    if (displayName) {
      adminDisplayName.value = displayName
      localStorage.setItem('rgone_admin_display_name', displayName)
    }
  }

  function logoutAdmin() {
    adminToken.value = ''
    adminUsername.value = ''
    adminRole.value = ''
    adminDisplayName.value = ''
    localStorage.removeItem('rgone_admin_token')
    localStorage.removeItem('rgone_admin_username')
    localStorage.removeItem('rgone_admin_role')
    localStorage.removeItem('rgone_admin_display_name')
  }

  return {
    empToken,
    empNo,
    empName,
    adminToken,
    adminUsername,
    adminRole,
    adminDisplayName,
    loginModalVisible,
    loginModalMode,
    isHandlingUnauthorized,
    isEmployeeLoggedIn,
    isAdminLoggedIn,
    isSuperAdmin,
    isAuditor,
    canViewAuditLogs,
    openLoginModal,
    closeLoginModal,
    setEmployeeAuth,
    clearEmployeeLocalOnly,
    syncEmployeeSession,
    syncFromStorageEvent,
    logoutEmployee,
    handleSessionExpired,
    handleAdminSessionExpired,
    setAdminAuth,
    setAdminMeta,
    logoutAdmin,
  }
})
