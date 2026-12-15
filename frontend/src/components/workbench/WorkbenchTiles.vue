<script setup lang="ts">
import { computed, onScopeDispose, reactive, ref, watch } from 'vue'
import {
  ExternalLink,
  Globe,
  Lock,
  MousePointerClick,
  Pencil,
  Plus,
  Search,
  Star,
  Trash2,
  User,
  Zap,
} from 'lucide-vue-next'
import { useRouter } from 'vue-router'
import { AdaptiveModal, MdButton, MdInput, MdSwitch, useToast } from '@/components/m3'
import {
  safeTileLink,
  tileIcons,
  workbenchApi,
  type TileDraft,
  type TileList,
  type TileType,
  type WorkbenchTile,
} from '@/api/workbench'
import { useAuthStore } from '@/stores/auth'
import { copyToClipboard } from '@/utils/clipboard'
import TileEditor from './TileEditor.vue'

type ScopeFilter = 'all' | 'mine' | TileType
type SortMode = 'hot' | 'used' | 'latest'

const props = defineProps<{ admin?: boolean; embed?: boolean; tilesOnly?: boolean }>()
const router = useRouter()
const auth = useAuthStore()
const toast = useToast()

const data = ref<TileList>({ tiles: [] })
const scopeFilter = ref<ScopeFilter>('all')
const categoryFilter = ref('all')
const searchQuery = ref('')
const sortMode = ref<SortMode>('hot')

const myCount = computed(() => data.value.tiles.filter(tile => tile.is_mine).length)
const promptCount = computed(() => data.value.tiles.filter(tile => tile.tile_type === 'prompt').length)
const skillCount = computed(() => data.value.tiles.filter(tile => tile.tile_type === 'skill').length)
const linkCount = computed(() => data.value.tiles.filter(tile => tile.tile_type === 'link').length)

const availableCategories = computed(() => {
  const seen = new Set<string>()
  for (const tile of data.value.tiles) {
    const cat = tile.category?.trim()
    if (cat) seen.add(cat)
  }
  return Array.from(seen)
})

const filteredTiles = computed(() => {
  const kw = searchQuery.value.trim().toLowerCase()
  const matched = data.value.tiles.filter(tile => {
    if (scopeFilter.value === 'mine' && !tile.is_mine) return false
    if ((scopeFilter.value === 'prompt' || scopeFilter.value === 'skill' || scopeFilter.value === 'link') &&
      tile.tile_type !== scopeFilter.value) {
      return false
    }
    if (categoryFilter.value !== 'all' && (tile.category?.trim() || '') !== categoryFilter.value) return false
    if (!kw) return true
    return [tile.title, tile.subtitle, tile.category, tile.payload, tile.owner_name]
      .some(field => typeof field === 'string' && field.toLowerCase().includes(kw))
  })
  if (props.admin) return matched
  const sorted = [...matched]
  if (sortMode.value === 'used') {
    sorted.sort((a, b) => (
      (b.use_count - a.use_count) || (b.star_count - a.star_count) || (a.sort_order - b.sort_order) || (a.id - b.id)
    ))
  } else if (sortMode.value === 'latest') {
    sorted.sort((a, b) => {
      const diff = Date.parse(b.created_at) - Date.parse(a.created_at)
      return Number.isFinite(diff) && diff !== 0 ? diff : (b.id - a.id)
    })
  } else {
    sorted.sort((a, b) => (
      (b.star_count - a.star_count) || (b.use_count - a.use_count) || (a.sort_order - b.sort_order) || (a.id - b.id)
    ))
  }
  return sorted
})

const hasActiveFilter = computed(() => (
  scopeFilter.value !== 'all' || categoryFilter.value !== 'all' || searchQuery.value.trim() !== ''
))

function resetFilters() {
  scopeFilter.value = 'all'
  categoryFilter.value = 'all'
  searchQuery.value = ''
}

function tileTypeLabel(type: TileType): string {
  if (type === 'skill') return '技能'
  if (type === 'link') return '直达链接'
  return '提示词'
}

