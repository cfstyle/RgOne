<script setup lang="ts">
import { computed, onScopeDispose, ref, watch } from 'vue'
import {
  AlertTriangle,
  CheckCircle2,
  Code2,
  History,
  Plus,
  RefreshCw,
  RotateCcw,
  Save,
  ShieldAlert,
  Trash2,
  X,
  XCircle,
} from 'lucide-vue-next'
import AdaptiveModal from '@/components/m3/AdaptiveModal.vue'
import MdButton from '@/components/m3/MdButton.vue'
import MdCard from '@/components/m3/MdCard.vue'
import MdInput from '@/components/m3/MdInput.vue'
import MdSwitch from '@/components/m3/MdSwitch.vue'
import {
  getMcpErrorMessage,
  listServiceAdminAclBackups,
  rollbackServiceAdminAcl,
  saveServiceAdminAcl,
  validateServiceAdminAcl,
} from '@/api/mcp'
import { useToast } from '@/composables/useToast'
import type {
  DaasBizAclBackupItem,
  DaasBizAclValidateResponse,
  DaasBizBusinessAcl,
  DaasBizTableGrant,
} from '@/types/mcp'

const props = defineProps<{
  serviceId: string
  initialAcl: DaasBizBusinessAcl | null
  aclMtime?: number | null
}>()

const emit = defineEmits<{
  saved: [updatedAcl: DaasBizBusinessAcl, newMtime: number | null]
}>()

const toast = useToast()

function cloneEmptyAcl(): DaasBizBusinessAcl {
  return {
    schema_version: '1.0.0',
    self_fallback_to_org_when_no_work_col: false,
    allowed_datasources: ['daas'],
    scope_rules: {
      bank: { users: [], dept_codes: [], role_keywords: [], exclude_role_keywords: [] },
      org: { users: [], dept_codes: [], role_keywords: [], exclude_role_keywords: [] },
      self: { users: [], dept_codes: [], role_keywords: [], exclude_role_keywords: [] },
    },
    table_groups: {},
    table_grants: [],
    default_public_tables: [],
  }
}

function normalizeAclDraft(src: DaasBizBusinessAcl | null): DaasBizBusinessAcl {
  if (!src) return cloneEmptyAcl()
  const copy = JSON.parse(JSON.stringify(src)) as DaasBizBusinessAcl
  copy.schema_version = copy.schema_version || '1.0.0'
  copy.self_fallback_to_org_when_no_work_col = Boolean(copy.self_fallback_to_org_when_no_work_col)
  copy.allowed_datasources = Array.isArray(copy.allowed_datasources) ? copy.allowed_datasources : []
  copy.default_public_tables = Array.isArray(copy.default_public_tables) ? copy.default_public_tables : []
  copy.table_groups = copy.table_groups && typeof copy.table_groups === 'object' ? copy.table_groups : {}
  copy.table_grants = Array.isArray(copy.table_grants)
    ? copy.table_grants.map((g) => ({
        groups: Array.isArray(g.groups) ? g.groups : [],
        tables: Array.isArray(g.tables) ? g.tables : [],
        users: Array.isArray(g.users) ? g.users : [],
        dept_codes: Array.isArray(g.dept_codes) ? g.dept_codes : [],
        role_keywords: Array.isArray(g.role_keywords) ? g.role_keywords : [],
        min_seclevel: Number.isFinite(g.min_seclevel) ? g.min_seclevel : 0,
      }))
    : []
  copy.scope_rules = {
    bank: {
      users: Array.isArray(copy.scope_rules?.bank?.users) ? copy.scope_rules.bank.users : [],
      dept_codes: Array.isArray(copy.scope_rules?.bank?.dept_codes) ? copy.scope_rules.bank.dept_codes : [],
      role_keywords: [],
      exclude_role_keywords: [],
    },
    org: {
      users: Array.isArray(copy.scope_rules?.org?.users) ? copy.scope_rules.org.users : [],
      dept_codes: Array.isArray(copy.scope_rules?.org?.dept_codes) ? copy.scope_rules.org.dept_codes : [],
      role_keywords: Array.isArray(copy.scope_rules?.org?.role_keywords) ? copy.scope_rules.org.role_keywords : [],
      exclude_role_keywords: Array.isArray(copy.scope_rules?.org?.exclude_role_keywords)
        ? copy.scope_rules.org.exclude_role_keywords
        : [],
    },
    self: {
      users: Array.isArray(copy.scope_rules?.self?.users) ? copy.scope_rules.self.users : [],
      dept_codes: Array.isArray(copy.scope_rules?.self?.dept_codes) ? copy.scope_rules.self.dept_codes : [],
      role_keywords: Array.isArray(copy.scope_rules?.self?.role_keywords) ? copy.scope_rules.self.role_keywords : [],
      exclude_role_keywords: [],
    },
  }
  return copy
}

