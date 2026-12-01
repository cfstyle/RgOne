<script setup lang="ts">
import { ref } from 'vue'
import { BarChart3, LayoutGrid } from 'lucide-vue-next'
import WorkbenchTiles from './WorkbenchTiles.vue'
import WorkbenchMcp from './WorkbenchMcp.vue'
import WorkbenchUsage from './WorkbenchUsage.vue'
import WorkbenchMcpUsage from './WorkbenchMcpUsage.vue'

defineProps<{ embed?: boolean }>()

const activeTab = ref<'quick' | 'usage'>('quick')
</script>

<template>
  <div :class="['workbench', { 'workbench--compact': embed }]">
    <nav class="workbench-tabs" aria-label="工作台视图切换">
      <button
        type="button"
        class="workbench-tab md-state-layer"
        :class="{ 'is-active': activeTab === 'quick' }"
        @click="activeTab = 'quick'"
      >
        <LayoutGrid :size="15" />
        <span>快捷工作台</span>
      </button>
      <button
        type="button"
        class="workbench-tab md-state-layer"
        :class="{ 'is-active': activeTab === 'usage' }"
        @click="activeTab = 'usage'"
      >
        <BarChart3 :size="15" />
        <span>我的用量</span>
      </button>
    </nav>

    <div v-if="activeTab === 'quick'" class="workbench-pane">
      <WorkbenchTiles :embed="embed" />
      <WorkbenchMcp :embed="embed" />
    </div>

    <div v-else class="workbench-pane">
      <WorkbenchUsage :embed="embed" />
      <WorkbenchMcpUsage :embed="embed" />
    </div>
  </div>
</template>

<style scoped>
.workbench {
  display: grid;
  gap: 20px;
  min-width: 0;
}

.workbench--compact {
  gap: 14px;
}

.workbench-tabs {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  width: fit-content;
  padding: 4px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container-low);
  border: 1px solid var(--md-sys-color-outline-variant);
}

.workbench-tab {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 7px 16px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 13px;
  font-weight: 500;
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
  transition: background-color 0.2s, color 0.2s;
}

.workbench-tab.is-active {
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
  font-weight: 600;
}

.workbench-pane {
  display: grid;
  gap: 24px;
  min-width: 0;
}

.workbench--compact .workbench-pane {
  gap: 18px;
}
</style>
