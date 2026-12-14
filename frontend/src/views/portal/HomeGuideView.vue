<script setup lang="ts">
import { computed, ref, onMounted, onBeforeUnmount, watch } from 'vue'
import { useRoute } from 'vue-router'
import {
  Download,
  KeyRound,
  Sliders,
  Check,
  Copy,
  FileCode,
  Layers,
  Image as ImageIcon,
  MessageSquare,
  Info,
  Eye,
  EyeOff,
  RotateCcw,
  AlertTriangle,
  BookOpen,
  UserCheck,
  ChevronDown,
  ChevronUp,
} from 'lucide-vue-next'
import { api } from '@/api'
import { useAuthStore } from '@/stores/auth'
import LoginModal from '@/components/LoginModal.vue'
import { copyToClipboard } from '@/utils/clipboard'
import { extractPatchSection } from '@/utils/cordisPatch'
import { useEmployeeToken } from '@/composables/useEmployeeToken'
import { useToast } from '@/composables/useToast'

export interface ModelItem {
  id: string
  display_name: string
  input: string[]
  context_length?: number | null
  is_recommended: boolean
  description: string
  group?: string
  endpoint_type?: string
  availability_pct?: number | null
  health_slots?: number[]
  avg_latency_sec?: number | null
  throughput_tps?: number | null
}

export interface InstallerData {
  id: number
  title: string
  version: string
  description: string
  file_size: number
  sha256: string
  download_url: string
}

const authStore = useAuthStore()
const route = useRoute()
const toast = useToast()

const showLoginModal = ref(false)
const activeConfigTab = ref<'patch' | 'gui'>('patch')
watch(() => route.query.setup, setup => {
  if (setup === 'gui') {
    activeConfigTab.value = 'gui'
  } else if (setup === 'patch') {
    activeConfigTab.value = 'patch'
  }
}, { immediate: true })
const showPlainKey = ref(false)
const {
  detail: myTokenDetail,
  loading: loadingKey,
  failure: keyFailure,
  claiming: isClaiming,
  reload: reloadKey,
  claim: claimKey,
} = useEmployeeToken()

// 模型清单与主推安装包
const models = ref<ModelItem[]>([])
const installer = ref<InstallerData | null>(null)

// 补丁预览与分块提取
const patchText = ref('')
const patchHasMcp = ref(false)
const loadingPatch = ref(false)
const patchError = ref('')
const patchExpanded = ref(true)
let patchAbortController: AbortController | null = null

const modelPatchSection = computed(() => extractPatchSection(patchText.value, 2))
const hasModelSection = computed(() => modelPatchSection.value.includes('- id: llm-pi-ai'))
const marketPatchSection = computed(() => extractPatchSection(patchText.value, 3))
const mcpPatchSection = computed(() => extractPatchSection(patchText.value, 4))

// 复制状态记录
const copiedField = ref<string>('')
const downloadingPatch = ref(false)
let copyFeedback: ReturnType<typeof setTimeout> | undefined

async function loadCordisPatchPreview() {
  if (!authStore.isEmployeeLoggedIn) {
    patchText.value = ''
    patchHasMcp.value = false
    patchError.value = ''
    return
  }
  if (patchAbortController) {
    patchAbortController.abort()
  }
  const controller = new AbortController()
  patchAbortController = controller
  loadingPatch.value = true
  patchError.value = ''
  try {
    const res = await api.getCordisPatchText(controller.signal)
    if (controller.signal.aborted) return
    patchText.value = res.text
    patchHasMcp.value = res.hasMcp
  } catch (err: unknown) {
    if (controller.signal.aborted || (err instanceof Error && err.name === 'AbortError')) {
      return
    }
    patchError.value = err instanceof Error ? err.message : '加载配置文件失败，请重试'
  } finally {
    if (patchAbortController === controller) {
      loadingPatch.value = false
      patchAbortController = null
    }
  }
}

async function handleDownloadPatch() {
  if (downloadingPatch.value) return
  downloadingPatch.value = true
  try {
    const { blob, hasMcp } = await api.downloadCordisPatch()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = 'cordis.patch.yml'
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
    if (authStore.isEmployeeLoggedIn && !hasMcp) {
      toast.warning('已下载基础补丁。本次未取得 MCP Token，请稍后重试，保留现有 MCP 配置。')
    }
  } catch (err: unknown) {
    toast.error(err instanceof Error ? err.message : '下载补丁失败，请重试')
  } finally {
    downloadingPatch.value = false
  }
}

async function copyText(text: string, fieldKey: string) {
  if (!text) return
  const employeeSession = authStore.empToken
  const ok = await copyToClipboard(text)
  if (ok && authStore.empToken === employeeSession) {
    clearTimeout(copyFeedback)
    copiedField.value = fieldKey
    copyFeedback = setTimeout(() => {
      copiedField.value = ''
    }, 2000)
  }
}

