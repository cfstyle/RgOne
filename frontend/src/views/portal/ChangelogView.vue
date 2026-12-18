<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  History,
  Search,
  Sparkles,
  Wrench,
  Zap,
  Calendar,
  Layers,
  Building2,
  X,
} from 'lucide-vue-next'
import {
  KIND_META,
  PLATFORM_CURRENT_VERSION,
  PLATFORM_MILESTONES,
  PLATFORM_ORIGIN_INFO,
  PROJECT_META,
  type ChangeKind,
  type ReleaseMilestone,
  type ReleaseProject,
} from '@/constants/platformReleases'

type ProjectFilter = 'all' | ReleaseProject
type KindFilter = 'all' | ChangeKind

const activeProject = ref<ProjectFilter>('all')
const activeKind = ref<KindFilter>('all')
const keyword = ref('')

const projectTabs: Array<{ key: ProjectFilter; label: string }> = [
  { key: 'all', label: '全部项目' },
  { key: 'rgone', label: 'One 门户' },
  { key: 'ach', label: '能力网关 (ACH)' },
  { key: 'plugins', label: 'DSH 插件' },
]

const kindTabs: Array<{ key: KindFilter; label: string }> = [
  { key: 'all', label: '全部类型' },
  { key: 'feat', label: '新增' },
  { key: 'improve', label: '优化' },
  { key: 'fix', label: '修复' },
]

const totalEntriesCount = computed(() =>
  PLATFORM_MILESTONES.reduce((sum, m) => sum + m.entries.length, 0)
)

const filteredMilestones = computed<ReleaseMilestone[]>(() => {
  const kw = keyword.value.trim().toLowerCase()
  const result: ReleaseMilestone[] = []

  for (const milestone of PLATFORM_MILESTONES) {
    const milestoneText = `${milestone.version} ${milestone.title} ${milestone.summary} ${milestone.date}`.toLowerCase()
    const entries = milestone.entries.filter((entry) => {
      if (activeProject.value !== 'all' && entry.project !== activeProject.value) {
        return false
      }
      if (activeKind.value !== 'all' && entry.kind !== activeKind.value) {
        return false
      }
      if (kw) {
        const entryText = `${entry.title} ${entry.detail || ''} ${PROJECT_META[entry.project].label}`.toLowerCase()
        return entryText.includes(kw) || milestoneText.includes(kw)
      }
      return true
    })

    if (entries.length > 0) {
      result.push({ ...milestone, entries })
    }
  }

  return result
})

const filteredEntryCount = computed(() =>
  filteredMilestones.value.reduce((sum, m) => sum + m.entries.length, 0)
)

function summarizeMilestoneCounts(milestone: ReleaseMilestone): string {
  const feat = milestone.entries.filter((e) => e.kind === 'feat').length
  const improve = milestone.entries.filter((e) => e.kind === 'improve').length
  const fix = milestone.entries.filter((e) => e.kind === 'fix').length
  const parts: string[] = []
  if (feat > 0) parts.push(`${feat} 项新增`)
  if (improve > 0) parts.push(`${improve} 项优化`)
  if (fix > 0) parts.push(`${fix} 项修复`)
  return parts.join(' · ')
}

function resetFilters() {
  activeProject.value = 'all'
  activeKind.value = 'all'
  keyword.value = ''
}

function getKindIcon(kind: ChangeKind) {
  if (kind === 'feat') return Sparkles
  if (kind === 'improve') return Zap
  return Wrench
}

onMounted(() => {
  try {
    localStorage.setItem('rgone_seen_release', PLATFORM_CURRENT_VERSION)
    window.dispatchEvent(new CustomEvent('rgone:release-seen'))
  } catch {
    // 忽略受限环境存储异常
  }
})
</script>