const loading = ref(false)
const busy = ref(false)
const loadError = ref('')
const actionError = ref('')
const editing = ref<{ tile?: WorkbenchTile }>()
const deleting = ref<WorkbenchTile>()
const starringIds = reactive(new Set<number>())
const togglingPublicIds = reactive(new Set<number>())
let session = new AbortController()

async function load(signal = session.signal) {
  loading.value = true
  loadError.value = ''
  try {
    const result = await workbenchApi.list(!!props.admin, signal)
    if (!signal.aborted) data.value = result
  } catch {
    if (!signal.aborted) loadError.value = '磁贴加载失败，请重试'
  } finally {
    if (!signal.aborted) loading.value = false
  }
}

watch(() => props.admin ? auth.adminToken : auth.empToken, token => {
  session.abort()
  session = new AbortController()
  data.value = { tiles: [] }
  editing.value = undefined
  deleting.value = undefined
  busy.value = false
  loading.value = false
  loadError.value = ''
  actionError.value = ''
  starringIds.clear()
  togglingPublicIds.clear()
  resetFilters()
  if (token) void load()
}, { immediate: true })

onScopeDispose(() => session.abort())

defineExpose({
  refresh: () => ((props.admin ? auth.adminToken : auth.empToken) ? load(session.signal) : Promise.resolve()),
})

async function change(
  send: (signal: AbortSignal) => Promise<unknown>, failure: string, success?: () => void,
) {
  if (busy.value || loading.value) return
  const { signal } = session
  busy.value = true
  actionError.value = ''
  try {
    await send(signal)
    if (signal.aborted) return
    success?.()
    await load(signal)
  } catch {
    if (!signal.aborted) actionError.value = failure
  } finally {
    if (!signal.aborted) busy.value = false
  }
}

function openEditor(tile?: WorkbenchTile) {
  actionError.value = ''
  editing.value = { tile }
}

function openDelete(tile: WorkbenchTile) {
  actionError.value = ''
  deleting.value = tile
}

function save(draft: TileDraft) {
  const id = editing.value?.tile?.id
  void change(signal => workbenchApi.save(!!props.admin, signal, draft, id), '保存失败，请检查磁贴内容后重试', () => {
    editing.value = undefined
    toast.success('磁贴已保存')
  })
}

function remove() {
  const tile = deleting.value
  if (!tile) return
  void change(signal => workbenchApi.remove(!!props.admin, tile.id, signal), '删除失败，请重试', () => {
    deleting.value = undefined
    toast.success('磁贴已删除')
  })
}

async function togglePublic(tile: WorkbenchTile) {
  if (props.admin || !tile.is_mine || togglingPublicIds.has(tile.id) || busy.value || loading.value) return
  const nextPublic = !tile.is_public
  const { signal } = session
  togglingPublicIds.add(tile.id)
  try {
    await workbenchApi.save(false, signal, { is_public: nextPublic }, tile.id)
    if (signal.aborted) return
    tile.is_public = nextPublic
    toast.success(nextPublic ? '已公开到全行工作台' : '已设为仅自己可见')
  } catch {
    if (!signal.aborted) toast.error('切换公开状态失败，请重试')
  } finally {
    togglingPublicIds.delete(tile.id)
  }
}

async function toggleStar(tile: WorkbenchTile) {
  if (props.admin || starringIds.has(tile.id)) return
  const { signal } = session
  starringIds.add(tile.id)
  try {
    const res = await workbenchApi.toggleStar(tile.id, signal)
    if (signal.aborted) return
    tile.starred = res.starred
    tile.star_count = res.star_count
  } catch {
    if (!signal.aborted) toast.error('点赞操作失败，请重试')
  } finally {
    starringIds.delete(tile.id)
  }
}

function recordUseSilently(tile: WorkbenchTile) {
  if (props.admin) return
  const { signal } = session
  workbenchApi.recordUse(tile.id, signal).then(res => {
    if (!signal.aborted && typeof res?.use_count === 'number') {
      tile.use_count = res.use_count
    }
  }).catch(() => {
    // 静默记录使用次数，不阻塞填入或打开动作
  })
}

