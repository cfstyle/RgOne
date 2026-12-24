<script setup lang="ts">
import { computed } from 'vue'
import { BookOpen, Copy, MessageSquarePlus, Sparkles } from 'lucide-vue-next'
import { MdButton } from '@/components/m3'
import { useToast } from '@/composables/useToast'
import { copyToClipboard } from '@/utils/clipboard'
import { renderSafeMarkdown } from '@/utils/safeMarkdown'

const props = withDefaults(defineProps<{
  quickstartMarkdown?: string
  usageExamples?: string[]
  embed?: boolean
  serviceName?: string
}>(), {
  quickstartMarkdown: '',
  usageExamples: () => [],
  embed: false,
  serviceName: 'MCP 能力',
})

const toast = useToast()

// 从 QUICKSTART.md 中提取以 `> ` 开头的示例问法，并与 usageExamples 合并去重
const quickPrompts = computed<string[]>(() => {
  const seen = new Set<string>()
  const result: string[] = []

  const addPrompt = (raw: string) => {
    const clean = raw.trim()
    if (!clean || seen.has(clean)) return
    seen.add(clean)
    result.push(clean)
  }

  if (props.quickstartMarkdown) {
    const lines = props.quickstartMarkdown.split(/\r?\n/)
    for (const line of lines) {
      const m = line.match(/^\s*>\s+(.+)$/)
      if (m && m[1]) {
        addPrompt(m[1])
      }
    }
  }

  if (Array.isArray(props.usageExamples)) {
    for (const ex of props.usageExamples) {
      if (typeof ex === 'string') {
        addPrompt(ex)
      }
    }
  }

  return result
})

const renderedMarkdown = computed(() => {
  const md = (props.quickstartMarkdown || '').trim()
  return md ? renderSafeMarkdown(md) : ''
})

async function copyPrompt(prompt: string) {
  const ok = await copyToClipboard(prompt)
  if (ok) {
    toast.success('已复制示例问法')
  } else {
    toast.error('复制失败，请手动选中复制')
  }
}

function insertPromptToDsh(prompt: string) {
  try {
    window.parent.postMessage(
      {
        type: 'RGONE_INSERT_PROMPT',
        title: props.serviceName || 'MCP 快速上手',
        prompt,
      },
      '*'
    )
    toast.success('已填入对话输入框')
  } catch {
    toast.error('填入对话失败，请尝试复制后粘贴')
  }
}
</script>

<template>
  <div class="mcp-quickstart-guide">
    <section v-if="quickPrompts.length" class="quickstart-prompts-section">
      <div class="quickstart-section-head">
        <Sparkles :size="16" />
        <span>这样问 AI 就能用（点击复制{{ embed ? '或直接填入对话' : '' }}）</span>
      </div>
      <div class="quickstart-prompts-list">
        <div
          v-for="(prompt, idx) in quickPrompts"
          :key="idx"
          class="quickstart-prompt-card"
        >
          <p class="quickstart-prompt-text">{{ prompt }}</p>
          <div class="quickstart-prompt-actions">
            <MdButton
              variant="text"
              class="quickstart-action-btn"
              :aria-label="`复制示例问法 ${idx + 1}`"
              @click="copyPrompt(prompt)"
            >
              <Copy :size="13" />
              <span>复制</span>
            </MdButton>
            <MdButton
              v-if="embed"
              variant="tonal"
              class="quickstart-action-btn"
              :aria-label="`填入对话 ${idx + 1}`"
              @click="insertPromptToDsh(prompt)"
            >
              <MessageSquarePlus :size="13" />
              <span>填入对话</span>
            </MdButton>
          </div>
        </div>
      </div>
    </section>

    <section class="quickstart-doc-section">
      <div v-if="renderedMarkdown" class="quickstart-doc-body" v-html="renderedMarkdown" />
      <div v-else class="quickstart-doc-empty">
        <BookOpen :size="20" />
        <span>暂无该能力的图文快速上手教程，可直接参考上方示例问法或切换查看工具清单。</span>
      </div>
    </section>
  </div>
</template>

<style scoped>
.mcp-quickstart-guide {
  display: grid;
  gap: 16px;
}

.quickstart-prompts-section {
  display: grid;
  gap: 10px;
}

.quickstart-section-head {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 600;
  color: var(--md-sys-color-primary);
}

.quickstart-prompts-list {
  display: grid;
  gap: 8px;
}

.quickstart-prompt-card {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
  padding: 10px 12px;
  border-radius: var(--md-sys-shape-corner-medium);
  background-color: var(--md-sys-color-surface-container-low);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.quickstart-prompt-text {
  margin: 0;
  flex: 1 1 240px;
  font-size: 13px;
  line-height: 1.5;
  color: var(--md-sys-color-on-surface);
}

.quickstart-prompt-actions {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}

.quickstart-action-btn {
  height: 28px;
  padding: 0 10px;
  font-size: 12px;
  gap: 4px;
}

.quickstart-doc-section {
  border-radius: var(--md-sys-shape-corner-medium);
  background-color: var(--md-sys-color-surface-container-lowest, var(--md-sys-color-surface));
  border: 1px solid var(--md-sys-color-outline-variant);
  padding: 14px 16px;
}

.quickstart-doc-body {
  font-size: 13.5px;
  line-height: 1.7;
  color: var(--md-sys-color-on-surface);
}

.quickstart-doc-body :deep(.md-h1) {
  font-size: 17px;
  font-weight: 700;
  margin: 0 0 10px;
  color: var(--md-sys-color-on-surface);
}

.quickstart-doc-body :deep(.md-h2) {
  font-size: 14.5px;
  font-weight: 600;
  margin: 14px 0 6px;
  color: var(--md-sys-color-on-surface);
}

.quickstart-doc-body :deep(.md-h3) {
  font-size: 13.5px;
  font-weight: 600;
  margin: 10px 0 4px;
  color: var(--md-sys-color-on-surface);
}

.quickstart-doc-body :deep(.md-quote) {
  margin: 6px 0;
  padding: 6px 10px;
  border-left: 3px solid var(--md-sys-color-primary);
  background-color: var(--md-sys-color-surface-container-low);
  border-radius: 0 6px 6px 0;
  color: var(--md-sys-color-on-surface-variant);
}

.quickstart-doc-body :deep(.md-li) {
  margin: 4px 0 4px 18px;
  list-style: disc;
}

.quickstart-doc-body :deep(.md-inline-code) {
  padding: 1px 5px;
  border-radius: 4px;
  background-color: var(--md-sys-color-surface-container);
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
}

.quickstart-doc-body :deep(.md-p) {
  margin: 6px 0;
}

.quickstart-doc-empty {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 4px;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}
</style>
