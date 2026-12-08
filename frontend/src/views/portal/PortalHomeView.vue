<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowRight,
  Blocks,
  Cpu,
  Download,
  FileSearch,
  KeyRound,
  Landmark,
  LayoutGrid,
  Lock,
  Maximize2,
  Network,
  Play,
  Puzzle,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  Volume2,
  VolumeX,
} from 'lucide-vue-next'
import { api } from '@/api'

interface HeroVideoData {
  id: number
  title: string
  description?: string | null
  stream_url: string
  file_size?: number
  created_at?: string | null
}

const router = useRouter()
const heroVideo = ref<HeroVideoData | null>(null)
const videoLoading = ref(true)
const isMuted = ref(true)
const modelsCount = ref<number | null>(null)
const heroVideoRef = ref<HTMLVideoElement | null>(null)
const theaterRef = ref<HTMLElement | null>(null)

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

function replayVideo() {
  const el = heroVideoRef.value
  if (!el) return
  el.currentTime = 0
  void el.play()
}

async function enterFullscreen() {
  const target = heroVideoRef.value || theaterRef.value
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
    icon: LayoutGrid,
    badge: '工作台 & 磁贴',
    title: 'One 工作台与业务磁贴',
    desc: '把高频分析指令、提示词模板与个人工具装配沉淀为标准化磁贴，全行经验一键共享、开箱即用。',
    to: '/workspace',
    cta: '进入工作台',
  },
  {
    icon: Blocks,
    badge: '按需装配',
    title: 'MCP 能力中心',
    desc: '星环 DAAS、如E查图谱、TICM 资金、全行制度职责、泛微 OA、企微小秘书按需接入与个人凭据绑定。',
    to: '/capabilities',
    cta: '探索能力中心',
  },
  {
    icon: Puzzle,
    badge: '可视化扩展',
    title: 'DSH 客户端插件生态',
    desc: '工作台内嵌于 DeepSeek Harness，内置 ECharts 交互图表、企业图谱与股权穿透树等可视化插件。',
    to: '/plugins',
    cta: '浏览插件市场',
  },
]

const scenarios = [
  {
    icon: TrendingUp,
    tag: '金融市场条线',
    title: '金融市场资金助手',
    desc: '联动 TICM 资金与行情数据，秒级汇总同业拆借、债券持仓与资金头寸，自动生成晨会简报与走势图。',
    to: '/capabilities',
    action: '装配资金工具',
  },
  {
    icon: Network,
    tag: '对公授信条线',
    title: '对公授信尽调与图谱',
    desc: '串联如E查企业图谱与星环 DAAS 指标，一键穿透关联方与股权结构，快速输出尽调摘要与风险提示。',
    to: '/workspace',
    action: '打开工作台体验',
  },
  {
    icon: FileSearch,
    tag: '内控合规条线',
    title: '全行合规制度智脑',
    desc: '直连全行制度职责库与泛微 OA 流程，精准溯源条款依据，辅助制度比对、合规审查与岗位职责检索。',
    to: '/quickstart',
    action: '立即接入客户端',
  },
]

const securityPillars = [
  {
    icon: ShieldCheck,
    title: '内网运行，数据不出界',
    desc: '全行自部署模型底座与私有 Verdaccio 仓库全链路内网闭环，敏感业务数据零出域。',
  },
  {
    icon: KeyRound,
    title: '分级授权，按岗精细管控',
    desc: 'L0–L3 能力分级审批，支持员工个人凭据加密隔离存储，高敏工具按需申领、即时启停。',
  },
  {
    icon: Lock,
    title: '全程审计，调用全链可溯',
    desc: '网关 Token 与 MCP 工具调用全程留痕审计，配合全行运营看板实时掌控可用率、延迟与用量。',
  },
]

onMounted(() => {
  void loadHomeData()
})
</script>