async function activate(tile: WorkbenchTile) {
  if (!tile.is_enabled) return
  if (tile.tile_type === 'prompt' || tile.tile_type === 'skill') {
    if (props.embed) window.parent.postMessage({ type: 'RGONE_INSERT_PROMPT', title: tile.title, prompt: tile.payload }, '*')
    recordUseSilently(tile)
    if (await copyToClipboard(tile.payload)) toast.success('提示词已复制，可直接粘贴到 DSH 对话')
    return
  }
  const link = safeTileLink(tile.payload)
  if (!link) {
    toast.error('磁贴链接无效')
    return
  }
  try {
    recordUseSilently(tile)
    if (link.internal) {
      if (props.embed || props.tilesOnly) {
        const path = link.url.startsWith('/') ? link.url : `/${link.url}`
        window.open(`${window.location.origin}${path}`, '_blank', 'noopener,noreferrer')
      } else {
        await router.push(link.url)
      }
    } else {
      window.open(link.url, '_blank', 'noopener,noreferrer')
    }
  } catch {
    toast.error('无法打开磁贴链接')
  }
}
</script>

<template>
  <section
    :class="['tiles', { 'tiles--compact': embed, 'tiles--sidebar': tilesOnly }]"
    :aria-label="admin ? '全行推荐磁贴' : '业务磁贴'"
  >
    <header v-if="admin" class="tiles__header">
      <h2>全行推荐磁贴</h2>
      <MdButton class="tiles__add-btn" :disabled="loading || busy" @click="openEditor()">
        <template #icon><Plus :size="15" /></template>
        新增磁贴
      </MdButton>
    </header>

    <div v-if="data.tiles.length || !admin" class="tiles__filters-wrap">
      <div class="tiles__filters">
        <div v-if="data.tiles.length" class="tiles__filter-pills" role="group" aria-label="磁贴归属与类型筛选">
          <button
            type="button"
            class="tiles__filter-pill md-state-layer"
            :class="{ 'is-active': scopeFilter === 'all' }"
            @click="scopeFilter = 'all'"
          >
            全部 ({{ data.tiles.length }})
          </button>
          <button
            v-if="!admin"
            type="button"
            class="tiles__filter-pill md-state-layer"
            :class="{ 'is-active': scopeFilter === 'mine' }"
            @click="scopeFilter = 'mine'"
          >
            我的 ({{ myCount }})
          </button>
          <button
            type="button"
            class="tiles__filter-pill md-state-layer"
            :class="{ 'is-active': scopeFilter === 'prompt' }"
            @click="scopeFilter = 'prompt'"
          >
            提示词 ({{ promptCount }})
          </button>
          <button
            type="button"
            class="tiles__filter-pill md-state-layer"
            :class="{ 'is-active': scopeFilter === 'skill' }"
            @click="scopeFilter = 'skill'"
          >
            技能 ({{ skillCount }})
          </button>
          <button
            type="button"
            class="tiles__filter-pill md-state-layer"
            :class="{ 'is-active': scopeFilter === 'link' }"
            @click="scopeFilter = 'link'"
          >
            直达链接 ({{ linkCount }})
          </button>
        </div>

        <div class="tiles__tools">
          <div v-if="data.tiles.length" class="tiles__search">
            <MdInput
              v-model="searchQuery"
              size="sm"
              clearable
              placeholder="搜索名称、标签、作者…"
            >
              <template #prefix><Search :size="14" /></template>
            </MdInput>
          </div>
          <div v-if="data.tiles.length && !admin" class="tiles__sort-group" role="group" aria-label="磁贴排序">
            <button
              type="button"
              class="tiles__sort-btn md-state-layer"
              :class="{ 'is-active': sortMode === 'hot' }"
              @click="sortMode = 'hot'"
            >
              最热
            </button>
            <button
              type="button"
              class="tiles__sort-btn md-state-layer"
              :class="{ 'is-active': sortMode === 'used' }"
              @click="sortMode = 'used'"
            >
              常用
            </button>
            <button
              type="button"
              class="tiles__sort-btn md-state-layer"
              :class="{ 'is-active': sortMode === 'latest' }"
              @click="sortMode = 'latest'"
            >
              最新
            </button>
          </div>
          <MdButton v-if="!admin" class="tiles__add-btn" :disabled="loading || busy" @click="openEditor()">
            <template #icon><Plus :size="15" /></template>
            新增磁贴
          </MdButton>
        </div>
      </div>

      <div v-if="data.tiles.length && availableCategories.length" class="tiles__filter-pills" role="group" aria-label="业务标签筛选">
        <button
          type="button"
          class="tiles__filter-pill tiles__filter-pill--cat md-state-layer"
          :class="{ 'is-active': categoryFilter === 'all' }"
          @click="categoryFilter = 'all'"
        >
          全部标签
        </button>
        <button
          v-for="cat in availableCategories"
          :key="cat"
          type="button"
          class="tiles__filter-pill tiles__filter-pill--cat md-state-layer"
          :class="{ 'is-active': categoryFilter === cat }"
          @click="categoryFilter = cat"
        >
          {{ cat }}
        </button>
      </div>
    </div>

    <p v-if="loadError" class="tiles__hint" role="status">
      {{ loadError }} <MdButton variant="text" :disabled="loading || busy" @click="load()">重试</MdButton>
    </p>
    <p v-else-if="loading && !data.tiles.length" class="tiles__hint" role="status">正在加载磁贴…</p>
    <p v-else-if="!data.tiles.length" class="tiles__hint">{{ admin ? '暂无全行推荐磁贴' : '暂无业务磁贴，点击右上角新增' }}</p>
    <div v-else-if="!filteredTiles.length" class="tiles__empty-filter">
      <span>未找到匹配的业务磁贴</span>
      <MdButton v-if="hasActiveFilter" variant="outlined" @click="resetFilters">清空筛选</MdButton>
    </div>
    <p v-if="actionError && !editing && !deleting" class="tiles__error" role="alert">{{ actionError }}</p>

    <div v-if="filteredTiles.length" class="tiles__grid">
      <article
        v-for="tile in filteredTiles"
        :key="tile.id"
        :class="['tiles__card', `tiles__card--${tile.tile_type}`, { 'is-disabled': !tile.is_enabled }]"
      >
        <!-- 顶部行：左侧大类+业务标签，右侧公开/作者+外链标记 -->
        <div class="tiles__card-top">
          <div class="tiles__badges">
            <span :class="['tiles__type-pill', `tiles__type-pill--${tile.tile_type}`]">
              <Zap v-if="tile.tile_type === 'skill'" :size="10" aria-hidden="true" />
              <span>{{ tileTypeLabel(tile.tile_type) }}</span>
            </span>
            <span v-if="tile.category" class="tiles__cat-pill">{{ tile.category }}</span>
            <span v-if="!tile.is_enabled" class="tiles__muted-pill">已停用</span>
            <span v-if="admin" class="tiles__muted-pill tabular-nums">排序 {{ tile.sort_order }}</span>
          </div>

          <div class="tiles__visibility">
            <button
              v-if="!admin && tile.is_mine"
              type="button"
              class="tiles__vis-toggle md-state-layer"
              :class="{ 'is-public': tile.is_public }"
              :disabled="busy || loading || togglingPublicIds.has(tile.id)"
              :aria-label="tile.is_public ? `设为私密 ${tile.title}` : `公开 ${tile.title}`"
              @click="togglePublic(tile)"
            >
              <Globe v-if="tile.is_public" :size="11" aria-hidden="true" />
              <Lock v-else :size="11" aria-hidden="true" />
              <span>{{ tile.is_public ? '公开' : '私密' }}</span>
            </button>
            <span
              v-else-if="!admin && tile.owner_emp_no !== null && tile.owner_name"
              class="tiles__author"
            >
              <User :size="11" aria-hidden="true" />
              <span>{{ tile.owner_name }}</span>
            </span>
            <ExternalLink
              v-if="tile.tile_type === 'link'"
              :size="13"
              class="tiles__link-icon"
              aria-hidden="true"
            />
          </div>
        </div>

        <!-- 主体区：图标底框 + 标题 + 2行简介（点击即触发填入/打开并记录使用） -->
        <button
          v-if="!admin"
          type="button"
          class="tiles__launch md-state-layer"
          :disabled="!tile.is_enabled"
          @click="activate(tile)"
        >
          <span :class="['tiles__icon-box', `tiles__icon-box--${tile.tile_type}`]">
            <component :is="tileIcons[tile.icon]" :size="18" aria-hidden="true" />
          </span>
          <span class="tiles__launch-text">
            <strong class="tiles__title">{{ tile.title }}</strong>
            <small v-if="tile.subtitle" class="tiles__subtitle">{{ tile.subtitle }}</small>
          </span>
        </button>
        <div v-else class="tiles__launch tiles__launch--static">
          <span :class="['tiles__icon-box', `tiles__icon-box--${tile.tile_type}`]">
            <component :is="tileIcons[tile.icon]" :size="18" aria-hidden="true" />
          </span>
          <div class="tiles__launch-text">
            <strong class="tiles__title">{{ tile.title }}</strong>
            <small v-if="tile.subtitle" class="tiles__subtitle">{{ tile.subtitle }}</small>
          </div>
        </div>

        <!-- 底部元信息条：左侧点赞+使用次数，右侧仅本人/管理员操作 -->
        <div class="tiles__card-footer">
          <div class="tiles__stats">
            <button
              v-if="!admin"
              type="button"
              class="tiles__star-btn md-state-layer"
              :class="{ 'is-starred': tile.starred }"
              :disabled="starringIds.has(tile.id)"
              :aria-pressed="tile.starred"
              :aria-label="tile.starred ? `取消点赞 ${tile.title}` : `点赞 ${tile.title}`"
              @click="toggleStar(tile)"
            >
              <Star :size="12" :fill="tile.starred ? 'currentColor' : 'none'" aria-hidden="true" />
              <span class="tabular-nums">{{ tile.star_count }}</span>
            </button>
            <span v-else class="tiles__stat-readonly">
              <Star :size="12" aria-hidden="true" />
              <span class="tabular-nums">{{ tile.star_count }}</span>
            </span>
            <span class="tiles__stat-readonly" aria-label="使用次数">
              <MousePointerClick :size="12" aria-hidden="true" />
              <span class="tabular-nums">{{ tile.use_count }} 次</span>
            </span>
          </div>

          <div v-if="admin || tile.is_mine" class="tiles__card-ops">
            <MdSwitch
              v-if="admin"
              :model-value="tile.is_enabled"
              :disabled="busy || loading"
              :aria-label="`启用 ${tile.title}`"
              @update:model-value="enabled => change(signal => workbenchApi.save(true, signal, { is_enabled: enabled }, tile.id), '启停失败，请重试')"
            />
            <button
              type="button"
              class="tiles__op-btn md-state-layer"
              :disabled="busy || loading"
              :aria-label="`编辑 ${tile.title}`"
              @click="openEditor(tile)"
            >
              <Pencil :size="14" />
            </button>
            <button
              type="button"
              class="tiles__op-btn tiles__op-btn--danger md-state-layer"
              :disabled="busy || loading"
              :aria-label="`删除 ${tile.title}`"
              @click="openDelete(tile)"
            >
              <Trash2 :size="14" />
            </button>
          </div>
        </div>
      </article>
    </div>

    <TileEditor
      v-if="editing"
      :tile="editing.tile"
      :admin="admin"
      :busy="busy"
      :error="actionError"
      @close="editing = undefined; actionError = ''"
      @save="save"
    />

    <AdaptiveModal
      :model-value="!!deleting"
      title="删除磁贴"
      @update:model-value="!busy && (deleting = undefined, actionError = '')"
    >
      <p>确定删除「{{ deleting?.title }}」？删除后将同步清除点赞与使用记录。</p>
      <p v-if="actionError" class="tiles__error" role="alert">{{ actionError }}</p>
      <template #actions>
        <MdButton variant="text" :disabled="busy" @click="deleting = undefined; actionError = ''">取消</MdButton>
        <MdButton :disabled="busy" @click="remove">{{ busy ? '删除中…' : '删除' }}</MdButton>
      </template>
    </AdaptiveModal>
  </section>
