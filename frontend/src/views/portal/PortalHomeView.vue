<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowRight,
  Blocks,
  Cpu,
  FileSearch,
  KeyRound,
  LayoutGrid,
  Lock,
  Maximize2,
  Network,
  Play,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  Volume2,
  VolumeX,
} from 'lucide-vue-next'
import { MdButton, MdCard } from '@/components/m3'
import { api } from '@/api'
import { useOneChat } from '@/composables/useOneChat'

interface HeroVideoData {
  id: number
  title: string
  description?: string | null
  stream_url: string
}

const router = useRouter()
const { launchOneChat } = useOneChat()
const heroVideo = ref<HeroVideoData | null>(null)
const videoLoading = ref(true)
const isMuted = ref(true)
const modelsCount = ref<number | null>(null)
const heroVideoRef = ref<HTMLVideoElement | null>(null)

async function loadHomeData() {
  videoLoading.value = true
  try {
    const [videoRes, modelsRes] = await Promise.allSettled([
      api.getHeroVideo() as Promise<{ has_video?: boolean; data?: HeroVideoData | null }>,
      api.getModels() as Promise<{ total?: number; data?: unknown[] }>,
    ])
    if (videoRes.status === 'fulfilled' && videoRes.value?.has_video && videoRes.value.data) {
      heroVideo.value = videoRes.value.data
    }
    if (modelsRes.status === 'fulfilled') {
      modelsCount.value = modelsRes.value?.total ?? modelsRes.value?.data?.length ?? null
    }
  } finally {
    videoLoading.value = false
  }
}

function toggleMute() {
  isMuted.value = !isMuted.value
  if (heroVideoRef.value) {
    heroVideoRef.value.muted = isMuted.value
  }
}

async function enterFullscreen() {
  const target = heroVideoRef.value
  if (!target) return
  if (document.fullscreenElement) {
    await document.exitFullscreen()
    return
  }
  if (target.requestFullscreen) {
    await target.requestFullscreen()
  }
}

const capabilityCards = [
  {
    icon: Sparkles,
    title: 'OneChat 网页对话',
    desc: '零安装免配置，默认挂载全行大模型与个人 MCP 能力，打开浏览器即刻使用。',
    action: () => launchOneChat(),
  },
  {
    icon: Blocks,
    title: 'MCP 能力中心',
    desc: '星环 DAAS、如E查图谱、TICM 资金、办公文档与图表等按需装配，OneChat 与桌面端同步生效。',
    to: '/capabilities',
  },
  {
    icon: LayoutGrid,
    title: 'One 工作台与业务磁贴',
    desc: '沉淀高频分析指令与提示词模板，全行经验一键共享、开箱即用。',
    to: '/workspace',
  },
]

const scenarios = [
  {
    icon: TrendingUp,
    title: '金融市场资金助手',
    desc: '联动 TICM 资金与行情数据，快速汇总同业拆借、债券持仓与资金头寸并生成走势图。',
    to: '/capabilities',
    cta: '装配资金工具',
  },
  {
    icon: Network,
    title: '对公授信尽调与图谱',
    desc: '串联如E查企业图谱与星环 DAAS 指标，一键穿透关联方与股权结构，辅助尽调分析。',
    to: '/workspace',
    cta: '进入工作台',
  },
  {
    icon: FileSearch,
    title: '全行合规制度智脑',
    desc: '直连全行制度职责库与泛微 OA 流程，精准溯源条款依据，辅助合规审查与职责检索。',
    to: '/quickstart',
    cta: '接入客户端',
  },
]

const securityPillars = [
  {
    icon: ShieldCheck,
    title: '内网运行，数据不出界',
    desc: '全行自部署模型底座与私有仓库全链路内网闭环，敏感业务数据零出域。',
  },
  {
    icon: KeyRound,
    title: '分级授权，按岗精细管控',
    desc: 'L0–L3 能力分级审批，员工个人凭据加密隔离存储，高敏工具按需申领。',
  },
  {
    icon: Lock,
    title: '全程审计，每笔调用可溯',
    desc: '网关 Token 与 MCP 工具调用全程留痕，配合运营看板实时掌控可用率与延迟。',
  },
]

onMounted(() => {
  void loadHomeData()
})
</script>

