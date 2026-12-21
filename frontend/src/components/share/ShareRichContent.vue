<script setup lang="ts">
import { computed } from 'vue'
import type { ShareChartItem } from '@/api/shares'
import { renderSafeMarkdown } from '@/utils/safeMarkdown'
import ShareChartCard from './ShareChartCard.vue'

const props = withDefaults(
  defineProps<{
    markdown?: string
    charts?: ShareChartItem[]
    compact?: boolean
    markdownClass?: string
  }>(),
  {
    markdown: '',
    charts: () => [],
    compact: false,
    markdownClass: '',
  }
)

type Segment =
  | { kind: 'md'; key: string; html: string }
  | { kind: 'chart'; key: string; chart: ShareChartItem }

const CHART_PLACEHOLDER_RE = /\[\[RGONE_CHART:([a-zA-Z0-9_-]+)\]\]/g

const layout = computed(() => {
  const chartList = Array.isArray(props.charts) ? props.charts : []
  const chartMap = new Map<string, ShareChartItem>()
  for (const item of chartList) {
    if (item?.id) chartMap.set(item.id, item)
  }

  const segments: Segment[] = []
  const renderedIds = new Set<string>()
  const parts = (props.markdown || '').split(CHART_PLACEHOLDER_RE)

  for (let i = 0; i < parts.length; i += 1) {
    const part = parts[i] ?? ''
    if (i % 2 === 0) {
      if (part.trim()) {
        const html = renderSafeMarkdown(part)
        if (html) {
          segments.push({ kind: 'md', key: `md-${i}`, html })
        }
      }
    } else {
      const chart = chartMap.get(part)
      if (chart && !renderedIds.has(chart.id)) {
        renderedIds.add(chart.id)
        segments.push({ kind: 'chart', key: `chart-${chart.id}-${i}`, chart })
      }
    }
  }

  const trailingCharts = chartList.filter(item => item && !renderedIds.has(item.id))
  return { segments, trailingCharts }
})
</script>

<template>
  <div v-if="layout.segments.length || layout.trailingCharts.length" class="share-doc-rich">
    <template v-for="seg in layout.segments" :key="seg.key">
      <div
        v-if="seg.kind === 'md'"
        :class="['share-doc-markdown', markdownClass]"
        v-html="seg.html"
      />
      <ShareChartCard v-else :chart="seg.chart" :compact="compact" />
    </template>

    <section v-if="layout.trailingCharts.length" class="share-doc-charts">
      <ShareChartCard
        v-for="chart in layout.trailingCharts"
        :key="chart.id"
        :chart="chart"
        :compact="compact"
      />
    </section>
  </div>
</template>

<style scoped>
.share-doc-rich :deep(.share-doc-markdown .md-h1),
.share-doc-rich :deep(.share-doc-markdown .md-h2) {
  margin-top: 28px;
  margin-bottom: 12px;
}

.share-doc-rich :deep(.share-doc-markdown .md-h3),
.share-doc-rich :deep(.share-doc-markdown .md-h4) {
  margin-top: 22px;
  margin-bottom: 8px;
}

.share-doc-rich :deep(.share-doc-markdown > :first-child) {
  margin-top: 0;
}

.share-doc-rich :deep(.share-doc-markdown .md-p) {
  margin: 12px 0;
  line-height: 1.75;
}

.share-doc-rich :deep(.share-doc-markdown .md-table-wrap) {
  margin: 20px 0 28px;
}

.share-doc-rich :deep(.share-doc-markdown .md-table th),
.share-doc-rich :deep(.share-doc-markdown .md-table td) {
  font-variant-numeric: tabular-nums;
}

.share-doc-rich :deep(.share-doc-markdown .md-table th) {
  white-space: nowrap;
}
</style>