</template>

<style scoped>
.tiles {
  display: grid;
  gap: 12px;
  min-width: 0;
}

.tiles__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px 12px;
}

.tiles h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.tiles__add-btn {
  height: 34px;
  padding: 0 12px;
  font-size: 12px;
  flex-shrink: 0;
}

.tiles__filters-wrap {
  display: grid;
  gap: 8px;
}

.tiles__filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 10px;
}

.tiles__filter-pills {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.tiles__filter-pill {
  appearance: none;
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: var(--md-sys-shape-corner-full);
  padding: 4px 10px;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.3;
  white-space: nowrap;
  background: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
  transition: background-color 0.16s, color 0.16s, border-color 0.16s;
}

.tiles__filter-pill--cat {
  font-size: 11px;
  padding: 3px 9px;
}

.tiles__filter-pill.is-active {
  background: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
  border-color: transparent;
  font-weight: 600;
}

.tiles__tools {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  flex: 1 1 280px;
  justify-content: flex-end;
}

.tiles__search {
  flex: 1 1 160px;
  max-width: 220px;
  min-width: 140px;
}

.tiles__sort-group {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  padding: 2px;
  border-radius: var(--md-sys-shape-corner-full);
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface-container-low);
}

.tiles__sort-btn {
  appearance: none;
  border: 0;
  border-radius: var(--md-sys-shape-corner-full);
  padding: 4px 10px;
  font-size: 11px;
  font-weight: 500;
  color: var(--md-sys-color-on-surface-variant);
  background: transparent;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 0.16s, color 0.16s;
}