<template>
  <div class="changelog-page">
    <!-- 门户标准无框通透页头 -->
    <header class="page-header">
      <div class="header-main">
        <div class="title-row">
          <h1 class="type-title-lg page-title">更新日志</h1>
          <span class="version-pill font-mono type-meta">v{{ PLATFORM_CURRENT_VERSION }}</span>
        </div>
        <p class="type-body page-desc">{{ PLATFORM_ORIGIN_INFO.summary }}</p>
      </div>

      <div class="origin-grid">
        <div class="origin-item">
          <span class="origin-label type-meta">
            <Calendar :size="14" />
            <span>ACH 孵化起点</span>
          </span>
          <span class="origin-value font-mono tabular-nums">{{ PLATFORM_ORIGIN_INFO.achCreatedDate }}</span>
        </div>
        <div class="origin-item">
          <span class="origin-label type-meta">
            <Calendar :size="14" />
            <span>RgOne 立项起点</span>
          </span>
          <span class="origin-value font-mono tabular-nums">{{ PLATFORM_ORIGIN_INFO.rgoneCreatedDate }}</span>
        </div>
        <div class="origin-item">
          <span class="origin-label type-meta">
            <Layers :size="14" />
            <span>演进规模</span>
          </span>
          <span class="origin-value tabular-nums">{{ PLATFORM_MILESTONES.length }} 期 / {{ totalEntriesCount }} 项</span>
        </div>
        <div class="origin-item">
          <span class="origin-label type-meta">
            <Building2 :size="14" />
            <span>维护团队</span>
          </span>
          <span class="origin-value">{{ PLATFORM_ORIGIN_INFO.maintainer }}</span>
        </div>
      </div>
    </header>

    <!-- 轻量筛选工具栏 -->
    <section class="toolbar">
      <div class="toolbar-left">
        <div class="segment-group" role="tablist" aria-label="按项目筛选">
          <button
            v-for="tab in projectTabs"
            :key="tab.key"
            type="button"
            class="seg-btn type-meta md-state-layer"
            :class="{ active: activeProject === tab.key }"
            @click="activeProject = tab.key"
          >
            {{ tab.label }}
          </button>
        </div>

        <div class="kind-group" role="tablist" aria-label="按变更类型筛选">
          <button
            v-for="tab in kindTabs"
            :key="tab.key"
            type="button"
            class="kind-pill type-meta md-state-layer"
            :class="{ active: activeKind === tab.key }"
            @click="activeKind = tab.key"
          >
            {{ tab.label }}
          </button>
        </div>
      </div>

      <div class="toolbar-right">
        <div class="search-box">
          <Search :size="16" class="search-icon" />
          <input
            v-model="keyword"
            type="text"
            class="search-input"
            placeholder="搜索功能、修复或服务（如 OA、分享、ticm）..."
          />
          <button
            v-if="keyword || activeProject !== 'all' || activeKind !== 'all'"
            type="button"
            class="clear-btn"
            title="重置筛选"
            @click="resetFilters"
          >
            <X :size="14" />
          </button>
        </div>
      </div>
    </section>

    <div class="result-bar type-meta">
      <History :size="14" />
      <span>当前展示 {{ filteredMilestones.length }} 个里程碑，共 {{ filteredEntryCount }} 条更新记录</span>
    </div>

    <!-- 空状态 -->
    <div v-if="filteredMilestones.length === 0" class="empty-state studio-elevated-card">
      <p class="type-body">没有匹配当前筛选条件的更新记录。</p>
      <button type="button" class="reset-btn type-meta" @click="resetFilters">清空筛选条件</button>
    </div>

    <!-- 桌面端双栏时间线 -->
    <div v-else class="timeline-list">
      <article
        v-for="milestone in filteredMilestones"
        :key="milestone.id"
        class="timeline-row"
      >
        <!-- 左栏：Sticky 日期与版本锚点 -->
        <aside class="milestone-aside">
          <div class="aside-sticky">
            <div class="aside-ver-row">
              <span class="aside-ver font-mono type-meta" :class="{ highlight: milestone.highlight }">
                {{ milestone.version }}
              </span>
              <span v-if="milestone.highlight" class="latest-tag type-meta">最新</span>
            </div>
            <div class="aside-date font-mono tabular-nums">{{ milestone.date }}</div>
            <div class="aside-counts type-meta">{{ summarizeMilestoneCounts(milestone) }}</div>
          </div>
        </aside>

        <!-- 中间时间轴竖线 -->
        <div class="timeline-axis" aria-hidden="true">
          <span class="axis-dot" :class="{ highlight: milestone.highlight }" />
          <span class="axis-line" />
        </div>

        <!-- 右栏：版本里程碑卡片 -->
        <div class="milestone-card-wrap">
          <section
            class="milestone-card studio-elevated-card"
            :class="{ 'is-latest': milestone.highlight }"
          >
            <header class="card-header">
              <h2 class="type-title-md card-title">{{ milestone.title }}</h2>
              <p class="type-body card-summary">{{ milestone.summary }}</p>
            </header>

            <ul class="entry-list">
              <li
                v-for="(entry, idx) in milestone.entries"
                :key="`${milestone.id}-${idx}`"
                class="entry-item"
              >
                <div class="entry-top">
                  <h3 class="entry-title">{{ entry.title }}</h3>
                  <div class="entry-tags">
                    <span class="kind-badge type-badge" :class="entry.kind">
                      <component :is="getKindIcon(entry.kind)" :size="13" />
                      <span>{{ KIND_META[entry.kind].label }}</span>
                    </span>
                    <span class="project-badge type-badge font-mono" :class="entry.project">
                      {{ PROJECT_META[entry.project].shortLabel }}
                    </span>
                  </div>
                </div>
                <p v-if="entry.detail" class="entry-detail">{{ entry.detail }}</p>
              </li>
            </ul>
          </section>
        </div>
      </article>
    </div>
  </div>