/** 转为提交给后端的载荷（剥离 bank.role_keywords 空数组以免触发无谓噪音） */
function toPayloadAcl(draft: DaasBizBusinessAcl): DaasBizBusinessAcl {
  const out = JSON.parse(JSON.stringify(draft)) as DaasBizBusinessAcl
  const bankObj: Record<string, unknown> = {
    users: out.scope_rules.bank.users,
    dept_codes: out.scope_rules.bank.dept_codes,
  }
  if (out.scope_rules.bank.role_keywords?.length) {
    bankObj.role_keywords = out.scope_rules.bank.role_keywords
  }
  return {
    ...out,
    scope_rules: {
      bank: bankObj as unknown as DaasBizBusinessAcl['scope_rules']['bank'],
      org: {
        users: out.scope_rules.org.users,
        dept_codes: out.scope_rules.org.dept_codes,
        role_keywords: out.scope_rules.org.role_keywords,
        exclude_role_keywords: out.scope_rules.org.exclude_role_keywords,
      },
      self: {
        users: out.scope_rules.self.users,
        dept_codes: out.scope_rules.self.dept_codes,
        role_keywords: out.scope_rules.self.role_keywords,
        exclude_role_keywords: [],
      },
    },
  }
}

const editMode = ref<'form' | 'json'>('form')
const draftAcl = ref<DaasBizBusinessAcl>(normalizeAclDraft(props.initialAcl))
const baselineJson = ref(JSON.stringify(toPayloadAcl(draftAcl.value), null, 2))
const rawJsonText = ref(baselineJson.value)
const rawJsonError = ref('')

// 标签输入临时值
const newDatasourceInput = ref('')
const newGroupNameInput = ref('')
const newGroupPatternsInput = ref('')

// 校验 / 保存 / 备份 / 回滚状态
const validating = ref(false)
const validationResult = ref<DaasBizAclValidateResponse | null>(null)
const validateError = ref('')
const saving = ref(false)
const saveComment = ref('')

const backups = ref<DaasBizAclBackupItem[]>([])
const backupsLoading = ref(false)
const backupsError = ref('')
const rollbackTarget = ref<DaasBizAclBackupItem | null>(null)
const rollbackComment = ref('')
const rollingBack = ref(false)

let validateController: AbortController | null = null
let saveController: AbortController | null = null
let backupsController: AbortController | null = null
let rollbackController: AbortController | null = null

const isDirty = computed(() => {
  if (editMode.value === 'json') {
    return rawJsonText.value.trim() !== baselineJson.value.trim()
  }
  return JSON.stringify(toPayloadAcl(draftAcl.value), null, 2) !== baselineJson.value
})

const groupNames = computed(() => Object.keys(draftAcl.value.table_groups))

function formatMtime(ts?: number | null): string {
  if (!ts || !Number.isFinite(ts)) return '未知'
  return new Date(ts * 1000).toLocaleString('zh-CN', { hour12: false })
}

function formatSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 1024) return `${bytes} B`
  return `${(bytes / 1024).toFixed(1)} KB`
}

function splitTokens(raw: string): string[] {
  return Array.from(
    new Set(
      raw
        .split(/[\n,，]+/)
        .map((s) => s.trim())
        .filter(Boolean)
    )
  )
}

function joinTokens(list?: string[]): string {
  return Array.isArray(list) ? list.join(', ') : ''
}

function joinLines(list?: string[]): string {
  return Array.isArray(list) ? list.join('\n') : ''
}

function clearValidation() {
  validationResult.value = null
  validateError.value = ''
}

function resetDraft() {
  draftAcl.value = normalizeAclDraft(props.initialAcl)
  baselineJson.value = JSON.stringify(toPayloadAcl(draftAcl.value), null, 2)
  rawJsonText.value = baselineJson.value
  rawJsonError.value = ''
  clearValidation()
}

function switchMode(mode: 'form' | 'json') {
  if (mode === editMode.value) return
  if (mode === 'json') {
    rawJsonText.value = JSON.stringify(toPayloadAcl(draftAcl.value), null, 2)
    rawJsonError.value = ''
    editMode.value = 'json'
    return
  }
  // 从 JSON 切回表单前必须先解析成功
  try {
    const parsed = JSON.parse(rawJsonText.value) as DaasBizBusinessAcl
    draftAcl.value = normalizeAclDraft(parsed)
    rawJsonError.value = ''
    editMode.value = 'form'
  } catch (err: unknown) {
    rawJsonError.value = `JSON 解析失败，无法切回表单模式：${err instanceof Error ? err.message : '格式错误'}`
  }
}

function buildCurrentPayload(): DaasBizBusinessAcl | null {
  if (editMode.value === 'json') {
    try {
      const parsed = JSON.parse(rawJsonText.value) as DaasBizBusinessAcl
      rawJsonError.value = ''
      return parsed
    } catch (err: unknown) {
      rawJsonError.value = `JSON 语法错误：${err instanceof Error ? err.message : '解析失败'}`
      return null
    }
  }
  return toPayloadAcl(draftAcl.value)
}

function addDatasource() {
  const val = newDatasourceInput.value.trim().toLowerCase()
  if (!val) return
  if (!draftAcl.value.allowed_datasources.includes(val)) {
    draftAcl.value.allowed_datasources.push(val)
    clearValidation()
  }
  newDatasourceInput.value = ''
}