.tiles__sort-btn.is-active {
  background: var(--md-sys-color-secondary-container);
  color: var(--md-sys-color-on-secondary-container);
  font-weight: 600;
}

.tiles__hint {
  margin: 0;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.tiles__empty-filter {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 12px 14px;
  border-radius: var(--md-sys-shape-corner-medium);
  background: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface-variant);
  font-size: 12px;
}

.tiles__grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(220px, 100%), 1fr));
  gap: 10px;
}

.tiles__card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 11px 13px;
  border-radius: 14px;
  background: var(--md-sys-color-surface-container-lowest);
  border: 1px solid var(--md-sys-color-outline-variant);
  color: var(--md-sys-color-on-surface);
  transition: transform 0.18s var(--md-easing-emphasized),
              border-color 0.18s var(--md-easing-emphasized),
              box-shadow 0.18s var(--md-easing-emphasized);
}

.tiles__card:hover {
  transform: translateY(-2px);
  border-color: color-mix(in srgb, var(--md-sys-color-primary) 48%, var(--md-sys-color-outline-variant));
  box-shadow: var(--md-sys-elevation-level1);
}

.tiles__card.is-disabled {
  opacity: 0.65;
}

.tiles__card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  min-width: 0;
}

.tiles__badges {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 5px;
  min-width: 0;
}