async function loadPortalData() {
  const [catalog, recommended] = await Promise.allSettled([
    api.getModels() as Promise<{ data?: ModelItem[] }>,
    api.getRecommendedInstaller() as Promise<{ has_installer?: boolean; data?: InstallerData }>,
  ])
  if (catalog.status === 'fulfilled' && Array.isArray(catalog.value.data)) {
    models.value = catalog.value.data
  }
  if (recommended.status === 'fulfilled' && recommended.value.has_installer && recommended.value.data) {
    installer.value = recommended.value.data
  }
}

watch(() => authStore.empToken, () => {
  showPlainKey.value = false
  copiedField.value = ''
  clearTimeout(copyFeedback)
  loadCordisPatchPreview()
})

onBeforeUnmount(() => {
  clearTimeout(copyFeedback)
  patchAbortController?.abort()
})

onMounted(() => {
  loadPortalData()
  if (authStore.isEmployeeLoggedIn) {
    loadCordisPatchPreview()
  }
})
</script>

<template>
  <div class="home-guide-view">
    <section v-if="models.length" aria-label="网关可用模型">
      <!-- 模型纯白浮雕卡片平铺 -->
      <div class="models-grid">
        <div
          v-for="m in models"
          :key="m.id"
          class="model-elevated-card studio-elevated-card"
        >
          <div class="model-card-header">
            <button
              type="button"
              class="model-name-btn"
              :title="`点击复制模型 ID: ${m.id}`"
              @click="copyText(m.id, `model:${m.id}`)"
            >
              <span class="model-name-text">{{ m.id }}</span>
              <Check v-if="copiedField === `model:${m.id}`" :size="13" class="model-copy-icon is-copied" />
              <Copy v-else :size="13" class="model-copy-icon" />
            </button>
            <span v-if="m.is_recommended" class="main-rec-badge">主力推荐</span>
          </div>
          <p class="model-desc-text">{{ m.description }}</p>
          <div class="model-tags-row">
            <span v-for="inp in m.input" :key="inp" class="m-tag-pill">
              <component :is="inp === 'image' ? ImageIcon : MessageSquare" :size="12" />
              <span>{{ inp === 'image' ? '多模态 (图文)' : '纯文本' }}</span>
            </span>
            <span v-if="m.context_length" class="m-tag-pill">{{ Math.round(m.context_length / 1024) }}k 上下文</span>
          </div>
          <div class="model-metrics-bar">
            <div class="metric-status-row">
              <span class="metric-label">状态</span>
              <span class="metric-val tabular-nums">
                {{ m.availability_pct !== null && m.availability_pct !== undefined ? `${m.availability_pct}%` : '—' }}
              </span>
              <div class="health-slots" :aria-label="`模型 ${m.id} 健康槽位`">
                <span
                  v-for="(slot, idx) in (m.health_slots && m.health_slots.length ? m.health_slots : Array(20).fill(-1))"
                  :key="idx"
                  :class="['health-slot', slot === 1 ? 'is-ok' : slot === 0 ? 'is-err' : 'is-idle']"
                />
              </div>
            </div>
            <div class="metric-kv-row tabular-nums">
              <span class="metric-kv">
                <span class="metric-label">延迟</span>
                <span class="metric-val">{{ m.avg_latency_sec !== null && m.avg_latency_sec !== undefined ? `${m.avg_latency_sec}s` : '—' }}</span>
              </span>
              <span class="metric-kv">
                <span class="metric-label">吞吐</span>
                <span class="metric-val">{{ m.throughput_tps !== null && m.throughput_tps !== undefined ? `${m.throughput_tps}t/s` : '—' }}</span>
              </span>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- 两步式新手接入引导向导 -->
    <section class="stepper-section">
      <div class="section-title-box">
        <h2 class="section-title">两步接入 DeepSeek Harness</h2>
        <p class="section-desc">
          安装客户端后，登录工号即可一键获取专属 API Key 与完整配置文件
        </p>
      </div>

      <div class="stepper-timeline">
        <!-- Step 1: 下载安装包 -->
        <div class="step-card studio-elevated-card">
          <div class="step-badge-col">
            <div class="step-num-badge">1</div>
            <div class="step-connector-line" />
          </div>
          <div class="step-card-content">
            <div class="step-card-header">
              <h3 class="step-heading">下载并安装客户端</h3>
              <span class="step-sub">DeepSeek Harness 客户端</span>
            </div>
            <p class="step-text">
              安装前请核对下方版本和安装包适用的系统。
            </p>

            <div v-if="installer" class="installer-strip">
              <div class="inst-icon-base">
                <Layers :size="20" />
              </div>
              <div class="inst-meta">
                <div class="inst-title">{{ installer.title }}</div>
                <div class="inst-details">
                  版本: {{ installer.version }} · 大小:
                  {{ (installer.file_size / (1024 * 1024)).toFixed(1) }} MB
                </div>
              </div>
              <a :href="installer.download_url" class="inst-dl-btn md-state-layer">
                <Download :size="15" />
                <span>一键下载安装包</span>
              </a>
            </div>
            <div v-else class="installer-strip fallback">
              <span>暂无可下载安装包，请联系管理员上传</span>
            </div>
          </div>
        </div>

        <!-- Step 2: 配置客户端（默认配置文件补丁，保留界面粘贴作为可选） -->
        <div id="harness-config" class="step-card studio-elevated-card">
          <div class="step-badge-col">
            <div class="step-num-badge">2</div>
          </div>
          <div class="step-card-content">
            <div class="step-card-header step2-header-row">
              <div>
                <h3 class="step-heading">配置客户端</h3>
                <span class="step-sub">默认配置文件补丁 · 保留界面粘贴作为可选</span>
              </div>
              <RouterLink :to="{ name: 'harness-guide', hash: '#step-1' }" class="guide-link md-state-layer">
                <BookOpen :size="16" />
                <span>查看 12 步图文操作手册</span>
              </RouterLink>
            </div>

            <!-- 未登录状态：直接显示前置引导与工号登录按钮 -->
            <div v-if="!authStore.isEmployeeLoggedIn" class="verify-trigger-strip step2-login-gate">
              <div class="login-gate-info">
                <div class="login-gate-title">
                  <KeyRound :size="16" />
                  <span>先登录工号，自动生成个人专属配置</span>
                </div>
                <p class="trigger-intro">
                  通过小秘书动态验证码登录后，即可自动签发长期有效的专属 API Key，并生成含个人 MCP 凭证的完整 <code>cordis.patch.yml</code> 配置文件。
                </p>
              </div>
              <button
                type="button"
                class="trigger-action-btn md-state-layer"
                @click="showLoginModal = true"
              >
                <KeyRound :size="15" />
                <span>工号登录（小秘书验证）</span>
              </button>
            </div>

            <!-- 已登录状态 -->
            <template v-else>
              <!-- 顶部紧凑一行展示员工专属 API Key -->
              <div v-if="myTokenDetail" class="compact-key-bar">
                <div class="compact-key-left">
                  <span class="compact-user-badge">
                    <UserCheck :size="14" />
                    <span>{{ myTokenDetail.name }} · {{ myTokenDetail.emp_no }}</span>
                  </span>
                  <span class="compact-key-label">专属 API Key：</span>
                  <template v-if="myTokenDetail.status === 'pending_claim' || !myTokenDetail.api_key">
                    <span class="pending-tip-text">
                      <AlertTriangle :size="14" />
                      暂未申领成功
                    </span>
                  </template>
                  <template v-else>
                    <code class="key-code-block compact-key-code">
                      {{ showPlainKey ? myTokenDetail.api_key : (myTokenDetail.masked_key || 'sk-••••••••') }}
                    </code>
                    <span class="compact-key-hint">重启客户端后在「设置 → 模型」填入</span>
                  </template>
                </div>
                <div class="compact-key-actions">
                  <button
                    v-if="myTokenDetail.status === 'pending_claim' || !myTokenDetail.api_key"
                    type="button"
                    class="copy-pill-btn primary md-state-layer"
                    :disabled="isClaiming"
                    @click="claimKey"
                  >
                    <RotateCcw :size="13" :class="{ 'spin-icon': isClaiming }" />
                    <span>{{ isClaiming ? '正在申领...' : '重新申领' }}</span>
                  </button>
                  <template v-else>
                    <button
                      type="button"
                      class="toggle-eye-btn"
                      title="显示/隐藏明文"
                      @click="showPlainKey = !showPlainKey"
                    >
                      <EyeOff v-if="showPlainKey" :size="14" />
                      <Eye v-else :size="14" />
                    </button>
                    <button
                      type="button"
                      class="copy-pill-btn md-state-layer"
                      :class="{ copied: copiedField === 'step2_key' }"
                      @click="copyText(myTokenDetail.api_key, 'step2_key')"
                    >
                      <Check v-if="copiedField === 'step2_key'" :size="14" />
                      <Copy v-else :size="14" />
                      <span>{{ copiedField === 'step2_key' ? '已复制' : '复制 Key' }}</span>
                    </button>
                  </template>
                </div>
              </div>
              <div v-else class="verify-trigger-strip compact-key-fallback">
                <span class="trigger-intro" role="status">
                  {{ loadingKey ? '正在读取专属 Key…' : keyFailure || '专属 Key 尚未读取' }}
                </span>
                <button
                  v-if="!loadingKey"
                  type="button"
                  class="trigger-action-btn md-state-layer"
                  @click="reloadKey"
                >
                  <RotateCcw :size="15" />
                  <span>重试读取</span>
                </button>
              </div>

              <!-- 模式切换：默认配置文件补丁（推荐），保留界面粘贴配置（可选） -->
              <div class="config-tabs-nav">
                <button
                  type="button"
                  class="config-tab-btn"
                  :class="{ active: activeConfigTab === 'patch' }"
                  @click="activeConfigTab = 'patch'"
                >
                  <FileCode :size="15" />
                  <span>配置文件补丁（推荐）</span>
                </button>
                <button
                  type="button"
                  class="config-tab-btn"
                  :class="{ active: activeConfigTab === 'gui' }"
                  @click="activeConfigTab = 'gui'"
                >
                  <Sliders :size="15" />
                  <span>界面粘贴配置（可选）</span>
                </button>
              </div>

              <!-- Tab 1 (默认): 配置文件补丁 -->
              <div v-if="activeConfigTab === 'patch'" class="tab-pane">
                <!-- 按钮栏：主按钮下载完整补丁 + 复制全部 + 分块增量复制 -->
                <div class="patch-actions-toolbar">
                  <button
                    type="button"
                    class="patch-dl-btn md-state-layer"
                    :disabled="downloadingPatch"
                    @click="handleDownloadPatch"
                  >
                    <Download :size="15" />
                    <span>{{ downloadingPatch ? '正在生成补丁…' : '下载完整 cordis.patch.yml' }}</span>
                  </button>

                  <button
                    type="button"
                    class="copy-pill-btn md-state-layer"
                    :class="{ copied: copiedField === 'patch_all' }"
                    :disabled="!patchText"
                    @click="copyText(patchText, 'patch_all')"
                  >
                    <Check v-if="copiedField === 'patch_all'" :size="14" />
                    <Copy v-else :size="14" />
                    <span>{{ copiedField === 'patch_all' ? '已复制全部' : '复制全部' }}</span>
                  </button>

                  <div class="chunk-copy-group">
                    <span class="chunk-group-label">老用户增量追加：</span>
                    <button
                      type="button"
                      class="copy-pill-btn md-state-layer"
                      :class="{ copied: copiedField === 'patch_model' }"
                      :disabled="!hasModelSection"
                      @click="copyText(modelPatchSection, 'patch_model')"
                    >
                      <Check v-if="copiedField === 'patch_model'" :size="13" />
                      <Copy v-else :size="13" />
                      <span>{{ copiedField === 'patch_model' ? '已复制模型块' : '复制模型配置' }}</span>
                    </button>
                    <button
                      type="button"
                      class="copy-pill-btn md-state-layer"
                      :class="{ copied: copiedField === 'patch_market' }"
                      :disabled="!marketPatchSection"
                      @click="copyText(marketPatchSection, 'patch_market')"
                    >
                      <Check v-if="copiedField === 'patch_market'" :size="13" />
                      <Copy v-else :size="13" />
                      <span>{{ copiedField === 'patch_market' ? '已复制市场块' : '复制插件市场配置' }}</span>
                    </button>
                    <button
                      type="button"
                      class="copy-pill-btn md-state-layer"
                      :class="{ copied: copiedField === 'patch_mcp' }"
                      :disabled="!patchHasMcp || !mcpPatchSection"
                      :title="patchHasMcp ? '复制带个人 Token 的 MCP 配置块' : '本次未取得 MCP 凭证，请稍后重试'"
                      @click="copyText(mcpPatchSection, 'patch_mcp')"
                    >
                      <Check v-if="copiedField === 'patch_mcp'" :size="13" />
                      <Copy v-else :size="13" />
                      <span>{{ copiedField === 'patch_mcp' ? '已复制 MCP 块' : '复制 MCP 配置' }}</span>
                    </button>
                  </div>
                </div>

                <!-- 可折叠/可滚动 cordis.patch.yml 代码预览框 -->
                <div class="patch-preview-card">
                  <div class="patch-preview-head">
                    <div class="patch-preview-title">
                      <FileCode :size="15" />
                      <span>cordis.patch.yml 实时预览</span>
                      <span v-if="patchText && !patchHasMcp" class="patch-mcp-warn">
                        （未取得 MCP Token，请稍后刷新重试）
                      </span>
                    </div>
                    <div class="patch-preview-head-actions">
                      <button
                        v-if="patchError"
                        type="button"
                        class="copy-pill-btn md-state-layer"
                        @click="loadCordisPatchPreview"
                      >
                        <RotateCcw :size="13" />
                        <span>重试加载</span>
                      </button>
                      <button
                        type="button"
                        class="copy-pill-btn md-state-layer"
                        @click="patchExpanded = !patchExpanded"
                      >
                        <ChevronUp v-if="patchExpanded" :size="14" />
                        <ChevronDown v-else :size="14" />
                        <span>{{ patchExpanded ? '收起预览' : '展开预览' }}</span>
                      </button>
                    </div>
                  </div>
                  <div v-if="patchExpanded" class="patch-preview-body">
                    <div v-if="loadingPatch" class="patch-preview-status">正在生成个人配置预览…</div>
                    <div v-else-if="patchError" class="patch-preview-status error">{{ patchError }}</div>
                    <pre v-else class="patch-code-pre"><code>{{ patchText }}</code></pre>
                  </div>
                </div>

                <!-- 2 行白话操作步骤 -->
                <div class="patch-steps-guide compact-two-lines">
                  <div class="p-step-row">
                    <span class="p-num-badge">1</span>
                    <div class="p-desc-content">
                      打开 DSH「设置 → 打开配置文件」备份原文件，覆盖整份文件或追加所需增量块；
                    </div>
                  </div>
                  <div class="p-step-row">
                    <span class="p-num-badge">2</span>
                    <div class="p-desc-content">
                      重启客户端，在「设置 → 模型」填入上方专属 API Key（插件可在客户端「插件 → 发现」安装，MCP 状态可在<RouterLink :to="{ name: 'capabilities' }">能力中心</RouterLink>查看）。
                    </div>
                  </div>
                </div>
              </div>

              <!-- Tab 2 (可选): 界面粘贴配置 -->
              <div v-else class="tab-pane">
                <p class="tab-instruction">
                  打开 DeepSeek Harness 客户端，点击左下角
                  <code>更多 → 设置 → 模型 → 添加模型提供商 → 自定义模型 API</code>，逐项复制并填入下方参数。
                </p>

                <div class="gui-fields-list">
                  <div class="gui-field-row">
                    <div class="f-info">
                      <span class="f-name">Provider ID</span>
                      <span class="f-tip">保持默认标识</span>
                    </div>
                    <div class="f-value-box">
                      <code class="field-code">{{ myTokenDetail?.provider_id || '加载中…' }}</code>
                      <button
                        type="button"
                        class="f-copy-btn md-state-layer"
                        :class="{ copied: copiedField === 'f_pid' }"
                        :disabled="!myTokenDetail?.provider_id"
                        @click="copyText(myTokenDetail?.provider_id || '', 'f_pid')"
                      >
                        <Check v-if="copiedField === 'f_pid'" :size="13" />
                        <Copy v-else :size="13" />
                        <span>{{ copiedField === 'f_pid' ? '已复制' : '复制' }}</span>
                      </button>
                    </div>
                  </div>

                  <div class="gui-field-row">
                    <div class="f-info">
                      <span class="f-name">显示名称 (Display Name)</span>
                      <span class="f-tip">客户端模型选择下拉框中的分组名</span>
                    </div>
                    <div class="f-value-box">
                      <code class="field-code">{{ myTokenDetail?.provider_name || '加载中…' }}</code>
                      <button
                        type="button"
                        class="f-copy-btn md-state-layer"
                        :class="{ copied: copiedField === 'f_pname' }"
                        :disabled="!myTokenDetail?.provider_name"
                        @click="copyText(myTokenDetail?.provider_name || '', 'f_pname')"
                      >
                        <Check v-if="copiedField === 'f_pname'" :size="13" />
                        <Copy v-else :size="13" />
                        <span>{{ copiedField === 'f_pname' ? '已复制' : '复制' }}</span>
                      </button>
                    </div>
                  </div>

                  <div class="gui-field-row">
                    <div class="f-info">
                      <span class="f-name">API 地址 (Base URL)</span>
                      <span class="f-tip">内网聚合网关统一端口与版本端点</span>
                    </div>
                    <div class="f-value-box">
                      <code class="field-code">{{ myTokenDetail?.base_url || '加载中…' }}</code>
                      <button
                        type="button"
                        class="f-copy-btn md-state-layer"
                        :class="{ copied: copiedField === 'f_url' }"
                        :disabled="!myTokenDetail?.base_url"
                        @click="copyText(myTokenDetail?.base_url || '', 'f_url')"
                      >
                        <Check v-if="copiedField === 'f_url'" :size="13" />
                        <Copy v-else :size="13" />
                        <span>{{ copiedField === 'f_url' ? '已复制' : '复制' }}</span>
                      </button>
                    </div>
                  </div>

                  <div class="gui-field-row">
                    <div class="f-info">
                      <span class="f-name">API 协议 (Protocol)</span>
                      <span class="f-tip">在下拉列表选择 OpenAI Chat Completions</span>
                    </div>
                    <div class="f-value-box">
                      <code class="field-code">OpenAI Chat Completions</code>
                    </div>
                  </div>
                </div>

                <div class="model-refresh-hint">
                  <Info :size="16" />
                  <span>
                    <strong>首次创建提供商前必须添加模型。</strong>
                    填好地址和上方专属 API Key 后，点「获取可用模型」，勾选模型并点「添加所选」，再点「创建提供商」。
                  </span>
                </div>
                <div class="guide-links">
                  <RouterLink :to="{ name: 'harness-guide', hash: '#step-5' }" class="guide-link md-state-layer">
                    <BookOpen :size="16" />
                    <span>按图获取模型并保存</span>
                  </RouterLink>
                  <RouterLink :to="{ name: 'harness-guide', hash: '#step-10' }" class="guide-link md-state-layer">
                    <ImageIcon :size="16" />
                    <span>按图开启图片输入</span>
                  </RouterLink>
                </div>
              </div>
            </template>
          </div>
        </div>
      </div>
    </section>

    <!-- 弹窗 -->
    <LoginModal v-model="showLoginModal" />
  </div>