function removeDatasource(ds: string) {
  draftAcl.value.allowed_datasources = draftAcl.value.allowed_datasources.filter((x) => x !== ds)
  clearValidation()
}

function updateBankField(field: 'users' | 'dept_codes', val: string) {
  draftAcl.value.scope_rules.bank[field] = splitTokens(val)
  clearValidation()
}

function updateOrgField(
  field: 'users' | 'dept_codes' | 'role_keywords' | 'exclude_role_keywords',
  val: string
) {
  draftAcl.value.scope_rules.org[field] = splitTokens(val)
  clearValidation()
}

function updateSelfField(field: 'users' | 'dept_codes' | 'role_keywords', val: string) {
  draftAcl.value.scope_rules.self[field] = splitTokens(val)
  clearValidation()
}

function updatePublicTables(val: string) {
  draftAcl.value.default_public_tables = splitTokens(val)
  clearValidation()
}

function addTableGroup() {
  const gname = newGroupNameInput.value.trim()
  if (!gname) {
    toast.warning('请输入分组名称')
    return
  }
  if (draftAcl.value.table_groups[gname]) {
    toast.warning(`分组 "${gname}" 已存在`)
    return
  }
  draftAcl.value.table_groups[gname] = splitTokens(newGroupPatternsInput.value)
  newGroupNameInput.value = ''
  newGroupPatternsInput.value = ''
  clearValidation()
}

function removeTableGroup(gname: string) {
  delete draftAcl.value.table_groups[gname]
  clearValidation()
}

function updateGroupPatterns(gname: string, val: string) {
  draftAcl.value.table_groups[gname] = splitTokens(val)
  clearValidation()
}

function addGrant() {
  const grant: DaasBizTableGrant = {
    groups: [],
    tables: [],
    users: [],
    dept_codes: [],
    role_keywords: [],
    min_seclevel: 0,
  }
  draftAcl.value.table_grants.push(grant)
  clearValidation()
}

function removeGrant(idx: number) {
  draftAcl.value.table_grants.splice(idx, 1)
  clearValidation()
}

function toggleGrantGroup(idx: number, gname: string) {
  const grant = draftAcl.value.table_grants[idx]
  if (!grant) return
  if (grant.groups.includes(gname)) {
    grant.groups = grant.groups.filter((g) => g !== gname)
  } else {
    grant.groups = [...grant.groups, gname]
  }
  clearValidation()
}

function updateGrantList(
  idx: number,
  field: 'tables' | 'users' | 'dept_codes' | 'role_keywords',
  val: string
) {
  const grant = draftAcl.value.table_grants[idx]
  if (!grant) return
  grant[field] = splitTokens(val)
  clearValidation()
}

function updateGrantMinSeclevel(idx: number, val: string) {
  const grant = draftAcl.value.table_grants[idx]
  if (!grant) return
  const num = Number.parseInt(val, 10)
  grant.min_seclevel = Number.isFinite(num) ? num : 0
  clearValidation()
}

function diffLineClass(line: string): string {
  if (line.startsWith('+++') || line.startsWith('---') || line.startsWith('@@')) return 'diff-meta'
  if (line.startsWith('+')) return 'diff-add'
  if (line.startsWith('-')) return 'diff-del'
  return ''
}

async function handleValidate() {
  const payload = buildCurrentPayload()
  if (!payload) return

  validateController?.abort()
  validateController = new AbortController()
  const signal = validateController.signal

  validating.value = true
  validateError.value = ''
  try {
    const res = await validateServiceAdminAcl(props.serviceId, payload, signal)
    if (signal.aborted) return
    validationResult.value = res
    if (res.valid) {
      toast.success(
        res.has_changes
          ? `校验通过：新增 ${res.diff_summary.added} 行 / 删除 ${res.diff_summary.removed} 行`
          : '校验通过：与当前生效版本无差异'
      )
    }
  } catch (err: unknown) {
    if (signal.aborted || (err instanceof DOMException && err.name === 'AbortError')) return
    validateError.value = getMcpErrorMessage(err, '预校验失败')
  } finally {
    if (!signal.aborted) validating.value = false
  }
}

async function handleSave() {
  const payload = buildCurrentPayload()
  if (!payload) return
  if (!validationResult.value?.valid) {
    await handleValidate()
    return
  }

  saveController?.abort()
  saveController = new AbortController()
  const signal = saveController.signal

  saving.value = true
  try {
    const res = await saveServiceAdminAcl(
      props.serviceId,
      {
        business_acl: payload,
        comment: saveComment.value.trim(),
      },
      signal
    )
    if (signal.aborted) return
    draftAcl.value = normalizeAclDraft(res.business_acl)
    baselineJson.value = JSON.stringify(toPayloadAcl(draftAcl.value), null, 2)
    rawJsonText.value = baselineJson.value
    saveComment.value = ''
    validationResult.value = null
    emit('saved', res.business_acl, res.acl_mtime)
    void loadBackups()
  } catch (err: unknown) {
    if (signal.aborted || (err instanceof DOMException && err.name === 'AbortError')) return
    validateError.value = getMcpErrorMessage(err, '保存策略失败')
  } finally {
    if (!signal.aborted) saving.value = false
  }
}

