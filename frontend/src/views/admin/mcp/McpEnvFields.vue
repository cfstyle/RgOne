<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { MdButton, MdCard, MdInput, MdSelect } from '@/components/m3'
import { useToast } from '@/composables/useToast'
import { copyToClipboard } from '@/utils/clipboard'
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

const toast = useToast()
const itemsByKey = computed(() => new Map(props.items?.map(item => [item.key, item])))
const booleanOptions = [{ label: '开启', value: 'true' }, { label: '关闭', value: 'false' }]

const DEFAULT_DB_DATASOURCES_EXAMPLE = JSON.stringify(
  {
    biz_mysql: {
      type: 'mysql',
      host: '10.10.1.20',
      port: 3306,
      database: 'biz_mart',
      username: 'ai_readonly',
      password: 'CHANGE_ME',
      description: '业务明细库（只读）',
      allowed_tables: ['branch_kpi', 'loan_summary'],
      masked_columns: ['id_card', 'mobile'],
    },
    ods_postgres: {
      type: 'postgresql',
      host: '10.10.2.30',
      port: 5432,
      database: 'ods_ro',
      username: 'ai_readonly',
      password: 'CHANGE_ME',
      description: '数仓分析库（只读）',
    },
  },
  null,
  2,
)

const DB_TYPE_OPTIONS = [
  { label: 'MySQL', value: 'mysql' },
  { label: 'PostgreSQL', value: 'postgresql' },
  { label: 'GoldenDB', value: 'goldendb' },
  { label: 'GBase 8a', value: 'gbase8a' },
  { label: 'GBase 8c', value: 'gbase8c' },
  { label: 'SQLite', value: 'sqlite' },
]

interface DbSourceDraft {
  alias: string
  type: string
  host: string
  port: string
  database: string
  username: string
  password: string
  path: string
  description: string
  allowed_tables: string
  masked_columns: string
}

const jsonErrors = reactive<Record<string, string>>({})
const jsonSuccess = reactive<Record<string, string>>({})
const dbViewMode = ref<'json' | 'form'>('json')
const dbSources = ref<DbSourceDraft[]>([])

function isSecret(field: EnvFieldSchema): boolean {
  return field.secret || field.type === 'password' || itemsByKey.value.get(field.key)?.is_secret === true
}

function displayedValue(field: EnvFieldSchema): string {
  if (props.deleted?.has(field.key)) return isSecret(field) ? '' : field.default
  if (field.type === 'json') {
    return props.values[field.key] ?? (isSecret(field) ? '' : itemsByKey.value.get(field.key)?.value ?? field.default ?? '')
  }
  return props.values[field.key] ?? (isSecret(field) ? '' : itemsByKey.value.get(field.key)?.value ?? field.default)
}

function optionsFor(field: EnvFieldSchema) {
  return field.type === 'boolean' ? booleanOptions : field.options.map(value => ({ label: value, value }))
}

function getExampleTemplate(field: EnvFieldSchema): string {
  if (field.key === 'DB_DATASOURCES_JSON') return DEFAULT_DB_DATASOURCES_EXAMPLE
  if (field.placeholder?.trim()) {
    try {
      return JSON.stringify(JSON.parse(field.placeholder), null, 2)
    } catch {
      return field.placeholder
    }
  }
  return '{}'
}

function onJsonInput(key: string, value: string) {
  delete jsonErrors[key]
  delete jsonSuccess[key]
  emit('edit', key, value)
}

function fillJsonExample(field: EnvFieldSchema) {
  const current = displayedValue(field).trim()
  if (current && typeof window !== 'undefined' && !window.confirm('当前文本框已有内容，确定使用示例模板覆盖吗？')) {
    return
  }
  const example = getExampleTemplate(field)
  onJsonInput(field.key, example)
  jsonSuccess[field.key] = '已填充多数据源示例模板，请按实际连接信息修改后保存。'
  if (field.key === 'DB_DATASOURCES_JSON' && dbViewMode.value === 'form') {
    syncJsonToDbForm(example)
  }
}

async function copyJsonExample(field: EnvFieldSchema) {
  const ok = await copyToClipboard(getExampleTemplate(field))
  if (ok) toast.success('已复制示例 JSON 到剪贴板')
  else toast.error('复制失败，请手动填充模板后复制')
}

function formatAndValidateJson(field: EnvFieldSchema) {
  const raw = displayedValue(field).trim()
  delete jsonErrors[field.key]
  delete jsonSuccess[field.key]
  if (!raw) {
    jsonErrors[field.key] = '当前内容为空，请输入有效 JSON 或点击「填充示例模板」。'
    return
  }
  try {
    const parsed = JSON.parse(raw)
    const formatted = JSON.stringify(parsed, null, 2)
    emit('edit', field.key, formatted)
    jsonSuccess[field.key] = 'JSON 语法校验通过，已完成 2 空格缩进美化。'
  } catch (err: unknown) {
    jsonErrors[field.key] = `JSON 语法错误：${err instanceof Error ? err.message : '解析失败'}`
  }
}