</template>

<style scoped>
.guide-links {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
}

.guide-link {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-height: 44px;
  padding: 0 12px;
  border-radius: var(--md-sys-shape-corner-full);
  color: var(--md-sys-color-primary);
  font-weight: 600;
  text-decoration: underline;
  text-underline-offset: 3px;
}

.home-guide-view {
  display: flex;
  flex-direction: column;
  gap: 36px;
  min-width: 0;
  max-width: 100%;
}

.models-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(280px, 100%), 1fr));
  gap: 18px;
}

.model-elevated-card {
  padding: 22px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  max-width: 100%;
}

.model-card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.model-name-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
  padding: 0;
  border: none;
  background: transparent;
  cursor: pointer;
  text-align: left;
  color: inherit;
}

.model-name-text {
  font-size: 15px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
  line-height: 1.3;
  word-break: break-all;
}

.model-copy-icon {
  flex-shrink: 0;
  color: var(--md-sys-color-on-surface-variant);
  opacity: 0.7;
  transition: opacity 0.15s ease, color 0.15s ease;
}

.model-name-btn:hover .model-copy-icon {
  opacity: 1;
  color: var(--md-sys-color-primary);
}

.model-copy-icon.is-copied {
  opacity: 1;
  color: var(--sys-status-success-text);
}