<template>
  <div class="portal-home">
    <!-- Hero 剧场区 -->
    <section class="hero-stage">
      <div class="hero-glow hero-glow--primary" />
      <div class="hero-glow hero-glow--secondary" />
      <div class="hero-grid-bg" />

      <div class="hero-inner">
        <div class="hero-copy">
          <div class="hero-eyebrow">
            <Sparkles :size="14" />
            <span>One All-in-One AI Platform</span>
          </div>
          <h1 class="hero-title">
            One 工作台 · 属于每位员工的 AI 助手
          </h1>
          <p class="hero-subtitle">
            让业务与数据，真正开口说话
          </p>
          <div class="hero-tags">
            <span class="hero-tag">日常办公</span>
            <span class="hero-tag">经营查数</span>
            <span class="hero-tag">风险穿透</span>
          </div>
          <div class="hero-actions">
            <button type="button" class="cta-primary" @click="router.push('/quickstart')">
              <span>立即快速上手</span>
              <ArrowRight :size="16" />
            </button>
            <button type="button" class="cta-secondary" @click="router.push('/capabilities')">
              <Blocks :size="16" />
              <span>探索能力中心</span>
            </button>
          </div>
        </div>

        <div ref="theaterRef" class="hero-theater">
          <div class="theater-frame">
            <template v-if="heroVideo">
              <video
                ref="heroVideoRef"
                class="theater-video"
                :src="heroVideo.stream_url"
                autoplay
                muted
                loop
                playsinline
              />
              <div class="theater-overlay">
                <div class="theater-caption">
                  <span class="theater-badge">宣传片</span>
                  <span class="theater-title">{{ heroVideo.title }}</span>
                </div>
                <div class="theater-controls">
                  <button
                    type="button"
                    class="theater-btn"
                    :title="isMuted ? '开启声音' : '静音'"
                    @click="toggleMute"
                  >
                    <VolumeX v-if="isMuted" :size="15" />
                    <Volume2 v-else :size="15" />
                    <span>{{ isMuted ? '开启声音' : '静音' }}</span>
                  </button>
                  <button type="button" class="theater-btn" title="重播" @click="replayVideo">
                    <RotateCcw :size="15" />
                    <span>重播</span>
                  </button>
                  <button type="button" class="theater-btn" title="全屏观看" @click="enterFullscreen">
                    <Maximize2 :size="15" />
                    <span>全屏观看</span>
                  </button>
                </div>
              </div>
            </template>
            <div v-else class="theater-placeholder">
              <div class="placeholder-orb">
                <Play :size="26" />
              </div>
              <h3>{{ videoLoading ? '正在加载演示剧场…' : 'AI 业务赋能演示剧场' }}</h3>
              <p>
                管理员可在「后台管理 → 文件管理」上传 .mp4 宣传视频并勾选推荐，即可在此自动轮播展示。
              </p>
              <button type="button" class="placeholder-link" @click="router.push('/downloads')">
                <Download :size="14" />
                <span>前往下载中心查看资料</span>
              </button>
            </div>
          </div>
        </div>
      </div>
    </section>

    <!-- 核心能力全景 -->
    <section class="home-section">
      <div class="section-head">
        <span class="section-kicker">CORE CAPABILITIES</span>
        <h2>核心能力全景</h2>
        <p>模型底座、MCP 工具总线、DSH 插件生态与共享工作台四位一体</p>
      </div>

      <div class="panorama-grid">
        <article
          v-for="card in capabilityCards"
          :key="card.title"
          class="glass-card"
          @click="router.push(card.to)"
        >
          <div class="card-top">
            <span class="card-icon-wrap">
              <component :is="card.icon" :size="20" />
            </span>
            <span class="card-badge">{{ card.badge }}</span>
          </div>
          <h3>{{ card.title }}</h3>
          <p>{{ card.desc }}</p>
          <span class="card-link">
            <span>{{ card.cta }}</span>
            <ArrowRight :size="14" />
          </span>
        </article>

        <!-- 第 4 张：全行自部署多模型底座（展示实时可用模型数量） -->
        <article class="glass-card glass-card--highlight" @click="router.push('/quickstart')">
          <div class="card-top">
            <span class="card-icon-wrap">
              <Cpu :size="20" />
            </span>
            <span class="card-badge card-badge--live">
              {{ modelsCount !== null ? `${modelsCount} 个模型在线` : '实时网关' }}
            </span>
          </div>
          <h3>全行自部署多模型底座</h3>
          <p>
            汇聚 DeepSeek V4 / R1、Qwen3.8 / VL 多模态等行内自部署大模型，统一接入网关并实时监控可用率、延迟与吞吐。
          </p>
          <span class="card-link">
            <span>查看实时模型状态</span>
            <ArrowRight :size="14" />
          </span>
        </article>
      </div>
    </section>

    <!-- 三大条线场景展示 -->
    <section class="home-section">
      <div class="section-head">
        <span class="section-kicker">BUSINESS SCENARIOS</span>
        <h2>三大条线典型场景</h2>
        <p>围绕真实业务流打通查数、尽调与制度检索最后一公里</p>
      </div>

      <div class="scenarios-grid">
        <article v-for="item in scenarios" :key="item.title" class="scenario-card">
          <div class="scenario-head">
            <span class="scenario-icon">
              <component :is="item.icon" :size="20" />
            </span>
            <span class="scenario-tag">{{ item.tag }}</span>
          </div>
          <h3>{{ item.title }}</h3>
          <p>{{ item.desc }}</p>
          <button type="button" class="scenario-btn" @click="router.push(item.to)">
            <span>{{ item.action }}</span>
            <ArrowRight :size="14" />
          </button>
        </article>
      </div>
    </section>

    <!-- 三重安全防线与可管可控 -->
    <section class="home-section security-band">
      <div class="section-head">
        <span class="section-kicker">ENTERPRISE GOVERNANCE</span>
        <h2>三重安全防线与可管可控</h2>
        <p>面向金融级内网生产环境设计，安全合规与员工效率兼得</p>
      </div>

      <div class="security-grid">
        <div v-for="sec in securityPillars" :key="sec.title" class="security-card">
          <div class="security-icon">
            <component :is="sec.icon" :size="22" />
          </div>
          <div>
            <h3>{{ sec.title }}</h3>
            <p>{{ sec.desc }}</p>
          </div>
        </div>
      </div>
    </section>

    <!-- 底部简洁收尾 CTA -->
    <section class="closing-cta">
      <div class="closing-inner">
        <div class="closing-copy">
          <Landmark :size="20" class="closing-icon" />
          <div>
            <h3>两分钟完成 DeepSeek Harness 接入</h3>
            <p>下载客户端与个人配置补丁，立即体验全行 AI 能力与可视化图谱。</p>
          </div>
        </div>
        <div class="closing-actions">
          <button type="button" class="cta-primary" @click="router.push('/quickstart')">
            <span>前往快速上手</span>
            <ArrowRight :size="16" />
          </button>
          <button type="button" class="cta-outline" @click="router.push('/downloads')">
            <Download :size="16" />
            <span>前往下载中心</span>
          </button>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.portal-home {
  display: flex;
  flex-direction: column;
  gap: 44px;
  padding-bottom: 24px;
}