async function loadBackups() {
  if (!props.serviceId) return
  backupsController?.abort()
  backupsController = new AbortController()
  const signal = backupsController.signal

  backupsLoading.value = true
  backupsError.value = ''
  try {
    const res = await listServiceAdminAclBackups(props.serviceId, signal)
    if (signal.aborted) return
    backups.value = Array.isArray(res.backups) ? res.backups : []
  } catch (err: unknown) {
    if (signal.aborted || (err instanceof DOMException && err.name === 'AbortError')) return
    backupsError.value = getMcpErrorMessage(err, '加载历史备份失败')
  } finally {
    if (!signal.aborted) backupsLoading.value = false
  }
}

function openRollbackConfirm(item: DaasBizAclBackupItem) {
  rollbackTarget.value = item
  rollbackComment.value = ''
}

async function confirmRollback() {
  const target = rollbackTarget.value
  if (!target) return

  rollbackController?.abort()
  rollbackController = new AbortController()
  const signal = rollbackController.signal

  rollingBack.value = true
  try {
    const res = await rollbackServiceAdminAcl(
      props.serviceId,
      {
        backup_id: target.backup_id,
        comment: rollbackComment.value.trim() || `回滚至 ${target.backup_id}`,
      },
      signal
    )
    if (signal.aborted) return
    draftAcl.value = normalizeAclDraft(res.business_acl)
    baselineJson.value = JSON.stringify(toPayloadAcl(draftAcl.value), null, 2)
    rawJsonText.value = baselineJson.value
    validationResult.value = null
    rollbackTarget.value = null
    toast.success(`已回滚至 ${target.backup_id}（原线上版本已备份为 ${res.pre_rollback_backup_id}）`)
    emit('saved', res.business_acl, res.acl_mtime)
    void loadBackups()
  } catch (err: unknown) {
    if (signal.aborted || (err instanceof DOMException && err.name === 'AbortError')) return
    toast.error(getMcpErrorMessage(err, '回滚失败'))
  } finally {
    if (!signal.aborted) rollingBack.value = false
  }
}

watch(
  () => props.initialAcl,
  (nextAcl) => {
    if (!isDirty.value) {
      draftAcl.value = normalizeAclDraft(nextAcl)
      baselineJson.value = JSON.stringify(toPayloadAcl(draftAcl.value), null, 2)
      rawJsonText.value = baselineJson.value
    }
  }
)

watch(
  () => props.serviceId,
  () => {
    resetDraft()
    void loadBackups()
  },
  { immediate: true }
)

onScopeDispose(() => {
  validateController?.abort()
  saveController?.abort()
  backupsController?.abort()
  rollbackController?.abort()
})
</script>

<template>
  <div class="acl-editor">
    <!-- 顶部状态与操作栏 -->
    <MdCard variant="outlined">
      <div class="editor-toolbar">
        <div class="toolbar-status">
          <span :class="['state-pill', isDirty ? 'is-dirty' : 'is-clean']">
            {{ isDirty ? '有未保存修改' : '未修改' }}
          </span>
          <span class="meta-text">上次生效：{{ formatMtime(aclMtime) }}</span>
        </div>

        <div class="toolbar-actions">
          <div class="mode-toggle">
            <button
              type="button"
              :class="['mode-chip', { 'is-active': editMode === 'form' }]"
              @click="switchMode('form')"
            >
              表单模式
            </button>
            <button
              type="button"
              :class="['mode-chip', { 'is-active': editMode === 'json' }]"
              @click="switchMode('json')"
            >
              <Code2 :size="13" />
              <span>JSON 模式</span>
            </button>
          </div>
          <MdButton variant="text" :disabled="validating || saving" @click="resetDraft">
            <RefreshCw :size="14" />
            <span>重置草稿</span>
          </MdButton>
          <MdButton variant="tonal" :disabled="validating || saving" @click="handleValidate">
            <CheckCircle2 :size="14" />
            <span>{{ validating ? '校验中...' : '校验并预览 Diff' }}</span>
          </MdButton>
        </div>
      </div>

      <div v-if="rawJsonError" class="banner is-error" role="alert">
        <XCircle :size="15" />
        <span>{{ rawJsonError }}</span>
      </div>
    </MdCard>

    <!-- 校验与 Diff 预览面板 -->
    <MdCard v-if="validateError || validationResult" variant="elevated">
      <div class="section-head">
        <div class="section-title">
          <ShieldAlert :size="16" />
          <span>预校验与变更 Diff 预览</span>
        </div>
        <span
          v-if="validationResult"
          :class="['state-pill', validationResult.valid ? 'is-ok' : 'is-err']"
        >
          <template v-if="validationResult.valid">
            +{{ validationResult.diff_summary.added }} / -{{ validationResult.diff_summary.removed }}
          </template>
          <template v-else>校验未通过</template>
        </span>
      </div>

      <div v-if="validateError" class="banner is-error" role="alert">
        <XCircle :size="15" />
        <span>{{ validateError }}</span>
      </div>
      <div v-else-if="validationResult && !validationResult.valid" class="banner is-error" role="alert">
        <XCircle :size="15" />
        <span>{{ validationResult.error || '策略校验失败' }}</span>
      </div>
      <template v-else-if="validationResult && validationResult.valid">
        <div v-if="!validationResult.has_changes" class="muted-note">
          草稿内容与当前线上生效版本完全一致，无需写入。
        </div>
        <template v-else>
          <pre class="diff-box"><template v-for="(line, i) in validationResult.diff_lines" :key="i"><span :class="['diff-line', diffLineClass(line)]">{{ line }}