</template>

<style scoped>
.changelog-page {
  --md-type-title-lg-size: 28px;
  --md-type-title-lg-lh: 36px;
  --md-type-title-lg-weight: 600;
  --md-type-title-lg-tracking: -0.015em;
  --md-type-title-md-size: 20px;
  --md-type-title-md-lh: 28px;
  --md-type-title-md-weight: 600;
  --md-type-body-size: 15px;
  --md-type-body-lh: 24px;
  --md-type-meta-size: 13px;
  --md-type-meta-lh: 18px;

  display: flex;
  flex-direction: column;
  gap: 20px;
  width: 100%;
  height: auto;
}

/* 顶部标准门户页头 */
.page-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 24px;
  padding-bottom: 22px;
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
}

.header-main {
  flex: 1 1 520px;
  max-width: 780px;
}

.title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}

.page-title {
  color: var(--md-sys-color-on-surface);
  font-weight: 600;
}

.version-pill {
  padding: 4px 12px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-surface);
  font-weight: 600;
}

.page-desc {
  margin-top: 8px;
  color: var(--md-sys-color-on-surface-variant);
}

.origin-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(175px, 1fr));
  gap: 10px 18px;
  padding: 14px 18px;
  border-radius: 16px;
  background-color: var(--md-sys-color-surface-container-low);
  border: 1px solid var(--md-sys-color-outline-variant);
  flex-shrink: 0;
}

.origin-item {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.origin-label {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  color: var(--md-sys-color-outline);
}

.origin-value {
  font-size: 14px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

/* 轻量筛选工具栏 */
.toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 12px;
}

.toolbar-left {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
}

.segment-group {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
  padding: 4px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.seg-btn {
  height: 32px;
  padding: 0 14px;
  border-radius: var(--md-sys-shape-corner-full);
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
  transition: all 0.18s ease;
}

.seg-btn:hover {
  color: var(--md-sys-color-on-surface);
}

.seg-btn.active {
  background-color: #1F1F1F;
  color: #FFFFFF;
  font-weight: 600;
}

:root[data-theme="dark"] .seg-btn.active {
  background-color: #FFFFFF;
  color: #1F1F1F;
}

.kind-group {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.kind-pill {
  height: 34px;
  padding: 0 13px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
  transition: all 0.18s ease;
}

.kind-pill:hover {
  background-color: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface);
}

.kind-pill.active {
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-surface);
  font-weight: 600;
}

.toolbar-right {
  flex: 1 1 260px;
  max-width: 360px;
}

.search-box {
  position: relative;
  display: flex;
  align-items: center;
}

.search-icon {
  position: absolute;
  left: 14px;
  color: var(--md-sys-color-outline);
  pointer-events: none;
}

.search-input {
  width: 100%;
  height: var(--md-control-height-md);
  padding: 0 36px 0 38px;
  border-radius: var(--md-sys-shape-corner-full);
  border: 1px solid var(--md-sys-color-outline-variant);
  background-color: var(--md-sys-color-surface-container-lowest);
  color: var(--md-sys-color-on-surface);
  font-size: 14px;
  outline: none;
  transition: border-color 0.18s ease;
}

.search-input:focus {
  border-color: var(--md-sys-color-primary);
}

.clear-btn {
  position: absolute;
  right: 10px;
  width: 24px;
  height: 24px;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--md-sys-color-outline);
  cursor: pointer;
}

