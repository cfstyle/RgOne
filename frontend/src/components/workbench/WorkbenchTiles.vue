<script setup lang="ts">
import { computed, onScopeDispose, ref, watch } from 'vue'
import { ArrowDown, ArrowUp, ExternalLink, EyeOff, Pencil, Plus, RotateCcw, Search, Trash2, Zap } from 'lucide-vue-next'
import { useRouter } from 'vue-router'
import { AdaptiveModal, MdButton, MdCard, MdInput, MdSwitch, useToast } from '@/components/m3'
import { safeTileLink, tileIcons, workbenchApi, type TileDraft, type TileList, type TileType, type WorkbenchTile } from '@/api/workbench'
import { useAuthStore } from '@/stores/auth'
import { copyToClipboard } from '@/utils/clipboard'
import TileEditor from './TileEditor.vue'

const props = defineProps<{ admin?: boolean; embed?: boolean; tilesOnly?: boolean }>()
const router = useRouter()
const auth = useAuthStore()
const toast = useToast()
const data = ref<TileList>({ tiles: [], hidden_presets: [] })
const personal = computed(() => data.value.tiles.filter(tile => tile.owner_emp_no !== null))
const typeFilter = ref<'all' | TileType>('all')
const categoryFilter = ref('all')
const searchQuery = ref('')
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
  return data.value.tiles.filter(tile => {
    if (typeFilter.value !== 'all' && tile.tile_type !== typeFilter.value) return false
    if (categoryFilter.value !== 'all' && (tile.category?.trim() || '') !== categoryFilter.value) return false
    if (!kw) return true
    return [tile.title, tile.subtitle, tile.category, tile.payload]
      .some(field => typeof field === 'string' && field.toLowerCase().includes(kw))
  })
})
const hasActiveFilter = computed(() => (
  typeFilter.value !== 'all' || categoryFilter.value !== 'all' || searchQuery.value.trim() !== ''
))
function resetFilters() {
  typeFilter.value = 'all'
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
const showingHidden = ref(false)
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
  data.value = { tiles: [], hidden_presets: [] }
  editing.value = undefined
  deleting.value = undefined
  showingHidden.value = false
  busy.value = false
  loading.value = false
  loadError.value = ''
  actionError.value = ''
  resetFilters()
  if (token) void load()
}, { immediate: true })

onScopeDispose(() => session.abort())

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
  })
}

function move(tile: WorkbenchTile, step: -1 | 1) {
  const nextOrder = [...personal.value]
  const index = nextOrder.findIndex(item => item.id === tile.id)
  const neighbor = nextOrder[index + step]
  if (index < 0 || !neighbor) return
  nextOrder[index] = neighbor
  nextOrder[index + step] = tile
  const items = nextOrder.flatMap((item, sort_order) => item.sort_order === sort_order ? [] : [{ id: item.id, sort_order }])
  void change(signal => workbenchApi.reorder(items, signal), '排序失败，请重试')
}