.tiles__type-pill,
.tiles__cat-pill,
.tiles__muted-pill {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  border-radius: var(--md-sys-shape-corner-full);
  padding: 2px 7px;
  font-size: 11px;
  line-height: 1.25;
  white-space: nowrap;
}

.tiles__type-pill {
  font-weight: 600;
}

.tiles__type-pill--prompt {
  background: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
}

.tiles__type-pill--skill {
  background: var(--md-sys-color-secondary-container);
  color: var(--md-sys-color-on-secondary-container);
}

.tiles__type-pill--link {
  background: var(--md-sys-color-tertiary-container);
  color: var(--md-sys-color-on-tertiary-container);
}

.tiles__cat-pill {
  background: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface-variant);
  font-weight: 500;
}

.tiles__muted-pill {
  background: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface-variant);
}

.tiles__visibility {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  flex-shrink: 0;
}

.tiles__vis-toggle {
  appearance: none;
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 2px 7px;
  border-radius: var(--md-sys-shape-corner-full);
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface-variant);
  font-size: 11px;
  font-weight: 500;
  line-height: 1.25;
  cursor: pointer;
  white-space: nowrap;
}

.tiles__vis-toggle.is-public {
  border-color: transparent;
  background: var(--md-sys-color-tertiary-container);
  color: var(--md-sys-color-on-tertiary-container);
}