.clear-btn:hover {
  background-color: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface);
}

.result-bar {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--md-sys-color-outline);
}

.empty-state {
  padding: 56px 24px;
  text-align: center;
  color: var(--md-sys-color-on-surface-variant);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 14px;
}

.reset-btn {
  padding: 8px 18px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-surface);
  cursor: pointer;
}

/* 桌面端双栏时间线 */
.timeline-list {
  display: flex;
  flex-direction: column;
}

.timeline-row {
  display: grid;
  grid-template-columns: 200px 24px minmax(0, 1fr);
  column-gap: 16px;
  align-items: stretch;
}

.milestone-aside {
  padding-top: 6px;
  padding-bottom: 28px;
}

.aside-sticky {
  position: sticky;
  top: 88px;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  text-align: right;
  gap: 6px;
}

.aside-ver-row {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.aside-ver {
  padding: 3px 10px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface-variant);
  font-size: 12px;
  font-weight: 600;
}

.aside-ver.highlight {
  background-color: #1F1F1F;
  color: #FFFFFF;
}

:root[data-theme="dark"] .aside-ver.highlight {
  background-color: #FFFFFF;
  color: #1F1F1F;
}

.latest-tag {
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--sys-status-success-bg, #E6F4EA);
  color: var(--sys-status-success-text, #137333);
  font-size: 12px;
  font-weight: 600;
}

.aside-date {
  font-size: 15px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
  line-height: 22px;
}

.aside-counts {
  color: var(--md-sys-color-outline);
  font-size: 12px;
}

.timeline-axis {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding-top: 10px;
}

.axis-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background-color: var(--md-sys-color-outline);
  box-shadow: 0 0 0 4px var(--md-sys-color-surface), 0 0 0 5px var(--md-sys-color-outline-variant);
  flex-shrink: 0;
}

.axis-dot.highlight {
  width: 12px;
  height: 12px;
  background-color: var(--md-sys-color-primary);
  box-shadow: 0 0 0 4px var(--md-sys-color-surface), 0 0 0 6px var(--md-sys-color-primary-container);
}

.axis-line {
  width: 1.5px;
  flex: 1;
  margin-top: 8px;
  background-color: var(--md-sys-color-outline-variant);
}

.timeline-row:last-child .axis-line {
  background: linear-gradient(to bottom, var(--md-sys-color-outline-variant), transparent);
}

.milestone-card-wrap {
  padding-bottom: 28px;
  min-width: 0;
}

.milestone-card {
  padding: 24px 28px;
}

.milestone-card.is-latest {
  border-color: color-mix(in srgb, var(--md-sys-color-primary) 35%, var(--md-sys-color-outline-variant));
}

.card-header {
  padding-bottom: 16px;
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
}

.card-title {
  color: var(--md-sys-color-on-surface);
  font-weight: 600;
}

.card-summary {
  margin-top: 6px;
  color: var(--md-sys-color-on-surface-variant);
}

.entry-list {
  list-style: none;
  margin: 4px 0 0;
  padding: 0;
}

.entry-item {
  padding: 16px 0;
  border-bottom: 1px solid color-mix(in srgb, var(--md-sys-color-outline-variant) 55%, transparent);
}