<template>
  <div class="portal-home">
    <!-- Hero 区：居中极简排版 + 16:9 宽幅视频主角 -->
    <section class="hero-section">
      <div class="hero-header">
        <h1 class="hero-title">One 工作台 · 让业务与数据开口说话</h1>
        <div class="hero-actions">
          <MdButton variant="filled" @click="launchOneChat">
            <span>打开 OneChat 对话</span>
            <template #trailingIcon><ArrowRight :size="16" /></template>
          </MdButton>
          <MdButton variant="outlined" @click="router.push('/capabilities')">
            <span>装配 MCP 能力</span>
          </MdButton>
        </div>
        <button type="button" class="hero-dsh-link" @click="router.push('/quickstart')">
          <span>使用桌面端（DeepSeek Harness）？前往快速上手 →</span>
        </button>
      </div>

      <div class="hero-video-container">
        <template v-if="heroVideo">
          <video
            ref="heroVideoRef"
            class="hero-video"
            :src="heroVideo.stream_url"
            autoplay
            muted
            loop
            playsinline
          />
          <div class="video-controls">
            <button
              type="button"
              class="video-pill-btn"
              :aria-label="isMuted ? '开启声音' : '静音'"
              @click="toggleMute"
            >
              <VolumeX v-if="isMuted" :size="14" />
              <Volume2 v-else :size="14" />
              <span>{{ isMuted ? '开启声音' : '静音' }}</span>
            </button>
            <button
              type="button"
              class="video-pill-btn"
              aria-label="全屏"
              @click="enterFullscreen"
            >
              <Maximize2 :size="14" />
              <span>全屏</span>
            </button>
          </div>
        </template>

        <div v-else class="video-placeholder">
          <span class="placeholder-icon">
            <Play :size="22" />
          </span>
          <p class="placeholder-title">
            {{ videoLoading ? '正在加载宣传视频…' : '暂未上传首页宣传视频' }}
          </p>
          <p class="placeholder-desc">
            管理员可在「后台管理 → 文件管理」上传 .mp4 视频并设为推荐，即可在此自动播放。
          </p>
        </div>
      </div>
    </section>

    <!-- 板块一：核心能力 -->
    <section class="home-section">
      <h2 class="section-title">核心能力</h2>
      <div class="grid-4">
        <MdCard
          v-for="card in capabilityCards"
          :key="card.title"
          variant="outlined"
          clickable
          class="m3-flat-card"
          @click="card.action ? card.action() : card.to && router.push(card.to)"
        >
          <div class="card-icon-neutral">
            <component :is="card.icon" :size="20" />
          </div>
          <h3 class="card-title">{{ card.title }}</h3>
          <p class="card-desc">{{ card.desc }}</p>
        </MdCard>

        <MdCard
          variant="outlined"
          clickable
          class="m3-flat-card"
          @click="router.push('/quickstart')"
        >
          <div class="card-top-row">
            <div class="card-icon-neutral">
              <Cpu :size="20" />
            </div>
            <span class="model-count-badge">
              {{ modelsCount !== null ? `${modelsCount} 个模型在线` : '实时网关' }}
            </span>
          </div>
          <h3 class="card-title">自部署模型底座</h3>
          <p class="card-desc">
            汇聚行内自部署 DeepSeek 与 Qwen 系列模型，统一网关接入并实时监控可用率、延迟与吞吐。
          </p>
        </MdCard>
      </div>
    </section>

    <!-- 板块二：业务场景 -->
    <section class="home-section">
      <h2 class="section-title">业务场景</h2>
      <div class="grid-3">
        <MdCard
          v-for="item in scenarios"
          :key="item.title"
          variant="outlined"
          class="m3-flat-card"
        >
          <div class="card-icon-neutral">
            <component :is="item.icon" :size="20" />
          </div>
          <h3 class="card-title">{{ item.title }}</h3>
          <p class="card-desc">{{ item.desc }}</p>
          <template #actions>
            <MdButton variant="text" @click="router.push(item.to)">
              <span>{{ item.cta }}</span>
              <template #trailingIcon><ArrowRight :size="14" /></template>
            </MdButton>
          </template>
        </MdCard>
      </div>
    </section>

    <!-- 板块三：安全与可控 -->
    <section class="home-section">
      <h2 class="section-title">安全与可控</h2>
      <div class="grid-3">
        <MdCard
          v-for="sec in securityPillars"
          :key="sec.title"
          variant="outlined"
          class="m3-flat-card m3-surface-low-card"
        >
          <div class="card-icon-neutral">
            <component :is="sec.icon" :size="20" />
          </div>
          <h3 class="card-title">{{ sec.title }}</h3>
          <p class="card-desc">{{ sec.desc }}</p>
        </MdCard>
      </div>
    </section>
  </div>
