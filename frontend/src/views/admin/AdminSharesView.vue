<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { Ban, ExternalLink, Eye, Heart, Link2, RefreshCw, RotateCcw, Search, TrendingUp } from 'lucide-vue-next'
import { AdaptiveModal, MdButton, MdSelect, useToast } from '@/components/m3'
import EmployeeAnalyticsDrawer from '@/views/admin/EmployeeAnalyticsDrawer.vue'
import { api } from '@/api'
import { useAuthStore } from '@/stores/auth'
import { formatBeijingTime } from '@/utils/datetime'

type ShareItem = Awaited<ReturnType<typeof api.getAdminShares>>['items'][number]
type ShareSummary = Awaited<ReturnType<typeof api.getAdminShares>>['summary']

const authStore = useAuthStore()
const toast = useToast()

const items = ref<ShareItem[]>([])
const summary = ref<ShareSummary>({
  total_count: 0,
  active_count: 0,
  revoked_count: 0,
  total_views: 0,
  total_likes: 0,
  top_title: '',
  top_short_code: '',
  top_views: 0,
})
const total = ref(0)
const page = ref(1)
const pageSize = 15
const loading = ref(false)
const busy = ref(false)

const keyword = ref('')
const statusFilter = ref('all')
const scopeFilter = ref('all')
const sortBy = ref<'latest' | 'views' | 'likes'>('latest')

const statusOptions = [
  { label: '全部状态', value: 'all' },
  { label: '有效', value: 'active' },
  { label: '已下架', value: 'revoked' },
  { label: '已过期', value: 'expired' },
]

const scopeOptions = [
  { label: '全部范围', value: 'all' },
  { label: '内网可见', value: 'intranet' },
  { label: '登录可见', value: 'login' },
  { label: '仅自己', value: 'private' },
]

const sortOptions: Array<{ value: 'latest' | 'views' | 'likes'; label: string }> = [
  { value: 'latest', label: '最新发布' },
  { value: 'views', label: '浏览最高' },
  { value: 'likes', label: '点赞最高' },
]

const revokingItem = ref<ShareItem | null>(null)
const revokeReason = ref('')

const drawerVisible = ref(false)
const drawerEmpNo = ref('')

const canManage = computed(() => authStore.adminRole === 'super_admin' || authStore.adminRole === 'operator')
const numFmt = new Intl.NumberFormat('zh-CN')

function scopeLabel(scope: string): string {
  if (scope === 'intranet') return '内网可见'
  if (scope === 'login') return '登录可见'
  if (scope === 'private') return '仅自己'
  return scope || '-'
}

function statusMeta(item: ShareItem): { label: string; cls: string } {
  if (item.is_revoked) return { label: '已下架', cls: 'st-revoked' }
  if (item.is_expired) return { label: '已过期', cls: 'st-expired' }
  return { label: '有效', cls: 'st-active' }
}

async function loadShares() {
  loading.value = true
  try {
    const res = await api.getAdminShares({
      page: page.value,
      page_size: pageSize,
      keyword: keyword.value.trim() || undefined,
      status: statusFilter.value,
      access_scope: scopeFilter.value,
      sort_by: sortBy.value,
    })
    items.value = res.items || []
    total.value = res.total || 0
    if (res.summary) summary.value = res.summary
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '加载短链列表失败')
  } finally {
    loading.value = false
  }
}

function applySearch() {
  page.value = 1
  void loadShares()
}

function setSort(next: 'latest' | 'views' | 'likes') {
  if (sortBy.value === next) return
  sortBy.value = next
  page.value = 1
  void loadShares()
}

function openAuthorAnalytics(empNo: string) {
  if (!empNo) return
  drawerEmpNo.value = empNo
  drawerVisible.value = true
}

function openRevokeModal(item: ShareItem) {
  revokingItem.value = item
  revokeReason.value = ''
}

async function confirmRevoke() {
  if (!revokingItem.value || busy.value) return
  busy.value = true
  try {
    await api.forceRevokeAdminShare(revokingItem.value.id, revokeReason.value.trim())
    toast.success(`已强制下架「${revokingItem.value.title}」`)
    revokingItem.value = null
    await loadShares()
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '下架失败')
  } finally {
    busy.value = false
  }
}