</span></template></pre>

          <div class="commit-row">
            <div class="commit-input">
              <MdInput
                v-model="saveComment"
                placeholder="变更说明（可选，例如：新增风控部全行查询权限）"
              />
            </div>
            <MdButton variant="filled" :disabled="saving" @click="handleSave">
              <Save :size="14" />
              <span>{{ saving ? '写入中...' : '确认写入并热生效' }}</span>
            </MdButton>
          </div>
        </template>
      </template>
    </MdCard>

    <!-- 表单模式 -->
    <template v-if="editMode === 'form'">
      <!-- 基础与数据源配置 -->
      <MdCard variant="elevated">
        <div class="section-head">
          <span class="section-title">基础与数据源配置</span>
        </div>

        <div class="form-stack">
          <div class="form-item">
            <label class="form-label">允许的数据源（<code class="mono">allowed_datasources</code>）</label>
            <div class="chip-editor">
              <span v-for="ds in draftAcl.allowed_datasources" :key="ds" class="tag-chip mono">
                <span>{{ ds }}</span>
                <button type="button" class="chip-del" aria-label="移除数据源" @click="removeDatasource(ds)">
                  <X :size="12" />
                </button>
              </span>
              <div class="inline-add">
                <MdInput
                  v-model="newDatasourceInput"
                  placeholder="输入数据源回车或点添加"
                  @keydown.enter.prevent="addDatasource"
                />
                <MdButton variant="tonal" @click="addDatasource">
                  <Plus :size="14" />
                  <span>添加</span>
                </MdButton>
              </div>
            </div>
          </div>

          <div class="switch-row">
            <div>
              <div class="form-label">无工号列时回退为机构级（<code class="mono">self_fallback_to_org_when_no_work_col</code>）</div>
              <div class="meta-text">开启后，若 <code class="mono">self</code> 档员工查询的表未配置 <code class="mono">work_col</code>，则自动退回按本机构过滤。</div>
            </div>
            <MdSwitch
              v-model="draftAcl.self_fallback_to_org_when_no_work_col"
              @update:model-value="clearValidation"
            />
          </div>

          <div class="form-item">
            <label class="form-label">默认公开表（<code class="mono">default_public_tables</code>，每行一条表名或正则）</label>
            <textarea
              :value="joinLines(draftAcl.default_public_tables)"
              rows="2"
              class="form-textarea mono"
              placeholder="例如：dim.branch_info"
              @input="clearValidation"
              @change="updatePublicTables(($event.target as HTMLTextAreaElement).value)"
            ></textarea>
          </div>
        </div>
      </MdCard>

      <!-- 三档数据范围规则 -->
      <MdCard variant="elevated">
        <div class="section-head">
          <span class="section-title">三档数据范围规则（<code class="mono">scope_rules</code>）</span>
        </div>

        <div class="scope-grid">
          <div class="scope-card">
            <div class="scope-title">全行级 (<code class="mono">bank</code>)</div>
            <div class="banner is-warning compact">
              <AlertTriangle :size="14" />
              <span>安全红线：全行级仅限工号与机构白名单，禁止配置岗位关键字（<code class="mono">role_keywords</code>）。</span>
            </div>
            <label class="form-label">指定工号（逗号分隔）</label>
            <textarea
              :value="joinTokens(draftAcl.scope_rules.bank.users)"
              rows="2"
              class="form-textarea mono"
              @input="clearValidation"
              @change="updateBankField('users', ($event.target as HTMLTextAreaElement).value)"
            ></textarea>
            <label class="form-label">机构编码（逗号分隔）</label>
            <textarea
              :value="joinTokens(draftAcl.scope_rules.bank.dept_codes)"
              rows="2"
              class="form-textarea mono"
              @input="clearValidation"
              @change="updateBankField('dept_codes', ($event.target as HTMLTextAreaElement).value)"
            ></textarea>
          </div>

          <div class="scope-card">
            <div class="scope-title">机构级 (<code class="mono">org</code>)</div>
            <label class="form-label">指定工号（逗号分隔）</label>
            <textarea
              :value="joinTokens(draftAcl.scope_rules.org.users)"
              rows="2"
              class="form-textarea mono"
              @input="clearValidation"
              @change="updateOrgField('users', ($event.target as HTMLTextAreaElement).value)"
            ></textarea>
            <label class="form-label">机构编码（逗号分隔）</label>
            <textarea
              :value="joinTokens(draftAcl.scope_rules.org.dept_codes)"
              rows="2"
              class="form-textarea mono"
              @input="clearValidation"
              @change="updateOrgField('dept_codes', ($event.target as HTMLTextAreaElement).value)"
            ></textarea>
            <label class="form-label">岗位关键词（逗号分隔）</label>
            <textarea
              :value="joinTokens(draftAcl.scope_rules.org.role_keywords)"
              rows="2"
              class="form-textarea"
              @input="clearValidation"
              @change="updateOrgField('role_keywords', ($event.target as HTMLTextAreaElement).value)"
            ></textarea>
            <label class="form-label">排除岗位关键词（逗号分隔）</label>
            <textarea
              :value="joinTokens(draftAcl.scope_rules.org.exclude_role_keywords)"
              rows="2"
              class="form-textarea"
              @input="clearValidation"
              @change="updateOrgField('exclude_role_keywords', ($event.target as HTMLTextAreaElement).value)"
            ></textarea>
          </div>

          <div class="scope-card">
            <div class="scope-title">本人级 (<code class="mono">self</code>)</div>
            <label class="form-label">指定工号（逗号分隔）</label>
            <textarea
              :value="joinTokens(draftAcl.scope_rules.self.users)"
              rows="2"
              class="form-textarea mono"
              @input="clearValidation"
              @change="updateSelfField('users', ($event.target as HTMLTextAreaElement).value)"
            ></textarea>
            <label class="form-label">机构编码（逗号分隔）</label>
            <textarea
              :value="joinTokens(draftAcl.scope_rules.self.dept_codes)"
              rows="2"
              class="form-textarea mono"
              @input="clearValidation"
              @change="updateSelfField('dept_codes', ($event.target as HTMLTextAreaElement).value)"
            ></textarea>
            <label class="form-label">岗位关键词（逗号分隔）</label>
            <textarea
              :value="joinTokens(draftAcl.scope_rules.self.role_keywords)"
              rows="2"
              class="form-textarea"
              @input="clearValidation"
              @change="updateSelfField('role_keywords', ($event.target as HTMLTextAreaElement).value)"
            ></textarea>
          </div>
        </div>
      </MdCard>

      <!-- 表分组定义 -->
      <MdCard variant="elevated">
        <div class="section-head">
          <span class="section-title">表分组定义（<code class="mono">table_groups</code>）</span>
        </div>

        <div class="form-stack">
          <div v-for="(patterns, gname) in draftAcl.table_groups" :key="gname" class="group-row">
            <div class="group-row-head">
              <strong class="mono">{{ gname }}</strong>
              <MdButton variant="text" @click="removeTableGroup(String(gname))">
                <Trash2 :size="14" />
                <span>删除</span>
              </MdButton>
            </div>
            <textarea
              :value="joinLines(patterns)"
              rows="2"
              class="form-textarea mono"
              placeholder="每行一个表名或正则（以 ^ 开头）"
              @input="clearValidation"
              @change="updateGroupPatterns(String(gname), ($event.target as HTMLTextAreaElement).value)"
            ></textarea>
          </div>

          <div class="add-group-box">
            <MdInput v-model="newGroupNameInput" placeholder="新分组名，如 retail_loan" />
            <textarea
              v-model="newGroupPatternsInput"
              rows="2"
              class="form-textarea mono"
              placeholder="每行一个表名或正则（可添加后继续编辑）"
            ></textarea>
            <MdButton variant="tonal" @click="addTableGroup">
              <Plus :size="14" />
              <span>新增表分组</span>
            </MdButton>
          </div>
        </div>
      </MdCard>

      <!-- 表级授权条目 -->
      <MdCard variant="elevated">
        <div class="section-head">
          <span class="section-title">表级授权条目（<code class="mono">table_grants</code>）</span>
          <MdButton variant="tonal" @click="addGrant">
            <Plus :size="14" />
            <span>新增授权规则</span>
          </MdButton>
        </div>

        <div v-if="!draftAcl.table_grants.length" class="muted-note">暂无表级授权规则</div>
        <div v-else class="form-stack">
          <div v-for="(grant, idx) in draftAcl.table_grants" :key="idx" class="grant-card">
            <div class="group-row-head">
              <strong>授权条目 #{{ idx + 1 }}</strong>
              <MdButton variant="text" @click="removeGrant(idx)">
                <Trash2 :size="14" />
                <span>删除</span>
              </MdButton>
            </div>

            <div class="form-item">
              <label class="form-label">绑定表分组（点击切换）</label>
              <div class="chip-editor">
                <button
                  v-for="gname in groupNames"
                  :key="gname"
                  type="button"
                  :class="['toggle-chip mono', { 'is-active': grant.groups.includes(gname) }]"
                  @click="toggleGrantGroup(idx, gname)"
                >
                  {{ gname }}
                </button>
                <span v-if="!groupNames.length" class="meta-text">请先在上方定义表分组</span>
              </div>
            </div>

            <div class="grant-grid">
              <div class="form-item">
                <label class="form-label">直授表名/正则（<code class="mono">tables</code>，每行一条）</label>
                <textarea
                  :value="joinLines(grant.tables)"
                  rows="2"
                  class="form-textarea mono"
                  @input="clearValidation"
                  @change="updateGrantList(idx, 'tables', ($event.target as HTMLTextAreaElement).value)"
                ></textarea>
              </div>
              <div class="form-item">
                <label class="form-label">工号（逗号分隔）</label>
                <textarea
                  :value="joinTokens(grant.users)"
                  rows="2"
                  class="form-textarea mono"
                  @input="clearValidation"
                  @change="updateGrantList(idx, 'users', ($event.target as HTMLTextAreaElement).value)"
                ></textarea>
              </div>
              <div class="form-item">
                <label class="form-label">机构编码（逗号分隔）</label>
                <textarea
                  :value="joinTokens(grant.dept_codes)"
                  rows="2"
                  class="form-textarea mono"
                  @input="clearValidation"
                  @change="updateGrantList(idx, 'dept_codes', ($event.target as HTMLTextAreaElement).value)"
                ></textarea>
              </div>
              <div class="form-item">
                <label class="form-label">岗位关键词（逗号分隔）</label>
                <textarea
                  :value="joinTokens(grant.role_keywords)"
                  rows="2"
                  class="form-textarea"
                  @input="clearValidation"
                  @change="updateGrantList(idx, 'role_keywords', ($event.target as HTMLTextAreaElement).value)"
                ></textarea>
              </div>
            </div>

            <div class="min-sec-row">
              <label class="form-label">最低安全级别（<code class="mono">min_seclevel</code>）</label>
              <MdInput
                :model-value="String(grant.min_seclevel ?? 0)"
                type="number"
                @update:model-value="(v) => updateGrantMinSeclevel(idx, String(v))"
              />
            </div>
          </div>
        </div>
      </MdCard>
    </template>

    <!-- JSON 高级模式 -->
    <MdCard v-else variant="elevated">
      <div class="section-head">
        <span class="section-title">JSON 高级编辑模式（<code class="mono">business_acl.json</code>）</span>
      </div>
      <textarea
        v-model="rawJsonText"
        rows="20"
        class="form-textarea json-editor mono"
        @input="clearValidation"
      ></textarea>
    </MdCard>

    <div class="readonly-footer-note">
      <code class="mono">row_policy.json</code>（数仓表级行级列映射）由数仓配置表脚本批量维护，此处仅支持编辑 <code class="mono">business_acl.json</code>。
    </div>

    <!-- 历史备份与一键回滚 -->
    <details class="backups-panel" open>
      <summary class="backups-summary">
        <span class="section-title">
          <History :size="15" />
          <span>历史备份与一键回滚（{{ backups.length }}）</span>
        </span>
        <MdButton variant="text" :disabled="backupsLoading" @click.stop="loadBackups">
          <RefreshCw :size="13" />
          <span>刷新</span>
        </MdButton>
      </summary>

      <div v-if="backupsLoading" class="muted-note">正在读取历史备份...</div>
      <div v-else-if="backupsError" class="banner is-error" role="alert">
        <XCircle :size="15" />
        <span>{{ backupsError }}</span>
      </div>
      <div v-else-if="!backups.length" class="muted-note">暂无历史备份记录（首次保存后自动生成）</div>
      <div v-else class="table-scroll">
        <table class="data-table">
          <thead>
            <tr>
              <th>备份 ID</th>
              <th>时间</th>
              <th>动作 / 操作人</th>
              <th>备注</th>
              <th>大小</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in backups" :key="item.backup_id">
              <td class="mono">{{ item.backup_id }}</td>
              <td>{{ item.created_at }}</td>
              <td>
                <span class="tag-chip">{{ item.action === 'rollback' ? '回滚' : '更新' }}</span>
                <span class="meta-text">{{ item.operator || '—' }}</span>
              </td>
              <td>{{ item.comment || '—' }}</td>
              <td class="mono">{{ formatSize(item.size_bytes) }}</td>
              <td>
                <MdButton variant="text" @click="openRollbackConfirm(item)">
                  <RotateCcw :size="13" />
                  <span>回滚到此版本</span>
                </MdButton>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </details>

    <!-- 回滚二次确认弹窗 -->
    <AdaptiveModal
      :model-value="rollbackTarget !== null"
      title="确认回滚业务权限策略"
      max-width="520px"
      @update:model-value="(v) => { if (!v && !rollingBack) rollbackTarget = null }"
    >
      <div v-if="rollbackTarget" class="modal-body-stack">
        <p class="modal-desc">
          即将把线上 <code class="mono">business_acl.json</code> 回滚至备份
          <strong class="mono">{{ rollbackTarget.backup_id }}</strong>。
          回滚前系统会自动将当前线上版本另存为一份新备份，确保本次操作完全可逆。
        </p>
        <div class="form-item">
          <label class="form-label">回滚说明（可选）</label>
          <MdInput v-model="rollbackComment" placeholder="例如：回滚误配" />
        </div>
      </div>
      <template #actions>
        <div class="modal-footer-actions">
          <MdButton variant="text" :disabled="rollingBack" @click="rollbackTarget = null">取消</MdButton>
          <MdButton variant="filled" :disabled="rollingBack" @click="confirmRollback">
            <RotateCcw :size="14" />
            <span>{{ rollingBack ? '回滚中...' : '确认回滚并热生效' }}</span>
          </MdButton>
        </div>
      </template>
    </AdaptiveModal>
  </div>