/* Hero 剧场区：深空科技感底色，兼容深浅主题 */
.hero-stage {
  position: relative;
  overflow: hidden;
  border-radius: 24px;
  padding: 40px 36px;
  background: linear-gradient(135deg, #0b1020 0%, #111936 52%, #18173a 100%);
  color: #f4f7ff;
  border: 1px solid rgba(124, 152, 255, 0.22);
  box-shadow: 0 24px 60px rgba(8, 13, 32, 0.28);
}

.hero-glow {
  position: absolute;
  border-radius: 999px;
  filter: blur(72px);
  pointer-events: none;
  opacity: 0.65;
}

.hero-glow--primary {
  width: 380px;
  height: 380px;
  top: -120px;
  left: -80px;
  background: radial-gradient(circle, rgba(59, 130, 246, 0.55), transparent 70%);
}

.hero-glow--secondary {
  width: 420px;
  height: 420px;
  right: -90px;
  bottom: -140px;
  background: radial-gradient(circle, rgba(139, 92, 246, 0.48), transparent 70%);
}

.hero-grid-bg {
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(rgba(148, 163, 184, 0.06) 1px, transparent 1px),
    linear-gradient(90deg, rgba(148, 163, 184, 0.06) 1px, transparent 1px);
  background-size: 32px 32px;
  mask-image: radial-gradient(circle at 60% 45%, black 30%, transparent 85%);
  pointer-events: none;
}

.hero-inner {
  position: relative;
  z-index: 1;
  display: grid;
  grid-template-columns: minmax(0, 1.05fr) minmax(0, 1.15fr);
  gap: 32px;
  align-items: center;
}

.hero-copy {
  display: flex;
  flex-direction: column;
  gap: 16px;
  animation: fadeSlideUp 0.55s ease-out both;
}

.hero-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  align-self: flex-start;
  padding: 5px 12px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.03em;
  color: #a5b4fc;
  background: rgba(99, 102, 241, 0.16);
  border: 1px solid rgba(165, 180, 252, 0.28);
}

.hero-title {
  margin: 0;
  font-size: clamp(26px, 3vw, 38px);
  font-weight: 750;
  line-height: 1.2;
  letter-spacing: -0.02em;
  background: linear-gradient(120deg, #ffffff 10%, #c7d2fe 58%, #93c5fd 100%);
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}

.hero-subtitle {
  margin: 0;
  font-size: clamp(16px, 1.6vw, 20px);
  color: #cbd5e1;
  font-weight: 500;
}

.hero-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.hero-tag {
  padding: 5px 12px;
  border-radius: 999px;
  font-size: 12.5px;
  font-weight: 500;
  color: #e2e8f0;
  background: rgba(255, 255, 255, 0.08);
  border: 1px solid rgba(255, 255, 255, 0.14);
}

.hero-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 6px;
}