.entry-item:last-child {
  padding-bottom: 2px;
  border-bottom: none;
}

.entry-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.entry-title {
  font-size: 15px;
  line-height: 22px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.entry-tags {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.kind-badge {
  padding: 2px 10px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 12px;
  line-height: 18px;
}

.kind-badge.feat {
  background-color: var(--sys-status-success-bg, #E6F4EA);
  color: var(--sys-status-success-text, #137333);
}

.kind-badge.improve {
  background-color: #E8F0FE;
  color: #1967D2;
}

.kind-badge.fix {
  background-color: var(--sys-status-warning-bg, #FEF3C7);
  color: var(--sys-status-warning-text, #B45309);
}

:root[data-theme="dark"] .kind-badge.feat {
  background-color: rgba(19, 115, 51, 0.25);
  color: #81C995;
}

:root[data-theme="dark"] .kind-badge.improve {
  background-color: rgba(25, 103, 210, 0.25);
  color: #8AB4F8;
}

:root[data-theme="dark"] .kind-badge.fix {
  background-color: rgba(180, 83, 9, 0.28);
  color: #FCD34D;
}

.project-badge {
  padding: 2px 10px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 12px;
  line-height: 18px;
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface-variant);
}

.project-badge.ach {
  background-color: rgba(99, 102, 241, 0.12);
  color: #4338CA;
}

.project-badge.plugins {
  background-color: rgba(14, 165, 233, 0.12);
  color: #0369A1;
}

:root[data-theme="dark"] .project-badge.ach {
  background-color: rgba(129, 140, 248, 0.22);
  color: #A5B4FC;
}

:root[data-theme="dark"] .project-badge.plugins {
  background-color: rgba(56, 189, 248, 0.22);
  color: #7DD3FC;
}

.entry-detail {
  margin-top: 6px;
  font-size: 14px;
  line-height: 22px;
  color: var(--md-sys-color-on-surface-variant);
}

@media (max-width: 960px) {
  .timeline-row {
    grid-template-columns: 16px minmax(0, 1fr);
    column-gap: 12px;
  }

  .milestone-aside {
    grid-column: 2;
    padding-top: 0;
    padding-bottom: 10px;
  }

  .aside-sticky {
    position: static;
    flex-direction: row;
    flex-wrap: wrap;
    align-items: center;
    text-align: left;
    gap: 10px;
  }

  .timeline-axis {
    grid-column: 1;
    grid-row: 1 / span 2;
    padding-top: 6px;
  }

  .milestone-card-wrap {
    grid-column: 2;
  }
}

@media (max-width: 720px) {
  .changelog-page {
    --md-type-title-lg-size: 24px;
    --md-type-title-lg-lh: 32px;
    --md-type-title-md-size: 18px;
    --md-type-title-md-lh: 26px;
    gap: 16px;
  }

  .page-header {
    gap: 16px;
    padding-bottom: 16px;
  }

  .header-main {
    flex: 1 1 100%;
  }

  .origin-grid {
    width: 100%;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 10px 12px;
    padding: 12px 14px;
  }

  .toolbar {
    flex-direction: column;
    align-items: stretch;
  }

  .toolbar-left {
    width: 100%;
    min-width: 0;
  }

  .segment-group {
    width: 100%;
    max-width: 100%;
    flex-wrap: nowrap;
    overflow-x: auto;
    -webkit-overflow-scrolling: touch;
    scrollbar-width: none;
  }

  .segment-group::-webkit-scrollbar {
    display: none;
  }

  .seg-btn {
    flex-shrink: 0;
    white-space: nowrap;
  }

  .toolbar-right {
    flex: 1 1 auto;
    max-width: none;
    width: 100%;
  }

  .milestone-card {
    padding: 16px 14px;
  }

  .entry-top {
    flex-direction: column;
    align-items: flex-start;
    gap: 8px;
  }
}

@media (max-width: 400px) {
  .origin-grid {
    grid-template-columns: 1fr;
  }
}
</style>