</template>

<style scoped>
.acl-editor {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.editor-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.toolbar-status,
.toolbar-actions,
.mode-toggle {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}

.mode-toggle {
  padding: 2px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container);
}

.mode-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 4px 10px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
}

.mode-chip.is-active {
  background-color: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
  font-weight: 600;
}

.state-pill {
  padding: 2px 9px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 12px;
  font-weight: 600;
}

.state-pill.is-clean {
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface-variant);
}

.state-pill.is-dirty {
  background-color: var(--sys-status-warning-bg);
  color: var(--sys-status-warning-text);
}

.state-pill.is-ok {
  background-color: var(--sys-status-success-bg);
  color: var(--sys-status-success-text);
}

.state-pill.is-err {
  background-color: var(--md-sys-color-error-container);
  color: var(--md-sys-color-on-error-container);
}

.meta-text {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.section-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}

.section-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 14px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.form-stack {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.form-item {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.form-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.form-textarea {
  width: 100%;
  padding: 8px 10px;
  border-radius: var(--md-sys-shape-corner-small);
  border: 1px solid var(--md-sys-color-outline-variant);
  background-color: var(--md-sys-color-surface-container-lowest);
  color: var(--md-sys-color-on-surface);
  font-size: 12px;
  line-height: 1.5;
  box-sizing: border-box;
  resize: vertical;
}

.json-editor {
  min-height: 360px;
}

.switch-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 10px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-surface-container-low);
}