.cta-primary {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 11px 20px;
  border-radius: 999px;
  border: none;
  background: linear-gradient(135deg, #3b82f6, #6366f1);
  color: #ffffff;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  box-shadow: 0 10px 24px rgba(59, 130, 246, 0.35);
  transition: transform 0.18s ease, box-shadow 0.18s ease;
}

.cta-primary:hover {
  transform: translateY(-1px);
  box-shadow: 0 14px 28px rgba(99, 102, 241, 0.45);
}

.cta-secondary {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 11px 18px;
  border-radius: 999px;
  border: 1px solid rgba(255, 255, 255, 0.22);
  background: rgba(255, 255, 255, 0.08);
  color: #f8fafc;
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
  backdrop-filter: blur(8px);
  transition: background-color 0.18s ease, border-color 0.18s ease;
}

.cta-secondary:hover {
  background: rgba(255, 255, 255, 0.15);
  border-color: rgba(255, 255, 255, 0.38);
}

/* 视频剧场 */
.hero-theater {
  animation: fadeSlideUp 0.65s ease-out 0.08s both;
}

.theater-frame {
  position: relative;
  aspect-ratio: 16 / 9;
  border-radius: 18px;
  overflow: hidden;
  background: rgba(15, 23, 42, 0.85);
  border: 1px solid rgba(147, 197, 253, 0.35);
  box-shadow:
    0 0 0 1px rgba(99, 102, 241, 0.25),
    0 20px 44px rgba(2, 6, 23, 0.55);
}

.theater-video {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}

.theater-overlay {
  position: absolute;
  inset: auto 0 0 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding: 12px 14px;
  background: linear-gradient(180deg, transparent 0%, rgba(9, 13, 28, 0.86) 100%);
  opacity: 0.92;
  transition: opacity 0.2s ease;
}

.theater-frame:hover .theater-overlay {
  opacity: 1;
}

.theater-caption {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.theater-badge {
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 600;
  background: rgba(59, 130, 246, 0.3);
  color: #bfdbfe;
  flex-shrink: 0;
}

.theater-title {
  font-size: 12.5px;
  font-weight: 500;
  color: #f1f5f9;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.theater-controls {
  display: flex;
  align-items: center;
  gap: 6px;
}

.theater-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 5px 10px;
  border-radius: 999px;
  border: 1px solid rgba(255, 255, 255, 0.2);
  background: rgba(15, 23, 42, 0.72);
  color: #f8fafc;
  font-size: 12px;
  cursor: pointer;
  backdrop-filter: blur(8px);
  transition: background-color 0.16s ease;
}

.theater-btn:hover {
  background: rgba(59, 130, 246, 0.45);
}

.theater-placeholder {
  width: 100%;
  height: 100%;
  padding: 24px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  gap: 10px;
  background: radial-gradient(circle at 50% 35%, rgba(59, 130, 246, 0.2), rgba(15, 23, 42, 0.94) 72%);
}

.placeholder-orb {
  width: 54px;
  height: 54px;
  border-radius: 999px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, rgba(59, 130, 246, 0.35), rgba(139, 92, 246, 0.35));
  border: 1px solid rgba(165, 180, 252, 0.45);
  color: #ffffff;
}

.theater-placeholder h3 {
  margin: 0;
  font-size: 16px;
  color: #f8fafc;
}

.theater-placeholder p {
  margin: 0;
  max-width: 380px;
  font-size: 12.5px;
  line-height: 1.55;
  color: #94a3b8;
}

.placeholder-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 4px;
  padding: 7px 14px;
  border-radius: 999px;
  border: 1px solid rgba(147, 197, 253, 0.35);
  background: rgba(59, 130, 246, 0.16);
  color: #bfdbfe;
  font-size: 12.5px;
  cursor: pointer;
}

/* 通用分区头部 */
.home-section {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.section-head {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.section-kicker {
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.1em;
  color: var(--md-sys-color-primary);
}

.section-head h2 {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
  color: var(--md-sys-color-on-surface);
}

.section-head p {
  margin: 0;
  font-size: 13.5px;
  color: var(--md-sys-color-on-surface-variant);
}

/* 核心能力 4 卡网格 */
.panorama-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
  gap: 16px;
}

.glass-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 20px;
  border-radius: 18px;
  background: var(--md-sys-color-surface-container-lowest);
  border: 1px solid var(--md-sys-color-outline-variant);
  cursor: pointer;
  transition: transform 0.2s ease, border-color 0.2s ease, box-shadow 0.2s ease;
}