function syncJsonToDbForm(raw: string): boolean {
  const trimmed = raw.trim()
  if (!trimmed) {
    dbSources.value = []
    return true
  }
  try {
    const parsed = JSON.parse(trimmed) as Record<string, Record<string, unknown>>
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
      jsonErrors.DB_DATASOURCES_JSON = '数据源配置必须为以别名为键的 JSON 对象。'
      return false
    }
    dbSources.value = Object.entries(parsed).map(([alias, cfg]) => ({
      alias,
      type: String(cfg?.type ?? 'mysql'),
      host: String(cfg?.host ?? ''),
      port: cfg?.port !== undefined ? String(cfg.port) : '',
      database: String(cfg?.database ?? ''),
      username: String(cfg?.username ?? ''),
      password: String(cfg?.password ?? ''),
      path: String(cfg?.path ?? ''),
      description: String(cfg?.description ?? ''),
      allowed_tables: Array.isArray(cfg?.allowed_tables) ? cfg.allowed_tables.join(', ') : '',
      masked_columns: Array.isArray(cfg?.masked_columns) ? cfg.masked_columns.join(', ') : '',
    }))
    delete jsonErrors.DB_DATASOURCES_JSON
    return true
  } catch (err: unknown) {
    jsonErrors.DB_DATASOURCES_JSON = `无法切换至表单视图，JSON 语法错误：${err instanceof Error ? err.message : '解析失败'}`
    return false
  }
}

function syncDbFormToJson() {
  const result: Record<string, Record<string, unknown>> = {}
  for (const item of dbSources.value) {
    const alias = item.alias.trim()
    if (!alias) continue
    const entry: Record<string, unknown> = { type: item.type || 'mysql' }
    if (entry.type === 'sqlite') {
      if (item.path.trim()) entry.path = item.path.trim()
    } else {
      if (item.host.trim()) entry.host = item.host.trim()
      if (item.port.trim()) {
        const portNum = Number(item.port.trim())
        entry.port = Number.isFinite(portNum) ? portNum : item.port.trim()
      }
      if (item.database.trim()) entry.database = item.database.trim()
      if (item.username.trim()) entry.username = item.username.trim()
      if (item.password) entry.password = item.password
    }
    if (item.description.trim()) entry.description = item.description.trim()
    const allowed = item.allowed_tables.split(/[,，]/).map(s => s.trim()).filter(Boolean)
    if (allowed.length) entry.allowed_tables = allowed
    const masked = item.masked_columns.split(/[,，]/).map(s => s.trim()).filter(Boolean)
    if (masked.length) entry.masked_columns = masked
    result[alias] = entry
  }
  onJsonInput('DB_DATASOURCES_JSON', JSON.stringify(result, null, 2))
}

function switchDbViewMode(field: EnvFieldSchema, mode: 'json' | 'form') {
  if (mode === dbViewMode.value) return
  if (mode === 'form') {
    if (!syncJsonToDbForm(displayedValue(field))) return
  } else {
    syncDbFormToJson()
  }
  dbViewMode.value = mode
}

function addDbSource() {
  const index = dbSources.value.length + 1
  dbSources.value.push({
    alias: `datasource_${index}`,
    type: 'mysql',
    host: '',
    port: '3306',
    database: '',
    username: '',
    password: '',
    path: '',
    description: '',
    allowed_tables: '',
    masked_columns: '',
  })
  syncDbFormToJson()
}