.chip-editor {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}

.tag-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-secondary-container);
  color: var(--md-sys-color-on-secondary-container);
  font-size: 12px;
}

.chip-del {
  display: inline-flex;
  align-items: center;
  cursor: pointer;
  color: inherit;
}

.inline-add {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}

.toggle-chip {
  padding: 3px 10px;
  border-radius: var(--md-sys-shape-corner-full);
  border: 1px solid var(--md-sys-color-outline-variant);
  background-color: var(--md-sys-color-surface-container-lowest);
  color: var(--md-sys-color-on-surface-variant);
  font-size: 12px;
  cursor: pointer;
}

.toggle-chip.is-active {
  background-color: var(--md-sys-color-primary-container);
  border-color: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary-container);
  font-weight: 600;
}

.scope-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

@media (max-width: 760px) {
  .scope-grid {
    grid-template-columns: 1fr;
  }
}

.scope-card,
.group-row,
.grant-card,
.add-group-box {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 10px 12px;
  border-radius: var(--md-sys-shape-corner-small);
  border: 1px solid var(--md-sys-color-outline-variant);
  background-color: var(--md-sys-color-surface-container-lowest);
}

.scope-title {
  font-size: 13px;
  font-weight: 700;
  color: var(--md-sys-color-on-surface);
}