async function handleRestore(item: ShareItem) {
  if (busy.value) return
  busy.value = true
  try {
    await api.restoreAdminShare(item.id)
    toast.success(`已恢复上架「${item.title}」`)
    await loadShares()
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '恢复失败')
  } finally {
    busy.value = false
  }
}

onMounted(() => {
  void loadShares()
})
</script>

<template>
  <div class="admin-shares-view">
    <div class="page-top-bar">
      <div>
        <h2 class="page-title">全行短链分享治理</h2>
        <p class="page-desc">审查 AI 分析成果短链、查看热度排行，支持强制下架与恢复上架并全程留痕审计</p>
      </div>
      <MdButton variant="tonal" :disabled="loading" @click="loadShares">
        <RefreshCw :size="15" :class="{ rotating: loading }" />
        <span>刷新</span>
      </MdButton>
    </div>

    <!-- 4 张 KPI 卡片（对齐 AdminDashboardView 竖向两段式规范） -->
    <div class="kpi-grid">
      <div class="kpi-elevated-card studio-elevated-card">
        <div class="kpi-card-top">
          <div class="kpi-icon-base"><Link2 :size="20" /></div>
          <span class="status-pill neutral">有效 {{ summary.active_count }} · 下架 {{ summary.revoked_count }}</span>
        </div>
        <div class="kpi-card-bottom">
          <span class="kpi-label">全行短链总数</span>
          <div class="kpi-number-row">
            <span class="kpi-number tabular-nums">{{ numFmt.format(summary.total_count) }}</span>
            <span class="kpi-unit">条</span>
          </div>
        </div>
      </div>

      <div class="kpi-elevated-card studio-elevated-card">
        <div class="kpi-card-top">
          <div class="kpi-icon-base"><Eye :size="20" /></div>
          <span class="status-pill neutral">全行累计</span>
        </div>
        <div class="kpi-card-bottom">
          <span class="kpi-label">累计浏览量</span>
          <div class="kpi-number-row">
            <span class="kpi-number tabular-nums">{{ numFmt.format(summary.total_views) }}</span>
            <span class="kpi-unit">次</span>
          </div>
        </div>
      </div>

      <div class="kpi-elevated-card studio-elevated-card">
        <div class="kpi-card-top">
          <div class="kpi-icon-base"><Heart :size="20" /></div>
          <span class="status-pill success">全行互动</span>
        </div>
        <div class="kpi-card-bottom">
          <span class="kpi-label">累计点赞量</span>
          <div class="kpi-number-row">
            <span class="kpi-number tabular-nums">{{ numFmt.format(summary.total_likes) }}</span>
            <span class="kpi-unit">次</span>
          </div>
        </div>
      </div>

      <div class="kpi-elevated-card studio-elevated-card">
        <div class="kpi-card-top">
          <div class="kpi-icon-base"><TrendingUp :size="20" /></div>
          <span class="status-pill neutral">热度 Top 1</span>
        </div>
        <div class="kpi-card-bottom">
          <span class="kpi-label kpi-label-ellipsis" :title="summary.top_title || '暂无热门短链'">
            {{ summary.top_title || '暂无热门短链' }}
          </span>
          <div class="kpi-number-row">
            <span class="kpi-number tabular-nums">{{ summary.top_short_code ? numFmt.format(summary.top_views) : '0' }}</span>
            <span class="kpi-unit">次浏览</span>
          </div>
        </div>
      </div>
    </div>

    <!-- 筛选栏 -->
    <div class="filter-bar studio-elevated-card">
      <div class="kw-wrap">
        <Search :size="15" class="kw-icon" />
        <input
          v-model="keyword"
          type="text"
          class="f-input kw-input"
          placeholder="搜索标题、短码、作者工号、姓名或部门..."
          @keyup.enter="applySearch"
        />
      </div>
      <MdSelect v-model="statusFilter" :options="statusOptions" size="sm" class="f-select" @change="applySearch" />
      <MdSelect v-model="scopeFilter" :options="scopeOptions" size="sm" class="f-select" @change="applySearch" />
      <div class="sort-group" role="group" aria-label="排序方式">
        <button
          v-for="opt in sortOptions"
          :key="opt.value"
          type="button"
          :class="['sort-btn', { active: sortBy === opt.value }]"
          @click="setSort(opt.value)"
        >
          {{ opt.label }}
        </button>
      </div>
      <MdButton variant="filled" @click="applySearch">查询</MdButton>
    </div>

    <!-- 列表表格 -->
    <div class="table-card studio-elevated-card">
      <table class="shares-table">
        <thead>
          <tr>
            <th>标题 / 短码</th>
            <th>作者</th>
            <th>部门</th>
            <th>范围</th>
            <th class="num">浏览 / 点赞</th>
            <th>状态</th>
            <th>创建时间</th>
            <th style="text-align: right">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="!loading && items.length === 0">
            <td colspan="8" class="empty-cell">暂无匹配的短链分享记录</td>
          </tr>
          <tr v-for="item in items" :key="item.id">
            <td class="title-col">
              <div class="title-main" :title="item.title">{{ item.title }}</div>
              <span class="mono sub-code">/s/{{ item.short_code }}</span>
            </td>
            <td class="nowrap">
              <button
                type="button"
                class="author-link"
                :title="`查看 ${item.emp_name || item.emp_no} 全景画像`"
                @click="openAuthorAnalytics(item.emp_no)"
              >
                {{ item.emp_name || item.emp_no }}
              </button>
              <div class="mono sub-emp">{{ item.emp_no }}</div>
            </td>
            <td>{{ item.department || '-' }}</td>
            <td class="nowrap"><span class="scope-pill">{{ scopeLabel(item.access_scope) }}</span></td>
            <td class="num mono nowrap">
              <strong>{{ numFmt.format(item.view_count) }}</strong>
              <span class="muted"> / {{ numFmt.format(item.like_count) }}</span>
            </td>
            <td class="nowrap">
              <span class="status-pill" :class="statusMeta(item).cls">{{ statusMeta(item).label }}</span>
            </td>
            <td class="mono nowrap">{{ formatBeijingTime(item.created_at) }}</td>
            <td style="text-align: right">
              <div class="row-actions">
                <a
                  :href="`/s/${item.short_code}`"
                  target="_blank"
                  rel="noopener noreferrer"
                  class="row-btn"
                  title="新窗口预览短链"
                >
                  <ExternalLink :size="14" />
                  <span>预览</span>
                </a>
                <button
                  v-if="canManage && !item.is_revoked"
                  type="button"
                  class="row-btn danger"
                  title="强制下架"
                  @click="openRevokeModal(item)"
                >
                  <Ban :size="14" />
                  <span>下架</span>
                </button>
                <button
                  v-else-if="canManage && item.is_revoked"
                  type="button"
                  class="row-btn ok"
                  title="恢复上架"
                  @click="handleRestore(item)"
                >
                  <RotateCcw :size="14" />
                  <span>恢复</span>
                </button>
              </div>
            </td>
          </tr>
        </tbody>
      </table>

      <div v-if="total > pageSize" class="table-pagination">
        <button class="p-btn" :disabled="page <= 1" @click="page--; loadShares()">上一页</button>
        <span class="p-info">第 {{ page }} 页 / 共 {{ Math.ceil(total / pageSize) }} 页（总计 {{ total }} 条）</span>
        <button class="p-btn" :disabled="page >= Math.ceil(total / pageSize)" @click="page++; loadShares()">下一页</button>
      </div>
    </div>

    <AdaptiveModal
      :model-value="!!revokingItem"
      title="强制下架短链"
      max-width="460px"
      @update:model-value="!busy && !$event && (revokingItem = null)"
    >
      <div class="revoke-body">
        <p>确定强制下架「<strong>{{ revokingItem?.title }}</strong>」（<code>/s/{{ revokingItem?.short_code }}</code>）吗？下架后员工将无法继续访问。</p>
        <textarea
          v-model="revokeReason"
          class="reason-input"
          rows="3"
          maxlength="256"
          placeholder="可选填写下架原因（将写入安全审计日志）..."
        />
      </div>
      <template #actions>
        <MdButton variant="text" :disabled="busy" @click="revokingItem = null">取消</MdButton>
        <MdButton variant="filled" :disabled="busy" @click="confirmRevoke">确认下架</MdButton>
      </template>
    </AdaptiveModal>

    <EmployeeAnalyticsDrawer v-model:visible="drawerVisible" :emp-no="drawerEmpNo" />
  </div>
