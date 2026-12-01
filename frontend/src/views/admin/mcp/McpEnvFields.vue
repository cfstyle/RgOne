<script setup lang="ts">
import { computed } from 'vue'
import { MdButton, MdCard, MdInput, MdSelect } from '@/components/m3'
import type { EnvFieldSchema, ServiceEnvItemView } from '@/types/mcp'

const props = defineProps<{
  fields: EnvFieldSchema[]
  values: Record<string, string>
  items?: ServiceEnvItemView[]
  deleted?: ReadonlySet<string>
  busy?: boolean
}>()
const emit = defineEmits<{
  edit: [key: string, value: string]
  reset: [key: string]
}>()

const itemsByKey = computed(() => new Map(props.items?.map(item => [item.key, item])))
const booleanOptions = [{ label: '开启', value: 'true' }, { label: '关闭', value: 'false' }]

function isSecret(field: EnvFieldSchema): boolean {
  return field.secret || field.type === 'password' || itemsByKey.value.get(field.key)?.is_secret === true
}

function displayedValue(field: EnvFieldSchema): string {
  if (props.deleted?.has(field.key)) return isSecret(field) ? '' : field.default
  return props.values[field.key] ?? (isSecret(field) ? '' : itemsByKey.value.get(field.key)?.value ?? field.default)
}

function optionsFor(field: EnvFieldSchema) {
  return field.type === 'boolean' ? booleanOptions : field.options.map(value => ({ label: value, value }))
}
</script>

<template>
  <div class="env-fields">
    <MdCard v-for="field in fields" :key="field.key" variant="filled">
      <div class="env-field">
        <div class="env-field-header">
          <strong :id="`env-label-${field.key}`">{{ field.label }}<span v-if="field.required">（必填）</span></strong>
          <code>{{ field.key }}</code>
        </div>
        <p v-if="field.description" class="env-field-hint">{{ field.description }}</p>
        <p v-if="isSecret(field) && itemsByKey.get(field.key)?.has_value && !deleted?.has(field.key)" class="env-field-hint">
          已加密保存 {{ itemsByKey.get(field.key)?.masked_value }}，留空沿用当前值。
        </p>
        <MdSelect
          v-if="!isSecret(field) && (field.type === 'select' || field.type === 'boolean')"
          :model-value="displayedValue(field)"
          :options="optionsFor(field)"
          :placeholder="field.placeholder || '请选择'"
          :aria-labelledby="`env-label-${field.key}`"
          :disabled="busy || deleted?.has(field.key)"
          @update:model-value="value => emit('edit', field.key, String(value))"
        />
        <label v-else class="env-input">
          <span class="env-visually-hidden">{{ field.label }}</span>
          <MdInput
            :type="isSecret(field) ? 'password' : field.type === 'number' ? 'number' : 'text'"
            :autocomplete="isSecret(field) ? 'new-password' : 'off'"
            :name="`mcp-env-${field.key}`"
            :model-value="displayedValue(field)"
            :placeholder="field.placeholder || (isSecret(field) ? '输入新值' : field.type === 'json' ? '输入有效的 JSON' : '')"
            :disabled="busy || deleted?.has(field.key)"
            @update:model-value="value => emit('edit', field.key, value)"
          />
        </label>
        <div v-if="itemsByKey.get(field.key)?.has_value" class="env-field-reset">
          <span v-if="deleted?.has(field.key)" class="env-field-hint">保存后移除此配置</span>
          <MdButton variant="text" :disabled="busy" @click="emit('reset', field.key)">
            {{ deleted?.has(field.key) ? '撤销移除' : '移除已保存值' }}
          </MdButton>
        </div>
      </div>
    </MdCard>
  </div>
</template>

<style scoped>
.env-fields, .env-field { display: grid; gap: 8px; min-width: 0; }
.env-field-header, .env-field-reset { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px 12px; }
.env-field-reset { justify-content: end; }
.env-field-header code, .env-field-hint { color: var(--md-sys-color-on-surface-variant); overflow-wrap: anywhere; }
.env-input { display: block; }
.env-visually-hidden { position: absolute; inline-size: 1px; block-size: 1px; overflow: hidden; clip-path: inset(50%); }
</style>
