<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import QRCode from 'qrcode'
import { Check, Copy } from 'lucide-vue-next'
import { AdaptiveModal, MdButton, useToast } from '@/components/m3'
import { copyToClipboard } from '@/utils/clipboard'

const props = defineProps<{
  modelValue: boolean
  url: string
  title?: string
}>()

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
}>()

const toast = useToast()
const canvasRef = ref<HTMLCanvasElement | null>(null)
const renderError = ref('')
const copied = ref(false)

async function renderQr() {
  if (!props.modelValue || !props.url) return
  renderError.value = ''
  await nextTick()
  if (!canvasRef.value) return
  try {
    await QRCode.toCanvas(canvasRef.value, props.url, {
      width: 220,
      margin: 2,
      errorCorrectionLevel: 'M',
      color: {
        dark: '#0f172a',
        light: '#ffffff',
      },
    })
  } catch {
    renderError.value = '二维码生成失败，请直接复制下方链接'
  }
}

async function handleCopy() {
  if (!props.url) return
  const ok = await copyToClipboard(props.url)
  if (ok) {
    copied.value = true
    toast.success('分享链接已复制')
    setTimeout(() => {
      copied.value = false
    }, 2000)
  } else {
    toast.error('复制失败，请手动选中链接复制')
  }
}

watch(
  () => [props.modelValue, props.url] as const,
  ([open]) => {
    copied.value = false
    if (open) {
      void renderQr()
    }
  },
  { immediate: true }
)
</script>

<template>
  <AdaptiveModal
    :model-value="modelValue"
    title="扫码分享"
    :description="title || '离线生成二维码，扫码直达分析成果'"
    max-width="400px"
    @update:model-value="val => emit('update:modelValue', val)"
  >
    <div class="qr-modal-body">
      <div class="qr-box">
        <p v-if="renderError" class="qr-err">{{ renderError }}</p>
        <canvas v-else ref="canvasRef" class="qr-canvas" />
      </div>
      <p class="qr-hint">请使用企业微信扫码查看并转发</p>
      <div class="qr-url-box">{{ url }}</div>
    </div>

    <template #actions>
      <MdButton variant="text" @click="emit('update:modelValue', false)">关闭</MdButton>
      <MdButton :disabled="!url" @click="handleCopy">
        <Check v-if="copied" :size="15" />
        <Copy v-else :size="15" />
        <span>{{ copied ? '已复制' : '复制链接' }}</span>
      </MdButton>
    </template>
  </AdaptiveModal>
</template>

<style scoped>
.qr-modal-body {
  display: grid;
  justify-items: center;
  gap: 12px;
  padding: 4px 0;
}

.qr-box {
  padding: 14px;
  border-radius: 16px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: #ffffff;
  display: flex;
  align-items: center;
  justify-content: center;
}

.qr-canvas {
  display: block;
  width: 220px;
  height: 220px;
}

.qr-err {
  margin: 0;
  padding: 24px 12px;
  font-size: 13px;
  color: var(--md-sys-color-error);
  text-align: center;
}

.qr-hint {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.qr-url-box {
  width: 100%;
  padding: 8px 10px;
  border-radius: 10px;
  background: var(--md-sys-color-surface-container-low);
  border: 1px solid var(--md-sys-color-outline-variant);
  font-family: "Cascadia Mono", ui-monospace, monospace;
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
  word-break: break-all;
  text-align: center;
}
</style>