</template>

<style scoped>
.admin-shares-view {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.page-top-bar {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  flex-wrap: wrap;
}

.page-title {
  margin: 0;
  font-size: 20px;
  font-weight: 700;
  color: var(--md-sys-color-on-surface);
}

.page-desc {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 18px;
}

.kpi-elevated-card {
  padding: 22px;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 20px;
  min-width: 0;
}

.kpi-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.kpi-icon-base {
  width: 40px;
  height: 40px;
  border-radius: 12px;
  background-color: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface);
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.kpi-card-bottom {
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}

.kpi-label {
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.kpi-label-ellipsis {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.kpi-number-row {
  display: flex;
  align-items: baseline;
  gap: 6px;
}

.kpi-number {
  font-size: 28px;
  font-weight: 700;
  line-height: 1.1;
  font-variant-numeric: tabular-nums;
  color: var(--md-sys-color-on-surface);
  font-family: "Plus Jakarta Sans", sans-serif;
}

.kpi-unit {
  font-size: 13px;
  color: var(--md-sys-color-outline);
}

.filter-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 12px 14px;
  border-radius: 12px;
}

.kw-wrap {
  position: relative;
  display: inline-flex;
  align-items: center;
  flex: 1 1 240px;
  min-width: 220px;
}

.kw-icon {
  position: absolute;
  left: 10px;
  color: var(--md-sys-color-on-surface-variant);
  pointer-events: none;
}

.f-input {
  height: 36px;
  width: 100%;
  padding: 0 12px 0 32px;
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: 10px;
  background: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
  font-size: 13px;
}

.f-select {
  min-width: 126px;
}

.sort-group {
  display: inline-flex;
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: 10px;
  overflow: hidden;
  background: var(--md-sys-color-surface);
}

.sort-btn {
  padding: 7px 11px;
  border: 0;
  background: transparent;
  color: var(--md-sys-color-on-surface-variant);
  font-size: 12px;
  cursor: pointer;
  white-space: nowrap;
}

.sort-btn.active {
  background: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
  font-weight: 600;
}

.table-card {
  border-radius: 14px;
  overflow-x: auto;
}

.shares-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
}

.shares-table th,
.shares-table td {
  padding: 11px 12px;
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  text-align: left;
}

.shares-table th {
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
  color: var(--md-sys-color-on-surface-variant);
  background: var(--md-sys-color-surface-container-low);
}

.num {
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.nowrap {
  white-space: nowrap;
}

.title-col {
  max-width: 280px;
}

.title-main {
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.sub-code,
.sub-emp {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.author-link {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--md-sys-color-primary);
  font: inherit;
  font-weight: 500;
  cursor: pointer;
}

.author-link:hover {
  text-decoration: underline;
}

.scope-pill,
.status-pill {
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
}

.scope-pill {
  background: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface-variant);
}

.st-active { background: color-mix(in srgb, #10b981 12%, transparent); color: #059669; }
.st-revoked { background: color-mix(in srgb, #d9534f 12%, transparent); color: #b42318; }
.st-expired { background: var(--md-sys-color-surface-container-high); color: var(--md-sys-color-on-surface-variant); }

.row-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.row-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 9px;
  border-radius: 8px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
  font-size: 12px;
  text-decoration: none;
  cursor: pointer;
  white-space: nowrap;
}

.row-btn.danger { color: #b42318; border-color: rgba(217, 83, 79, 0.35); }
.row-btn.ok { color: #059669; border-color: rgba(16, 185, 129, 0.35); }

.revoke-body p {
  margin: 0 0 10px;
  font-size: 13px;
  line-height: 1.5;
}

.reason-input {
  width: 100%;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
  font-size: 13px;
  resize: vertical;
}

.empty-cell {
  text-align: center !important;
  padding: 36px !important;
  color: var(--md-sys-color-on-surface-variant);
}

.table-pagination {
  display: flex;
  justify-content: flex-end;
  align-items: center;
  gap: 10px;
  padding: 12px;
}

.p-btn {
  padding: 5px 12px;
  border-radius: 8px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
  font-size: 13px;
  cursor: pointer;
}

.p-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.p-info { font-size: 12px; color: var(--md-sys-color-on-surface-variant); }
.muted { color: var(--md-sys-color-on-surface-variant); }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
.rotating { animation: sh-spin 1s linear infinite; }
@keyframes sh-spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }

@media (max-width: 1100px) {
  .kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