.main-rec-badge {
  font-size: 11px;
  font-weight: 600;
  padding: 3px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: #1F1F1F;
  color: #FFFFFF;
  white-space: nowrap;
}

:root[data-theme="dark"] .main-rec-badge {
  background-color: #FFFFFF;
  color: #1F1F1F;
}

.model-desc-text {
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
  line-height: 1.45;
  flex: 1;
}

.model-tags-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 4px;
}

.m-tag-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 11px;
  font-weight: 500;
  padding: 3px 8px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-surface-variant);
}

.model-metrics-bar {
  margin-top: 6px;
  padding-top: 10px;
  border-top: 1px dashed var(--md-sys-color-outline-variant);
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.metric-status-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.metric-kv-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.metric-kv {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.metric-label {
  font-size: 11.5px;
  color: var(--md-sys-color-on-surface-variant);
}

.metric-val {
  font-size: 12px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.health-slots {
  display: inline-flex;
  align-items: center;
  gap: 2px;
  margin-left: auto;
}

.health-slot {
  width: 3px;
  height: 12px;
  border-radius: 1.5px;
}

.health-slot.is-ok {
  background-color: #22c55e;
}

.health-slot.is-err {
  background-color: #ef4444;
}

.health-slot.is-idle {
  background-color: var(--md-sys-color-outline-variant);
}

/* Stepper 引导区 */
.stepper-section {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.section-title-box {
  margin-bottom: 4px;
}

.section-title {
  font-size: 20px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
  margin-bottom: 6px;
}

.section-desc {
  font-size: 14px;
  color: var(--md-sys-color-on-surface-variant);
}

.stepper-timeline {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.step-card {
  display: flex;
  gap: 20px;
  padding: 24px;
  min-width: 0;
  max-width: 100%;
}

.step-badge-col {
  display: flex;
  flex-direction: column;
  align-items: center;
  flex-shrink: 0;
  width: 36px;
}

.step-num-badge {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  background-color: #1F1F1F;
  color: #FFFFFF;
  font-size: 16px;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

:root[data-theme="dark"] .step-num-badge {
  background-color: #FFFFFF;
  color: #1F1F1F;
}

.step-connector-line {
  flex: 1;
  width: 0;
  border-left: 2px dashed rgba(0, 0, 0, 0.08);
  margin-top: 8px;
  min-height: 24px;
}

:root[data-theme="dark"] .step-connector-line {
  border-left-color: rgba(255, 255, 255, 0.12);
}

.step-card-content {
  flex: 1;
  min-width: 0;
  max-width: 100%;
}

.tab-pane {
  min-width: 0;
  max-width: 100%;
}

.step-card-header {
  margin-bottom: 6px;
}

.step-heading {
  font-size: 16px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
  display: inline-block;
  margin-right: 12px;
}

.step-sub {
  font-size: 13px;
  color: var(--md-sys-color-outline);
}

.step-text {
  font-size: 14px;
  color: var(--md-sys-color-on-surface-variant);
  margin-bottom: 16px;
  line-height: 1.5;
}

/* Step 1 安装包条带 (无多余外边框) */
.installer-strip {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 14px 18px;
  background-color: var(--md-sys-color-primary-container);
  border-radius: var(--md-sys-shape-corner-medium);
  flex-wrap: wrap;
}

.inst-icon-base {
  width: 40px;
  height: 40px;
  border-radius: 10px;
  background-color: var(--md-sys-color-surface-container-lowest);
  color: var(--md-sys-color-on-surface);
  display: flex;
  align-items: center;
  justify-content: center;
}

.inst-meta {
  flex: 1;
  min-width: 200px;
}

.inst-title {
  font-size: 14px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
  margin-bottom: 2px;
}

.inst-details {
  font-size: 12px;
  color: var(--md-sys-color-outline);
}

.inst-dl-btn {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 18px;
  background-color: #1F1F1F;
  color: #FFFFFF;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 13px;
  font-weight: 600;
  text-decoration: none;
  transition: opacity 0.2s;
}

.inst-dl-btn:hover {
  opacity: 0.9;
}

:root[data-theme="dark"] .inst-dl-btn {
  background-color: #FFFFFF;
  color: #1F1F1F;
}

/* Step 2 工号条带 */
.logged-key-strip {
  padding: 16px 20px;
  background-color: var(--md-sys-color-primary-container);
  border-radius: var(--md-sys-shape-corner-medium);
}

.key-strip-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 12px;
}

.key-user-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.key-strip-bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background-color: var(--md-sys-color-surface-container-lowest);
  padding: 10px 14px;
  border-radius: var(--md-sys-shape-corner-small);
  gap: 12px;
}

.key-code-block {
  font-family: "Cascadia Mono", "Consolas", monospace;
  font-size: 13px;
  color: var(--md-sys-color-on-surface);
  word-break: break-all;
}

.copy-pill-btn {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 6px 12px;
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-surface);
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: all 0.2s;
}

.copy-pill-btn.copied {
  background-color: var(--sys-status-success-bg, #E6F4EA);
  color: var(--sys-status-success-text, #137333);
}

.verify-trigger-strip {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 14px 18px;
  background-color: var(--md-sys-color-primary-container);
  border-radius: var(--md-sys-shape-corner-medium);
  flex-wrap: wrap;
  gap: 12px;
}

.trigger-intro {
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.trigger-action-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 18px;
  background-color: #1F1F1F;
  color: #FFFFFF;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}

:root[data-theme="dark"] .trigger-action-btn {
  background-color: #FFFFFF;
  color: #1F1F1F;
}

/* Step 3 Tabs & Items */
.config-tabs-nav {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 20px;
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  padding-bottom: 12px;
}

.config-tab-btn {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 16px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 13px;
  font-weight: 500;
  color: var(--md-sys-color-on-surface-variant);
  background-color: var(--md-sys-color-primary-container);
  cursor: pointer;
  transition: all 0.2s;
}

.config-tab-btn.active {
  background-color: #1F1F1F;
  color: #FFFFFF;
  font-weight: 600;
}

:root[data-theme="dark"] .config-tab-btn.active {
  background-color: #FFFFFF;
  color: #1F1F1F;
}

.tab-instruction {
  font-size: 14px;
  color: var(--md-sys-color-on-surface-variant);
  margin-bottom: 16px;
  line-height: 1.5;
}

.tab-instruction code {
  background-color: var(--md-sys-color-primary-container);
  padding: 2px 6px;
  border-radius: 4px;
  font-family: "Cascadia Mono", monospace;
  font-size: 13px;
}

.gui-fields-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-bottom: 16px;
}

.gui-field-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 18px;
  background-color: var(--md-sys-color-primary-container);
  border-radius: var(--md-sys-shape-corner-medium);
  gap: 16px;
  flex-wrap: wrap;
}

.gui-field-row.highlight-row {
  background-color: color-mix(in srgb, var(--md-sys-color-primary-container) 70%, var(--md-sys-color-surface-container-highest));
}

.f-info {
  display: flex;
  flex-direction: column;
}

.f-name {
  font-size: 13px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.f-tip {
  font-size: 12px;
  color: var(--md-sys-color-outline);
}

.f-value-box {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  min-width: 0;
  max-width: 100%;
}

.field-code {
  font-family: "Cascadia Mono", "Consolas", monospace;
  font-size: 13px;
  padding: 6px 10px;
  background-color: var(--md-sys-color-surface-container-lowest);
  border-radius: 6px;
  color: var(--md-sys-color-on-surface);
  max-width: 100%;
  word-break: break-all;
  overflow-wrap: anywhere;
}

.f-copy-btn {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 6px 12px;
  background-color: var(--md-sys-color-surface-container-lowest);
  color: var(--md-sys-color-on-surface);
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  white-space: nowrap;
  transition: all 0.2s;
}

.f-copy-btn.copied {
  background-color: var(--sys-status-success-bg, #E6F4EA);
  color: var(--sys-status-success-text, #137333);
}

.f-copy-btn.primary {
  background-color: #1F1F1F;
  color: #FFFFFF;
  font-weight: 600;
}

:root[data-theme="dark"] .f-copy-btn.primary {
  background-color: #FFFFFF;
  color: #1F1F1F;
}

.model-refresh-hint {
  display: flex;
  align-items: flex-start;
  gap: 10px;
  padding: 12px 18px;
  background-color: var(--md-sys-color-primary-container);
  border-radius: var(--md-sys-shape-corner-small);
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
  line-height: 1.5;
}

/* Patch Tab */
.patch-steps-guide {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.p-step-row {
  display: flex;
  gap: 14px;
  align-items: flex-start;
  padding: 14px 18px;
  background-color: var(--md-sys-color-primary-container);
  border-radius: var(--md-sys-shape-corner-medium);
}

.p-num-badge {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  background-color: #1F1F1F;
  color: #FFFFFF;
  font-weight: 700;
  font-size: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

:root[data-theme="dark"] .p-num-badge {
  background-color: #FFFFFF;
  color: #1F1F1F;
}

.p-desc-content {
  font-size: 13px;
  color: var(--md-sys-color-on-surface);
  line-height: 1.5;
  min-width: 0;
  max-width: 100%;
  overflow-wrap: anywhere;
}

.patch-dl-btn {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 8px 16px;
  background-color: #1F1F1F;
  color: #FFFFFF;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 13px;
  font-weight: 600;
  text-decoration: none;
}

:root[data-theme="dark"] .patch-dl-btn {
  background-color: #FFFFFF;
  color: #1F1F1F;
}

.toggle-eye-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: 6px;
  background-color: var(--md-sys-color-surface-container-lowest);
  color: var(--md-sys-color-on-surface-variant);
  border: 1px solid var(--md-sys-color-outline-variant, #E0E2E6);
  cursor: pointer;
  transition: all 0.2s;
}

.toggle-eye-btn:hover {
  background-color: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface);
}

.pending-tip-text {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  color: #D97706;
  font-weight: 500;
}

.spin-icon {
  animation: spin 1s linear infinite;
}

@keyframes spin {
  from { transform: rotate(0deg); }
  to { transform: rotate(360deg); }
}

.step2-header-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}

.step2-login-gate {
  align-items: center;
  padding: 18px 20px;
}

.login-gate-info {
  flex: 1;
  min-width: 240px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.login-gate-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.compact-key-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding: 10px 14px;
  margin-bottom: 16px;
  background-color: var(--md-sys-color-primary-container);
  border-radius: var(--md-sys-shape-corner-medium);
}

.compact-key-left {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  min-width: 0;
}

.compact-user-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container-lowest);
  color: var(--md-sys-color-on-surface);
  font-size: 12px;
  font-weight: 600;
}

.compact-key-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.compact-key-code {
  padding: 4px 8px;
  border-radius: 6px;
  background-color: var(--md-sys-color-surface-container-lowest);
}

.compact-key-hint {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.compact-key-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}

.compact-key-fallback {
  margin-bottom: 16px;
}

.patch-actions-toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  margin-bottom: 14px;
}

.patch-actions-toolbar button:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.chunk-copy-group {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding-left: 6px;
  border-left: 1px solid var(--md-sys-color-outline-variant);
}

.chunk-group-label {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
  font-weight: 500;
}

.patch-preview-card {
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: var(--md-sys-shape-corner-medium);
  background-color: var(--md-sys-color-surface-container-low);
  overflow: hidden;
  margin-bottom: 14px;
}

.patch-preview-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 14px;
  background-color: var(--md-sys-color-primary-container);
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  flex-wrap: wrap;
}

.patch-preview-title {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.patch-mcp-warn {
  font-size: 12px;
  font-weight: 500;
  color: var(--md-sys-color-error);
}

.patch-preview-head-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

.patch-preview-body {
  max-height: 320px;
  overflow: auto;
  padding: 12px 14px;
}

.patch-preview-status {
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
  padding: 8px 0;
}

.patch-preview-status.error {
  color: var(--md-sys-color-error);
}

.patch-code-pre {
  margin: 0;
  font-family: "Cascadia Mono", "Consolas", monospace;
  font-size: 12px;
  line-height: 1.55;
  color: var(--md-sys-color-on-surface);
  white-space: pre;
}

.compact-two-lines {
  gap: 8px;
}

@media (max-width: 640px) {
  .home-guide-view {
    gap: 24px;
  }

  .step-card {
    padding: 16px 14px;
    gap: 12px;
  }

  .step-badge-col {
    width: 28px;
  }

  .step-num-badge {
    width: 28px;
    height: 28px;
    font-size: 13px;
  }

  .installer-strip,
  .logged-key-strip,
  .verify-trigger-strip,
  .compact-key-bar,
  .gui-field-row,
  .p-step-row {
    padding: 12px;
    gap: 10px;
    min-width: 0;
    max-width: 100%;
  }

  .inst-meta,
  .login-gate-info,
  .f-info,
  .compact-key-left {
    min-width: 0;
    max-width: 100%;
    flex: 1 1 100%;
  }

  .key-strip-bottom,
  .compact-key-actions,
  .patch-preview-head-actions {
    flex-wrap: wrap;
    max-width: 100%;
  }

  .chunk-copy-group {
    padding-left: 0;
    border-left: 0;
    width: 100%;
  }

  .step-card button,
  .step-card a {
    max-width: 100%;
    white-space: normal;
    word-break: break-word;
    text-align: left;
  }

  .guide-link {
    min-height: 36px;
    padding: 6px 10px;
    line-height: 1.4;
  }
}
</style>