async function activate(tile: WorkbenchTile) {
  if (tile.tile_type === 'prompt' || tile.tile_type === 'skill') {
    if (props.embed) window.parent.postMessage({ type: 'RGONE_INSERT_PROMPT', title: tile.title, prompt: tile.payload }, '*')
    if (await copyToClipboard(tile.payload)) toast.success('提示词已复制，可直接粘贴到 DSH 对话')
    return
  }
  const link = safeTileLink(tile.payload)
  if (!link) {
    toast.error('磁贴链接无效')
    return
  }
  try {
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
    <header class="tiles__header">
      <h2>{{ admin ? '全行推荐磁贴' : '业务磁贴' }}</h2>
      <div class="tiles__actions">
        <MdButton v-if="!admin" variant="outlined" :disabled="loading || busy" @click="actionError = ''; showingHidden = true">
          <template #icon><RotateCcw :size="15" /></template>
          恢复隐藏预置<span v-if="data.hidden_presets.length">（{{ data.hidden_presets.length }}）</span>
        </MdButton>
        <MdButton :disabled="loading || busy" @click="openEditor()">
          <template #icon><Plus :size="18" /></template>
          新增磁贴
        </MdButton>
      </div>
    </header>

    <div v-if="data.tiles.length" class="tiles__filters-wrap">
      <div class="tiles__filters">
        <div class="tiles__filter-pills" role="group" aria-label="磁贴类型筛选">
          <button
            type="button"
            class="tiles__filter-pill md-state-layer"
            :class="{ 'is-active': typeFilter === 'all' }"
            @click="typeFilter = 'all'"
          >
            全部 ({{ data.tiles.length }})
          </button>
          <button
            type="button"
            class="tiles__filter-pill md-state-layer"
            :class="{ 'is-active': typeFilter === 'prompt' }"
            @click="typeFilter = 'prompt'"
          >
            提示词 ({{ promptCount }})
          </button>
          <button
            type="button"
            class="tiles__filter-pill md-state-layer"
            :class="{ 'is-active': typeFilter === 'skill' }"
            @click="typeFilter = 'skill'"
          >
            技能 ({{ skillCount }})
          </button>
          <button
            type="button"
            class="tiles__filter-pill md-state-layer"
            :class="{ 'is-active': typeFilter === 'link' }"
            @click="typeFilter = 'link'"
          >
            直达链接 ({{ linkCount }})
          </button>
        </div>
        <div class="tiles__search">
          <MdInput
            v-model="searchQuery"
            size="sm"
            clearable
            placeholder="搜索名称、标签或内容…"
          >
            <template #prefix><Search :size="14" /></template>
          </MdInput>
        </div>
      </div>

      <div v-if="availableCategories.length" class="tiles__filter-pills" role="group" aria-label="业务标签筛选">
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

    <p v-if="loadError" role="status">
      {{ loadError }} <MdButton variant="text" :disabled="loading || busy" @click="load()">重试</MdButton>
    </p>
    <p v-else-if="loading && !data.tiles.length" role="status">正在加载磁贴…</p>
    <p v-else-if="!data.tiles.length">{{ admin ? '暂无全行推荐磁贴' : '暂无业务磁贴' }}</p>
    <div v-else-if="!filteredTiles.length" class="tiles__empty-filter">
      <span>未找到匹配的业务磁贴</span>
      <MdButton v-if="hasActiveFilter" variant="outlined" @click="resetFilters">清空筛选</MdButton>
    </div>
    <p v-if="actionError && !editing && !deleting && !showingHidden" class="tiles__error" role="alert">{{ actionError }}</p>

    <div v-if="filteredTiles.length" class="tiles__grid">
      <MdCard
        v-for="tile in filteredTiles"
        :key="tile.id"
        :variant="tile.owner_emp_no === null ? 'tonal' : 'elevated'"
        :class="['tiles__card', `tiles__card--${tile.tile_type}`]"
      >
        <div class="tiles__metadata">
          <span v-if="!admin && tile.owner_emp_no === null" class="tiles__badge">推荐</span>
          <span v-if="tile.category">{{ tile.category }}</span>
          <span :class="['tiles__type-pill', `tiles__type-pill--${tile.tile_type}`]">
            <Zap v-if="tile.tile_type === 'skill'" :size="11" aria-hidden="true" />
            <span>{{ tileTypeLabel(tile.tile_type) }}</span>
          </span>
          <span v-if="!tile.is_enabled">已停用</span>
          <span v-if="admin">排序 {{ tile.sort_order }}</span>
        </div>
        <button v-if="!admin" type="button" class="tiles__launch md-state-layer"
          :disabled="!tile.is_enabled" @click="activate(tile)">
          <component :is="tileIcons[tile.icon]" :size="22" aria-hidden="true" />
          <span class="tiles__launch-text"><strong>{{ tile.title }}</strong><small v-if="tile.subtitle">{{ tile.subtitle }}</small></span>
          <span
            v-if="tile.tile_type === 'prompt' || tile.tile_type === 'skill'"
            :class="['tiles__action-hint', `tiles__action-hint--${tile.tile_type}`]"
          >
            填入
          </span>
          <ExternalLink v-else :size="16" class="tiles__link-icon" aria-hidden="true" />
        </button>
        <div v-else class="tiles__launch">
          <component :is="tileIcons[tile.icon]" :size="22" aria-hidden="true" />
          <div><h3>{{ tile.title }}</h3><small v-if="tile.subtitle">{{ tile.subtitle }}</small></div>
        </div>
        <div class="tiles__actions">
          <template v-if="!admin && tile.owner_emp_no === null">
            <MdButton variant="text" :disabled="busy || loading" :aria-label="`隐藏 ${tile.title}`"
              @click="change(signal => workbenchApi.setHidden(tile.id, true, signal), '隐藏失败，请重试')">
              <template #icon><EyeOff :size="16" /></template>隐藏
            </MdButton>
          </template>
          <template v-else>
            <MdSwitch v-if="admin" :model-value="tile.is_enabled" :disabled="busy || loading"
              :aria-label="`启用 ${tile.title}`"
              @update:model-value="enabled => change(signal => workbenchApi.save(true, signal, { is_enabled: enabled }, tile.id), '启停失败，请重试')"
            />
            <MdButton variant="text" :disabled="busy || loading" :aria-label="`编辑 ${tile.title}`" @click="openEditor(tile)">
              <Pencil :size="17" />
            </MdButton>
            <template v-if="!admin">
              <MdButton variant="text" :disabled="busy || loading || personal[0]?.id === tile.id"
                :aria-label="`上移 ${tile.title}`" @click="move(tile, -1)"><ArrowUp :size="17" /></MdButton>
              <MdButton variant="text" :disabled="busy || loading || personal.at(-1)?.id === tile.id"
                :aria-label="`下移 ${tile.title}`" @click="move(tile, 1)"><ArrowDown :size="17" /></MdButton>
            </template>
            <MdButton variant="text" :disabled="busy || loading" :aria-label="`删除 ${tile.title}`" @click="openDelete(tile)">
              <Trash2 :size="17" />
            </MdButton>
          </template>
        </div>
      </MdCard>
    </div>

    <TileEditor v-if="editing" :tile="editing.tile" :admin="admin" :busy="busy" :error="actionError"
      @close="editing = undefined; actionError = ''" @save="save" />

    <AdaptiveModal :model-value="!!deleting" title="删除磁贴"
      @update:model-value="!busy && (deleting = undefined, actionError = '')">
      <p>确定删除「{{ deleting?.title }}」？</p>
      <p v-if="actionError" class="tiles__error" role="alert">{{ actionError }}</p>
      <template #actions>
        <MdButton variant="text" :disabled="busy" @click="deleting = undefined; actionError = ''">取消</MdButton>
        <MdButton :disabled="busy" @click="remove">{{ busy ? '删除中…' : '删除' }}</MdButton>
      </template>
    </AdaptiveModal>

    <AdaptiveModal v-model="showingHidden" title="已隐藏的预置磁贴">
      <p v-if="!data.hidden_presets.length">暂无已隐藏的预置磁贴。</p>
      <p v-if="actionError" class="tiles__error" role="alert">{{ actionError }}</p>
      <div v-for="tile in data.hidden_presets" :key="tile.id" class="tiles__hidden">
        <span>{{ tile.title }}<small v-if="!tile.is_enabled">（全行已停用）</small></span>
        <MdButton variant="tonal" :disabled="busy || loading" :aria-label="`恢复 ${tile.title}`"
          @click="change(signal => workbenchApi.setHidden(tile.id, false, signal), '恢复失败，请重试')">恢复</MdButton>
      </div>
      <template #actions>
        <MdButton variant="text" @click="showingHidden = false; actionError = ''">关闭</MdButton>
      </template>
    </AdaptiveModal>
  </section>
</template>

<style scoped>
.tiles { display: grid; gap: 14px; min-width: 0; }
.tiles--compact { --md-card-padding: 12px; }
.tiles h2 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}
.tiles h3 { font-size: 1rem; }
.tiles__header, .tiles__metadata, .tiles__actions, .tiles__hidden {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.tiles__header, .tiles__hidden { justify-content: space-between; }
.tiles__filters-wrap {
  display: grid;
  gap: 8px;
}
.tiles__filters {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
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
  padding: 5px 12px;
  font-size: 12px;
  font-weight: 500;
  background: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
  transition: background-color 0.18s, color 0.18s, border-color 0.18s;
}
.tiles__filter-pill.is-active {
  background: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
  border-color: transparent;
  font-weight: 600;
}
.tiles__search {
  flex: 1 1 200px;
  max-width: 280px;
  min-width: 160px;
}
.tiles--sidebar .tiles__search {
  max-width: none;
  flex-basis: 100%;
}
.tiles__empty-filter {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  padding: 14px 16px;
  border-radius: var(--md-sys-shape-corner-medium);
  background: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface-variant);
  font-size: 13px;
}
.tiles__grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(250px, 100%), 1fr)); gap: 12px; }
.tiles--compact .tiles__grid { grid-template-columns: repeat(auto-fit, minmax(min(195px, 100%), 1fr)); }
.tiles--sidebar .tiles__grid { grid-template-columns: repeat(auto-fit, minmax(min(175px, 100%), 1fr)); gap: 10px; }
.tiles__card--link {
  border-inline-start: 3px solid var(--md-sys-color-tertiary);
}
.tiles__metadata { color: var(--md-sys-color-on-surface-variant); font-size: .8rem; overflow-wrap: anywhere; }
.tiles__badge {
  background: var(--md-sys-color-secondary-container);
  color: var(--md-sys-color-on-secondary-container);
  border-radius: var(--md-sys-shape-corner-full);
  padding: 2px 8px;
}
.tiles__type-pill {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  border-radius: var(--md-sys-shape-corner-full);
  padding: 2px 8px;
  font-size: 11px;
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
.tiles__launch {
  display: flex;
  align-items: center;
  text-align: start;
  gap: 10px;
  width: 100%;
  min-height: 44px;
  padding: 8px 0;
  margin: 4px 0;
  overflow-wrap: anywhere;
  border-radius: var(--md-sys-shape-corner-small);
}
.tiles__launch-text { flex: 1 1 0; min-width: 0; }
.tiles__action-hint {
  flex: none;
  font-size: 11px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  background: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
}
.tiles__action-hint--skill {
  background: var(--md-sys-color-secondary-container);
  color: var(--md-sys-color-on-secondary-container);
}
.tiles__link-icon {
  flex: none;
  color: var(--md-sys-color-tertiary);
}
.tiles__launch svg { flex: none; }
.tiles__launch small { display: block; color: var(--md-sys-color-on-surface-variant); }
button.tiles__launch:disabled { cursor: default; opacity: .65; }
.tiles__actions :deep(.m3-button) { min-height: 44px; }
.tiles__actions :deep(.m3-button[aria-label]) { min-width: 44px; padding-inline: 10px; }
.tiles__hidden { padding-block: 6px; }
.tiles__error { color: var(--md-sys-color-error); }
</style>