</template>

<style scoped>
.portal-home {
  display: flex;
  flex-direction: column;
  gap: 56px;
  padding: 24px 0 40px;
}

/* Hero 区 */
.hero-section {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 32px;
  padding-top: 20px;
}

.hero-header {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 20px;
  max-width: 820px;
}

.hero-title {
  margin: 0;
  font-size: clamp(28px, 3.4vw, 42px);
  font-weight: 700;
  line-height: 1.25;
  letter-spacing: -0.02em;
  color: var(--md-sys-color-on-surface);
}

.hero-actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 12px;
}

.hero-dsh-link {
  background: transparent;
  border: none;
  padding: 2px 6px;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
  transition: color 0.15s ease;
}

.hero-dsh-link:hover {
  color: var(--md-sys-color-primary);
  text-decoration: underline;
}

.hero-video-container {
  position: relative;
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
  aspect-ratio: 16 / 9;
  border-radius: 24px;
  overflow: hidden;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface-container-low);
}

.hero-video {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.video-controls {
  position: absolute;
  right: 16px;
  bottom: 16px;
  display: flex;
  align-items: center;
  gap: 8px;
}

.video-pill-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 12px;
  border-radius: var(--md-sys-shape-corner-full);
  border: 1px solid color-mix(in srgb, var(--md-sys-color-outline-variant) 60%, transparent);
  background: color-mix(in srgb, var(--md-sys-color-inverse-surface) 78%, transparent);
  color: var(--md-sys-color-inverse-on-surface);
  font-size: 12px;
  font-weight: 500;
  cursor: pointer;
  backdrop-filter: blur(8px);
  transition: opacity 0.15s ease;
}

.video-pill-btn:hover {
  opacity: 0.9;
}

.video-placeholder {
  width: 100%;
  height: 100%;
  padding: 24px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  gap: 10px;
}

.placeholder-icon {
  width: 48px;
  height: 48px;
  border-radius: var(--md-sys-shape-corner-full);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface-variant);
}

.placeholder-title {
  margin: 0;
  font-size: 15px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.placeholder-desc {
  margin: 0;
  max-width: 440px;
  font-size: 13px;
  line-height: 1.5;
  color: var(--md-sys-color-on-surface-variant);
}

/* 板块通用 */
.home-section {
  display: flex;
  flex-direction: column;
  gap: 20px;
  max-width: 1120px;
  width: 100%;
  margin: 0 auto;
}

.section-title {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
  line-height: 1.3;
  color: var(--md-sys-color-on-surface);
}

.grid-4 {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
}

.grid-3 {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
}

.m3-flat-card {
  height: 100%;
}

.m3-surface-low-card {
  background-color: var(--md-sys-color-surface-container-low);
}

.card-top-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.card-icon-neutral {
  width: 40px;
  height: 40px;
  border-radius: var(--md-sys-shape-corner-small);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface);
  margin-bottom: 14px;
}

.card-top-row .card-icon-neutral {
  margin-bottom: 0;
}

.card-top-row {
  margin-bottom: 14px;
}

.model-count-badge {
  font-size: 12px;
  font-weight: 500;
  color: var(--md-sys-color-primary);
  white-space: nowrap;
}

.card-title {
  margin: 0 0 8px;
  font-size: 16px;
  font-weight: 600;
  line-height: 1.35;
  color: var(--md-sys-color-on-surface);
}

.card-desc {
  margin: 0;
  font-size: 13.5px;
  line-height: 1.6;
  color: var(--md-sys-color-on-surface-variant);
}

@media (max-width: 1024px) {
  .grid-4 {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 760px) {
  .portal-home {
    gap: 40px;
  }

  .grid-4,
  .grid-3 {
    grid-template-columns: 1fr;
  }
}
</style>
