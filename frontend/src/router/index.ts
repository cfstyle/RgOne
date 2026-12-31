import { createRouter, createWebHistory } from 'vue-router'
import PortalLayout from '@/layouts/PortalLayout.vue'
import AdminLayout from '@/layouts/AdminLayout.vue'

const router = createRouter({
  history: createWebHistory(),
  scrollBehavior(to, _from, savedPosition) {
    if (savedPosition) return savedPosition
    if (
      (to.name === 'harness-guide' && /^#step-(?:[1-9]|1[0-2])$/.test(to.hash)) ||
      (to.name === 'home-guide' && to.hash === '#harness-config')
    ) {
      return { el: to.hash, top: 88 }
    }
    if (to.name === 'harness-guide') return { top: 0 }
    return false
  },
  routes: [
    {
      path: '/embed/workbench',
      name: 'embed-workbench',
      component: () => import('@/views/portal/EmbedWorkbenchView.vue'),
    },
    {
      path: '/s/:code',
      name: 'share-snapshot',
      component: () => import('@/views/portal/ShareSnapshotView.vue'),
    },
    {
      path: '/docs/onechat',
      name: 'onechat-guide',
      component: () => import('@/views/portal/OneChatGuideView.vue'),
    },
    // 员工门户体系 (Portal Track)
    {
      path: '/',
      component: PortalLayout,
      children: [
        {
          path: '',
          name: 'portal-home',
          component: () => import('@/views/portal/PortalHomeView.vue'),
        },
        {
          path: 'quickstart',
          name: 'home-guide',
          component: () => import('@/views/portal/HomeGuideView.vue'),
        },
        {
          path: 'harness-guide',
          name: 'harness-guide',
          component: () => import('@/views/portal/HarnessGuideView.vue'),
        },
        {
          path: 'capabilities',
          name: 'capabilities',
          component: () => import('@/views/portal/CapabilitiesView.vue'),
        },
        {
          path: 'plugins',
          name: 'plugins',
          component: () => import('@/views/portal/PluginsMarketView.vue'),
        },
        {
          path: 'workspace',
          name: 'workspace',
          component: () => import('@/views/portal/WorkspaceView.vue'),
        },
        {
          path: 'downloads',
          name: 'downloads',
          component: () => import('@/views/portal/DownloadsView.vue'),
        },
        {
          path: 'articles',
          name: 'articles',
          component: () => import('@/views/portal/ArticlesView.vue'),
        },
        {
          path: 'changelog',
          name: 'changelog',
          component: () => import('@/views/portal/ChangelogView.vue'),
        },
        {
          path: 'about',
          redirect: '/changelog',
        },
      ],
    },
    // 后台管理体系 (Admin Track)
    {
      path: '/admin',
      component: AdminLayout,
      children: [
        {
          path: '',
          redirect: '/admin/dashboard',
        },
        {
          path: 'dashboard',
          name: 'admin-dashboard',
          component: () => import('@/views/admin/AdminDashboardView.vue'),
        },
        {
          path: 'monitor',
          name: 'admin-monitor',
          component: () => import('@/views/admin/AdminMonitorView.vue'),
        },
        {
          path: 'employees',
          name: 'admin-employees',
          component: () => import('@/views/admin/AdminEmployeesView.vue'),
        },
        {
          path: 'tokens',
          name: 'admin-tokens',
          component: () => import('@/views/admin/AdminTokensView.vue'),
        },
        {
          path: 'files',
          name: 'admin-files',
          component: () => import('@/views/admin/AdminFilesView.vue'),
        },
        {
          path: 'articles',
          name: 'admin-articles',
          component: () => import('@/views/admin/AdminArticlesView.vue'),
        },
        {
          path: 'mcp-hub',
          name: 'admin-mcp-hub',
          component: () => import('@/views/admin/AdminMcpHubView.vue'),
        },
        {
          path: 'workbench',
          name: 'admin-workbench',
          component: () => import('@/views/admin/AdminWorkbenchView.vue'),
        },
        {
          path: 'plugins',
          name: 'admin-plugins',
          component: () => import('@/views/admin/AdminPluginsView.vue'),
        },
        {
          path: 'shares',
          name: 'admin-shares',
          component: () => import('@/views/admin/AdminSharesView.vue'),
        },
        {
          path: 'feedback',
          name: 'admin-feedback',
          component: () => import('@/views/admin/AdminFeedbackView.vue'),
        },
        {
          path: 'audit-logs',
          name: 'admin-audit-logs',
          component: () => import('@/views/admin/AdminAuditLogsView.vue'),
        },
        {
          path: 'settings',
          name: 'admin-settings',
          component: () => import('@/views/admin/AdminSettingsView.vue'),
        },
      ],
    },
    {
      path: '/:pathMatch(.*)*',
      redirect: '/',
    },
  ],
})

// Web 安全防范：协议合法性校验，拦截恶意伪协议重定向
router.beforeEach((to, _from, next) => {
  if (to.query.redirect) {
    const redirectUrl = String(to.query.redirect)
    if (/^\s*(javascript|data|vbscript):/i.test(redirectUrl)) {
      next({ path: '/' })
      return
    }
  }
  next()
})

export default router