.glass-card:hover {
  transform: translateY(-2px);
  border-color: color-mix(in srgb, var(--md-sys-color-primary) 50%, var(--md-sys-color-outline-variant));
  box-shadow: var(--md-sys-elevation-level2);
}

.glass-card--highlight {
  background: linear-gradient(
    145deg,
    color-mix(in srgb, var(--md-sys-color-primary-container) 35%, var(--md-sys-color-surface-container-lowest)),
    var(--md-sys-color-surface-container-lowest)
  );
}

.card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.card-icon-wrap {
  width: 38px;
  height: 38px;
  border-radius: 11px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
}

.card-badge {
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  background: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface-variant);
}

.card-badge--live {
  background: var(--sys-status-success-bg);
  color: var(--sys-status-success-text);
}

.glass-card h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 650;
  color: var(--md-sys-color-on-surface);
}

.glass-card p {
  margin: 0;
  flex: 1;
  font-size: 13px;
  line-height: 1.6;
  color: var(--md-sys-color-on-surface-variant);
}

.card-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: var(--md-sys-color-primary);
}

/* 三大条线场景 */
.scenarios-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
  gap: 16px;
}

.scenario-card {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 22px;
  border-radius: 18px;
  background: var(--md-sys-color-surface-container-lowest);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.scenario-head {
  display: flex;
  align-items: center;
  gap: 10px;
}

.scenario-icon {
  width: 36px;
  height: 36px;
  border-radius: 10px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: var(--md-sys-color-secondary-container);
  color: var(--md-sys-color-on-secondary-container);
}

.scenario-tag {
  font-size: 12px;
  font-weight: 600;
  color: var(--md-sys-color-primary);
}

.scenario-card h3 {
  margin: 0;
  font-size: 17px;
  font-weight: 650;
  color: var(--md-sys-color-on-surface);
}

.scenario-card p {
  margin: 0;
  flex: 1;
  font-size: 13.5px;
  line-height: 1.6;
  color: var(--md-sys-color-on-surface-variant);
}

.scenario-btn {
  align-self: flex-start;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 14px;
  border-radius: 999px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: transparent;
  color: var(--md-sys-color-on-surface);
  font-size: 12.5px;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 0.16s ease, border-color 0.16s ease;
}

.scenario-btn:hover {
  background: var(--md-sys-color-surface-container);
  border-color: var(--md-sys-color-primary);
}

/* 安全防线 */
.security-band {
  padding: 26px;
  border-radius: 22px;
  background: var(--md-sys-color-surface-container-low);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.security-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 16px;
}

.security-card {
  display: flex;
  align-items: flex-start;
  gap: 14px;
  padding: 18px;
  border-radius: 16px;
  background: var(--md-sys-color-surface-container-lowest);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.security-icon {
  width: 40px;
  height: 40px;
  border-radius: 12px;
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: var(--sys-status-success-bg);
  color: var(--sys-status-success-text);
}

.security-card h3 {
  margin: 0 0 6px;
  font-size: 15px;
  font-weight: 650;
  color: var(--md-sys-color-on-surface);
}

.security-card p {
  margin: 0;
  font-size: 13px;
  line-height: 1.55;
  color: var(--md-sys-color-on-surface-variant);
}

/* 底部 CTA */
.closing-cta {
  padding: 22px 26px;
  border-radius: 20px;
  background: var(--md-sys-color-surface-container-lowest);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.closing-inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 16px;
}

.closing-copy {
  display: flex;
  align-items: center;
  gap: 14px;
}

.closing-icon {
  color: var(--md-sys-color-primary);
  flex-shrink: 0;
}

.closing-copy h3 {
  margin: 0 0 4px;
  font-size: 17px;
  font-weight: 650;
  color: var(--md-sys-color-on-surface);
}

.closing-copy p {
  margin: 0;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.closing-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

.cta-outline {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 10px 18px;
  border-radius: 999px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: transparent;
  color: var(--md-sys-color-on-surface);
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
}

.cta-outline:hover {
  background: var(--md-sys-color-surface-container);
}

@keyframes fadeSlideUp {
  from {
    opacity: 0;
    transform: translateY(12px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@media (max-width: 960px) {
  .hero-stage {
    padding: 26px 20px;
  }

  .hero-inner {
    grid-template-columns: 1fr;
    gap: 24px;
  }
}
</style>