function removeDbSource(idx: number) {
  dbSources.value.splice(idx, 1)
  syncDbFormToJson()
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

        <template v-if="field.type === 'json'">
          <div class="env-json-toolbar">
            <div class="env-json-actions">
              <MdButton variant="tonal" :disabled="busy || deleted?.has(field.key)" @click="fillJsonExample(field)">
                填充示例模板
              </MdButton>
              <MdButton variant="text" :disabled="busy" @click="copyJsonExample(field)">
                复制示例
              </MdButton>
              <MdButton
                v-if="field.key !== 'DB_DATASOURCES_JSON' || dbViewMode === 'json'"
                variant="text"
                :disabled="busy || deleted?.has(field.key)"
                @click="formatAndValidateJson(field)"
              >
                格式化并校验
              </MdButton>
            </div>
            <div v-if="field.key === 'DB_DATASOURCES_JSON'" class="env-json-mode-switch">
              <MdButton
                :variant="dbViewMode === 'form' ? 'filled' : 'text'"
                :disabled="busy || deleted?.has(field.key)"
                @click="switchDbViewMode(field, 'form')"
              >
                表单视图
              </MdButton>
              <MdButton
                :variant="dbViewMode === 'json' ? 'filled' : 'text'"
                :disabled="busy || deleted?.has(field.key)"
                @click="switchDbViewMode(field, 'json')"
              >
                JSON 源码
              </MdButton>
            </div>
          </div>

          <div v-if="field.key === 'DB_DATASOURCES_JSON' && dbViewMode === 'form'" class="db-form-list">
            <p v-if="!dbSources.length" class="env-field-hint">
              尚未添加数据源。点击下方「+ 添加数据源」或上方「填充示例模板」。
            </p>
            <div v-for="(ds, idx) in dbSources" :key="idx" class="db-source-card">
              <div class="db-source-card__head">
                <strong>数据源 #{{ idx + 1 }}</strong>
                <MdButton variant="text" :disabled="busy" @click="removeDbSource(idx)">删除</MdButton>
              </div>
              <div class="db-source-grid">
                <MdInput v-model="ds.alias" placeholder="别名（如 biz_mysql）" :disabled="busy" @update:model-value="syncDbFormToJson" />
                <MdSelect v-model="ds.type" :options="DB_TYPE_OPTIONS" :disabled="busy" @update:model-value="syncDbFormToJson" />
                <template v-if="ds.type === 'sqlite'">
                  <MdInput v-model="ds.path" placeholder="SQLite 文件路径（如 /data/demo.db）" :disabled="busy" @update:model-value="syncDbFormToJson" />
                </template>
                <template v-else>
                  <MdInput v-model="ds.host" placeholder="主机 IP / 域名" :disabled="busy" @update:model-value="syncDbFormToJson" />
                  <MdInput v-model="ds.port" placeholder="端口（如 3306）" :disabled="busy" @update:model-value="syncDbFormToJson" />
                  <MdInput v-model="ds.database" placeholder="数据库名" :disabled="busy" @update:model-value="syncDbFormToJson" />
                  <MdInput v-model="ds.username" placeholder="只读账号" :disabled="busy" @update:model-value="syncDbFormToJson" />
                  <MdInput v-model="ds.password" type="password" placeholder="密码" :disabled="busy" @update:model-value="syncDbFormToJson" />
                </template>
                <MdInput v-model="ds.description" placeholder="业务说明（如 业务明细库）" :disabled="busy" @update:model-value="syncDbFormToJson" />
                <MdInput v-model="ds.allowed_tables" placeholder="允许表白名单（逗号分隔，可选）" :disabled="busy" @update:model-value="syncDbFormToJson" />
                <MdInput v-model="ds.masked_columns" placeholder="脱敏字段（逗号分隔，可选）" :disabled="busy" @update:model-value="syncDbFormToJson" />
              </div>
            </div>
            <div>
              <MdButton variant="outlined" :disabled="busy || deleted?.has(field.key)" @click="addDbSource">
                + 添加数据源
              </MdButton>
            </div>
          </div>

          <label v-else class="env-input">
            <span class="env-visually-hidden">{{ field.label }}</span>
            <textarea
              class="env-json-textarea"
              rows="8"
              :name="`mcp-env-${field.key}`"
              :value="displayedValue(field)"
              :placeholder="field.placeholder || '输入有效的 JSON'"
              :disabled="busy || deleted?.has(field.key)"
              @input="e => onJsonInput(field.key, (e.target as HTMLTextAreaElement).value)"
            ></textarea>
          </label>
          <p v-if="jsonErrors[field.key]" class="env-json-error" role="alert">{{ jsonErrors[field.key] }}</p>
          <p v-else-if="jsonSuccess[field.key]" class="env-json-ok" role="status">{{ jsonSuccess[field.key] }}</p>
        </template>

        <MdSelect
          v-else-if="!isSecret(field) && (field.type === 'select' || field.type === 'boolean')"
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
            :placeholder="field.placeholder || (isSecret(field) ? '输入新值' : '')"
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
.env-json-toolbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; }
.env-json-actions, .env-json-mode-switch { display: flex; flex-wrap: wrap; gap: 6px; }
.env-json-textarea {
  width: 100%;
  min-height: 150px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface);
  color: var(--md-sys-color-on-surface);
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
  line-height: 1.5;
  box-sizing: border-box;
  resize: vertical;
}
.env-json-error { color: var(--md-sys-color-error); font-size: 12px; margin: 0; }
.env-json-ok { color: #166534; font-size: 12px; margin: 0; }
.db-form-list { display: grid; gap: 10px; }
.db-source-card {
  display: grid;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--md-sys-color-outline-variant);
  background: var(--md-sys-color-surface);
}
.db-source-card__head { display: flex; align-items: center; justify-content: space-between; }
.db-source-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 8px; }
</style>