.group-row-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.grant-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}

@media (max-width: 640px) {
  .grant-grid {
    grid-template-columns: 1fr;
  }
}

.min-sec-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  max-width: 320px;
}

.banner {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 8px;
  padding: 8px 10px;
  border-radius: var(--md-sys-shape-corner-small);
  font-size: 12px;
}

.banner.compact {
  margin-top: 0;
  padding: 6px 8px;
}

.banner.is-error {
  background-color: var(--md-sys-color-error-container);
  color: var(--md-sys-color-on-error-container);
}

.banner.is-warning {
  background-color: var(--sys-status-warning-bg);
  color: var(--sys-status-warning-text);
}

.diff-box {
  margin: 0;
  padding: 10px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-surface-container);
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
  line-height: 1.5;
  overflow-x: auto;
  max-height: 300px;
}

.diff-line {
  display: block;
  padding: 0 6px;
  white-space: pre;
}

.diff-line.diff-add {
  background-color: var(--sys-status-success-bg);
  color: var(--sys-status-success-text);
}

.diff-line.diff-del {
  background-color: var(--md-sys-color-error-container);
  color: var(--md-sys-color-on-error-container);
}

.diff-line.diff-meta {
  color: var(--md-sys-color-on-surface-variant);
  font-weight: 600;
}

.commit-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
}

.commit-input {
  flex: 1;
  min-width: 220px;
}

.readonly-footer-note {
  padding: 8px 12px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface-variant);
  font-size: 12px;
}

.backups-panel {
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: var(--md-sys-shape-corner-small);
  padding: 10px 12px;
  background-color: var(--md-sys-color-surface-container-lowest);
}

.backups-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  cursor: pointer;
  margin-bottom: 8px;
}

.table-scroll {
  overflow-x: auto;
  max-height: 280px;
}

.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.data-table th,
.data-table td {
  padding: 7px 8px;
  text-align: left;
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  vertical-align: middle;
}

.data-table th {
  color: var(--md-sys-color-on-surface-variant);
  font-weight: 600;
  white-space: nowrap;
}

.muted-note {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
  padding: 8px 0;
}

.modal-body-stack {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.modal-desc {
  margin: 0;
  font-size: 13px;
  line-height: 1.5;
  color: var(--md-sys-color-on-surface);
}

.modal-footer-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}
</style>