.tiles__author {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 11px;
  color: var(--md-sys-color-on-surface-variant);
  white-space: nowrap;
}

.tiles__link-icon {
  color: var(--md-sys-color-tertiary);
  flex-shrink: 0;
}

.tiles__launch {
  appearance: none;
  border: 0;
  background: transparent;
  color: inherit;
  display: flex;
  align-items: flex-start;
  text-align: start;
  gap: 10px;
  width: 100%;
  padding: 4px;
  margin: -2px -4px;
  border-radius: 10px;
  cursor: pointer;
}

.tiles__launch--static {
  cursor: default;
}

button.tiles__launch:disabled {
  cursor: default;
  opacity: 0.65;
}

.tiles__icon-box {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  margin-top: 1px;
}

.tiles__icon-box--prompt {
  background: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
}

.tiles__icon-box--skill {
  background: var(--md-sys-color-secondary-container);
  color: var(--md-sys-color-on-secondary-container);
}

.tiles__icon-box--link {
  background: var(--md-sys-color-tertiary-container);
  color: var(--md-sys-color-on-tertiary-container);
}

.tiles__launch-text {
  flex: 1 1 0;
  min-width: 0;
  display: grid;
  gap: 3px;
}

.tiles__title {
  font-size: 13.5px;
  font-weight: 600;
  line-height: 1.35;
  color: var(--md-sys-color-on-surface);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.tiles__subtitle {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  font-size: 12px;
  line-height: 1.4;
  color: var(--md-sys-color-on-surface-variant);
}

.tiles__card-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 6px;
  border-top: 1px solid color-mix(in srgb, var(--md-sys-color-outline-variant) 55%, transparent);
}

.tiles__stats {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.tiles__star-btn {
  appearance: none;
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface-variant);
  font-size: 11px;
  font-weight: 500;
  line-height: 1.3;
  cursor: pointer;
  transition: background-color 0.16s, color 0.16s, border-color 0.16s;
}

.tiles__star-btn.is-starred {
  border-color: transparent;
  background: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-primary);
  font-weight: 600;
}

.tiles__stat-readonly {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 11px;
  color: var(--md-sys-color-on-surface-variant);
  white-space: nowrap;
}

.tiles__card-ops {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  flex-shrink: 0;
}

.tiles__op-btn {
  appearance: none;
  border: 0;
  background: transparent;
  color: var(--md-sys-color-on-surface-variant);
  width: 28px;
  height: 28px;
  border-radius: var(--md-sys-shape-corner-full);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}

.tiles__op-btn:hover {
  color: var(--md-sys-color-on-surface);
  background: var(--md-sys-color-surface-container-high);
}

.tiles__op-btn--danger:hover {
  color: var(--md-sys-color-error);
  background: var(--md-sys-color-error-container);
}

.tiles__error {
  margin: 0;
  font-size: 12px;
  color: var(--md-sys-color-error);
}

@media (max-width: 720px) {
  .tiles {
    overflow-x: hidden;
    min-width: 0;
    max-width: 100%;
  }

  .tiles__grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .tiles__card {
    min-width: 0;
    max-width: 100%;
  }

  .tiles__tools {
    flex: 1 1 100%;
    justify-content: flex-start;
  }

  .tiles__search {
    max-width: 100%;
    min-width: 0;
  }

  .tiles__card-footer,
  .tiles__card-ops {
    flex-wrap: wrap;
  }
}
</style>
