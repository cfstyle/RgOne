<script setup lang="ts">
import { computed, onScopeDispose, ref, watch } from 'vue'
import {
  AlertTriangle,
  CheckCircle2,
  Copy,
  Database,
  Edit3,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  UserCheck,
  XCircle,
} from 'lucide-vue-next'
import MdButton from '@/components/m3/MdButton.vue'
import MdCard from '@/components/m3/MdCard.vue'
import MdDrawer from '@/components/m3/MdDrawer.vue'
import MdInput from '@/components/m3/MdInput.vue'
import MdSelect, { type SelectOption } from '@/components/m3/MdSelect.vue'
import {
  getMcpErrorMessage,
  getServiceAdminRules,
  runServiceAdminDryRun,
} from '@/api/mcp'
import { useToast } from '@/composables/useToast'
import { useAuthStore } from '@/stores/auth'
import { copyToClipboard } from '@/utils/clipboard'
import type {
  DaasBizAuthorizedTableItem,
  DaasBizBusinessAcl,
  DaasBizScopeRule,
  DaasBizUserProfile,
  McpService,
  ServiceAdminDryRunResponse,
  ServiceAdminRulesResponse,
} from '@/types/mcp'
import DaasBizAclEditor from './DaasBizAclEditor.vue'

const props = defineProps<{ service: McpService | null }>()
const emit = defineEmits<{ close: [] }>()

const toast = useToast()
const authStore = useAuthStore()

const activeTab = ref<'dry-run' | 'rules' | 'editor'>('dry-run')

// 规则总览状态
const rulesData = ref<ServiceAdminRulesResponse | null>(null)
const rulesLoading = ref(false)
const rulesError = ref('')
const ruleTableKeyword = ref('')

// 工号试跑状态
const empNoInput = ref('')
const datasourceInput = ref('')
const sqlInput = ref('')
const dryRunLoading = ref(false)
const dryRunError = ref('')
const dryRunResult = ref<ServiceAdminDryRunResponse | null>(null)
const authTableKeyword = ref('')

let rulesController: AbortController | null = null
let dryRunController: AbortController | null = null

const SQL_PRESETS = [
  {
    label: '合法聚合示例',
    sql: 'SELECT org_code, COUNT(1) AS cnt FROM dm.loan_detail GROUP BY org_code',
  },
  {
    label: 'SELECT * 拦截示例',
    sql: 'SELECT * FROM dm.loan_detail',
  },
  {
    label: '敏感列侧信道示例',
    sql: "SELECT org_code, COUNT(1) FROM dm.loan_detail WHERE cust_name LIKE '张%' GROUP BY org_code",
  },
]

const datasourceOptions = computed<SelectOption[]>(() => {
  const list = rulesData.value?.business_acl?.allowed_datasources ?? []
  const unique = Array.from(new Set(list.filter(Boolean)))
  if (!unique.length) return [{ label: '默认（由服务端决定）', value: '' }]
  return [
    ...unique.map((ds) => ({ label: ds, value: ds })),
  ]
})

const scopeLabelMap: Record<string, string> = {
  bank: '全行 (bank)',
  org: '机构及下辖 (org)',
  self: '仅本人 (self)',
  none: '无权限 / 已拦截 (none)',
}

const resolvedProfile = computed<DaasBizUserProfile | null>(() => {
  const res = dryRunResult.value
  if (!res) return null
  return res.resolved_employee ?? res.user ?? null
})

const resolvedProfileView = computed(() => {
  const p = resolvedProfile.value
  if (!p) return null
  const str = (keys: string[]) => {
    for (const k of keys) {
      const val = p[k]
      if (typeof val === 'string' && val.trim()) return val.trim()
    }
    return ''
  }
  const active = typeof p.is_active === 'boolean' ? p.is_active : undefined
  return {
    empNo: str(['emp_no', 'user_id']),
    name: str(['name', 'user_name']),
    deptName: str(['dept_name', 'department']),
    deptCode: str(['dept_code']),
    role: str(['job_title', 'role']),
    seclevel: p.seclevel !== undefined && p.seclevel !== null ? String(p.seclevel) : '',
    isActive: active,
  }
})

const dryRunScopeText = computed(() => {
  const scope = dryRunResult.value?.scope || 'none'
  return scopeLabelMap[scope] || scope
})

const authorizedTablesRaw = computed<DaasBizAuthorizedTableItem[]>(() => {
  const auth = dryRunResult.value?.authorized_tables
  if (!auth) return []
  if (Array.isArray(auth.tables)) return auth.tables
  if (Array.isArray(auth.items)) return auth.items
  return []
})

const authorizedTotal = computed(() => {
  const auth = dryRunResult.value?.authorized_tables
  if (!auth) return 0
  if (typeof auth.total_authorized === 'number') return auth.total_authorized
  if (typeof auth.total === 'number') return auth.total
  return authorizedTablesRaw.value.length
})

const filteredAuthorizedTables = computed(() => {
  const kw = authTableKeyword.value.trim().toLowerCase()
  const list = authorizedTablesRaw.value
  if (!kw) return list
  return list.filter((t) => t.table_name.toLowerCase().includes(kw))
})

const filteredPolicyTables = computed(() => {
  const list = rulesData.value?.row_policy?.tables ?? []
  const kw = ruleTableKeyword.value.trim().toLowerCase()
  if (!kw) return list.slice(0, 200)
  return list.filter((t) => t.table_name.toLowerCase().includes(kw)).slice(0, 200)
})

const totalPolicyTableCount = computed(() => {
  return rulesData.value?.row_policy?.table_count ?? rulesData.value?.row_policy?.tables?.length ?? 0
})

const matchedPolicyTableCount = computed(() => {
  const list = rulesData.value?.row_policy?.tables ?? []
  const kw = ruleTableKeyword.value.trim().toLowerCase()
  if (!kw) return list.length
  return list.filter((t) => t.table_name.toLowerCase().includes(kw)).length
})

const scopeRuleEntries = computed<Array<{ key: string; label: string; rule: DaasBizScopeRule }>>(() => {
  const rules = rulesData.value?.business_acl?.scope_rules
  if (!rules) return []
  return [
    { key: 'bank', label: '全行级 (bank)', rule: rules.bank },
    { key: 'org', label: '机构级 (org)', rule: rules.org },
    { key: 'self', label: '本人级 (self)', rule: rules.self },
  ]
})

const formattedRawRulesJson = computed(() => {
  if (!rulesData.value) return ''
  return JSON.stringify(
    {
      business_acl: rulesData.value.business_acl,
      row_policy: rulesData.value.row_policy,
    },
    null,
    2
  )
})

function formatMtime(ts?: number | null): string {
  if (!ts || !Number.isFinite(ts)) return '未读取到'
  return new Date(ts * 1000).toLocaleString('zh-CN', { hour12: false })
}

function formatRefusal(refusal?: string | Record<string, unknown> | null): string {
  if (!refusal) return ''
  if (typeof refusal === 'string') return refusal
  return JSON.stringify(refusal, null, 2)
}

function applySqlPreset(sql: string) {
  sqlInput.value = sql
}

async function loadRules(serviceId: string) {
  if (rulesController) rulesController.abort()
  rulesController = new AbortController()
  const signal = rulesController.signal

  rulesLoading.value = true
  rulesError.value = ''
  try {
    const data = await getServiceAdminRules(serviceId, signal)
    if (signal.aborted) return
    rulesData.value = data
    if (!datasourceInput.value && data.business_acl?.allowed_datasources?.length) {
      datasourceInput.value = data.business_acl.allowed_datasources[0] || ''
    }
  } catch (err: unknown) {
    if (signal.aborted) return
    if (err instanceof DOMException && err.name === 'AbortError') return
    rulesError.value = getMcpErrorMessage(err, '无法加载生效规则快照')
  } finally {
    if (!signal.aborted) rulesLoading.value = false
  }
}

async function handleRunDryRun() {
  const service = props.service
  if (!service) return
  const empNo = empNoInput.value.trim()
  if (!empNo) {
    toast.warning('请输入要试跑的员工工号')
    return
  }

  if (dryRunController) dryRunController.abort()
  dryRunController = new AbortController()
  const signal = dryRunController.signal

  dryRunLoading.value = true
  dryRunError.value = ''
  try {
    const res = await runServiceAdminDryRun(
      service.id,
      {
        simulate_emp_no: empNo,
        datasource: datasourceInput.value.trim() || undefined,
        sql: sqlInput.value.trim() || undefined,
      },
      signal
    )
    if (signal.aborted) return
    dryRunResult.value = res
  } catch (err: unknown) {
    if (signal.aborted) return
    if (err instanceof DOMException && err.name === 'AbortError') return
    dryRunError.value = getMcpErrorMessage(err, '试跑请求失败')
  } finally {
    if (!signal.aborted) dryRunLoading.value = false
  }
}

function handleRetryRules() {
  if (props.service) void loadRules(props.service.id)
}

function handleAclSaved(updatedAcl: DaasBizBusinessAcl, newMtime: number | null) {
  if (rulesData.value) {
    rulesData.value = {
      ...rulesData.value,
      business_acl: updatedAcl,
      acl_mtime: newMtime ?? rulesData.value.acl_mtime,
    }
  }
  toast.success('业务权限策略已热生效，可立即切换至「工号试跑」验证')
  if (props.service) {
    void loadRules(props.service.id)
  }
}

watch(
  () => props.service?.id,
  (serviceId) => {
    rulesController?.abort()
    rulesController = null
    dryRunController?.abort()
    dryRunController = null

    activeTab.value = 'dry-run'
    rulesData.value = null
    rulesError.value = ''
    rulesLoading.value = false
    ruleTableKeyword.value = ''

    empNoInput.value = ''
    datasourceInput.value = ''
    sqlInput.value = ''
    dryRunResult.value = null
    dryRunError.value = ''
    dryRunLoading.value = false
    authTableKeyword.value = ''

    if (serviceId) {
      void loadRules(serviceId)
    }
  },
  { immediate: true }
)

onScopeDispose(() => {
  rulesController?.abort()
  dryRunController?.abort()
})
</script>

<template>
  <MdDrawer
    :model-value="service !== null"
    :title="service ? `${service.name} · 权限总览与试跑` : '权限总览与试跑'"
    width="820px"
    @update:model-value="(v) => { if (!v) emit('close') }"
  >
    <div class="policy-drawer">
      <div class="drawer-tabs">
        <button
          type="button"
          :class="['tab-btn', { 'is-active': activeTab === 'dry-run' }]"
          @click="activeTab = 'dry-run'"
        >
          <Play :size="14" />
          <span>工号试跑器</span>
        </button>
        <button
          type="button"
          :class="['tab-btn', { 'is-active': activeTab === 'rules' }]"
          @click="activeTab = 'rules'"
        >
          <ShieldCheck :size="14" />
          <span>生效规则总览（只读）</span>
        </button>
        <button
          v-if="authStore.isSuperAdmin"
          type="button"
          :class="['tab-btn', { 'is-active': activeTab === 'editor' }]"
          @click="activeTab = 'editor'"
        >
          <Edit3 :size="14" />
          <span>策略编辑</span>
        </button>
      </div>

      <!-- 页签 1：工号试跑器 -->
      <div v-if="activeTab === 'dry-run'" class="tab-pane">
        <MdCard variant="outlined">
          <div class="dry-run-form">
            <div class="form-row-2">
              <div class="form-item">
                <label class="form-label">员工工号 <span class="required-mark">*</span></label>
                <MdInput
                  v-model="empNoInput"
                  placeholder="请输入员工工号，例如 06700956"
                />
              </div>
              <div class="form-item">
                <label class="form-label">目标数据源（可选）</label>
                <MdSelect
                  v-model="datasourceInput"
                  :options="datasourceOptions"
                  style="width: 100%"
                />
              </div>
            </div>

            <div class="form-item">
              <div class="sql-label-row">
                <label class="form-label">测试 SQL（可选，仅做静态 AST 守卫与改写，不查真实数仓）</label>
                <div class="preset-row">
                  <button
                    v-for="preset in SQL_PRESETS"
                    :key="preset.label"
                    type="button"
                    class="preset-chip"
                    @click="applySqlPreset(preset.sql)"
                  >
                    {{ preset.label }}
                  </button>
                </div>
              </div>
              <textarea
                v-model="sqlInput"
                rows="4"
                class="form-textarea mono"
                placeholder="可输入 SELECT 语句检验表白名单、行级过滤注入与脱敏列侧信道拦截"
              ></textarea>
            </div>

            <div class="form-actions">
              <span class="readonly-hint">只读模拟：绝不执行数仓 SQL，亦不修改任何规则文件。</span>
              <MdButton variant="filled" :disabled="dryRunLoading" @click="handleRunDryRun">
                <Play :size="14" />
                <span>{{ dryRunLoading ? '试跑中...' : '开始试跑' }}</span>
              </MdButton>
            </div>
          </div>
        </MdCard>

        <div v-if="dryRunError" class="status-banner is-danger" role="alert">
          <XCircle :size="16" />
          <span>{{ dryRunError }}</span>
        </div>

        <template v-if="dryRunResult">
          <!-- 卡片 1：员工画像与范围 -->
          <MdCard variant="elevated">
            <div class="section-head">
              <div class="section-title">
                <UserCheck :size="16" />
                <span>员工画像与数据范围</span>
              </div>
              <span
                :class="[
                  'scope-badge',
                  dryRunResult.ok && dryRunResult.scope !== 'none' ? `scope-${dryRunResult.scope}` : 'scope-none',
                ]"
              >
                {{ dryRunScopeText }}
              </span>
            </div>

            <div v-if="!dryRunResult.ok && dryRunResult.error" class="status-banner is-warning">
              <AlertTriangle :size="16" />
              <span>{{ dryRunResult.error }}</span>
            </div>

            <div v-if="resolvedProfileView" class="kv-grid">
              <div><span class="kv-k">员工：</span><strong>{{ resolvedProfileView.name || '—' }}</strong> <span class="mono">{{ resolvedProfileView.empNo || empNoInput }}</span></div>
              <div><span class="kv-k">部门：</span>{{ resolvedProfileView.deptName || '—' }}</div>
              <div><span class="kv-k">机构码：</span><span class="mono">{{ resolvedProfileView.deptCode || '—' }}</span></div>
              <div><span class="kv-k">岗位/角色：</span>{{ resolvedProfileView.role || '—' }}</div>
              <div><span class="kv-k">安全级别：</span>{{ resolvedProfileView.seclevel || '—' }}</div>
              <div>
                <span class="kv-k">在职状态：</span>
                <span
                  :class="[
                    'mini-pill',
                    resolvedProfileView.isActive === true
                      ? 'is-success'
                      : resolvedProfileView.isActive === false
                        ? 'is-danger'
                        : '',
                  ]"
                >
                  {{
                    resolvedProfileView.isActive === true
                      ? '在职'
                      : resolvedProfileView.isActive === false
                        ? '已停用/非在职'
                        : '未知'
                  }}
                </span>
              </div>
              <div v-if="dryRunResult.datasource">
                <span class="kv-k">数据源校验：</span>
                <span :class="['mini-pill', dryRunResult.datasource_allowed ? 'is-success' : 'is-danger']">
                  {{ dryRunResult.datasource }} · {{ dryRunResult.datasource_allowed ? '允许' : '拒绝' }}
                </span>
              </div>
            </div>
            <div v-else class="empty-inline">
              未查询到工号 <strong>{{ empNoInput }}</strong> 对应的员工组织画像，线上调用将被 Fail-Closed 拦截。
            </div>
          </MdCard>

          <!-- 卡片 2：SQL 守卫判定与改写结果 -->
          <MdCard v-if="dryRunResult.sql_result" variant="elevated">
            <div class="section-head">
              <div class="section-title">
                <ShieldAlert :size="16" />
                <span>SQL 守卫判定与 AST 改写结果</span>
              </div>
              <span :class="['mini-pill', dryRunResult.sql_result.ok ? 'is-success' : 'is-danger']">
                <CheckCircle2 v-if="dryRunResult.sql_result.ok" :size="13" />
                <XCircle v-else :size="13" />
                <span>{{ dryRunResult.sql_result.ok ? '放行' : '拦截' }}</span>
              </span>
            </div>

            <div class="kv-grid">
              <div><span class="kv-k">命中范围：</span><span class="mono">{{ dryRunResult.sql_result.hit_scope || '—' }}</span></div>
              <div>
                <span class="kv-k">命中物理表：</span>
                <span v-if="dryRunResult.sql_result.tables_hit.length" class="chip-list">
                  <span v-for="t in dryRunResult.sql_result.tables_hit" :key="t" class="info-chip mono">{{ t }}</span>
                </span>
                <span v-else>—</span>
              </div>
              <div class="span-2">
                <span class="kv-k">强制脱敏列：</span>
                <span v-if="dryRunResult.sql_result.force_person_mask_columns.length" class="chip-list">
                  <span
                    v-for="col in dryRunResult.sql_result.force_person_mask_columns"
                    :key="col"
                    class="info-chip is-warn mono"
                  >
                    {{ col }}
                  </span>
                </span>
                <span v-else>无</span>
              </div>
            </div>

            <div v-if="!dryRunResult.sql_result.ok && dryRunResult.sql_result.denial_reason" class="status-banner is-danger">
              <XCircle :size="16" />
              <span>{{ dryRunResult.sql_result.denial_reason }}</span>
            </div>
            <pre v-if="dryRunResult.sql_result.refusal" class="code-box">{{ formatRefusal(dryRunResult.sql_result.refusal) }}</pre>

            <div v-if="dryRunResult.sql_result.rewritten_sql" class="sql-result-block">
              <div class="sql-result-head">
                <span>最终 AST 改写 SQL</span>
                <MdButton
                  variant="text"
                  @click="copyToClipboard(dryRunResult.sql_result.rewritten_sql)"
                >
                  <Copy :size="13" />
                  <span>复制 SQL</span>
                </MdButton>
              </div>
              <pre class="code-box">{{ dryRunResult.sql_result.rewritten_sql }}</pre>
            </div>
          </MdCard>

          <!-- 卡片 3：授权可见表清单 -->
          <MdCard variant="elevated">
            <div class="section-head">
              <div class="section-title">
                <Database :size="16" />
                <span>授权可见表清单</span>
                <span class="count-pill">
                  共 {{ authorizedTotal }} 张
                  <template v-if="dryRunResult.authorized_tables.truncated">（当前展示前 {{ authorizedTablesRaw.length }} 张）</template>
                </span>
              </div>
              <div class="table-search">
                <MdInput v-model="authTableKeyword" placeholder="过滤表名..." />
              </div>
            </div>

            <div v-if="!filteredAuthorizedTables.length" class="empty-inline">
              暂无匹配的授权可见表
            </div>
            <div v-else class="table-scroll">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>表名</th>
                    <th>行级</th>
                    <th>机构列</th>
                    <th>工号列</th>
                    <th>租户列</th>
                    <th>脱敏列</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="tbl in filteredAuthorizedTables" :key="tbl.table_name">
                    <td class="mono">{{ tbl.table_name }}</td>
                    <td>
                      <span class="info-chip">{{ tbl.row_level || 'NONE' }}</span>
                    </td>
                    <td class="mono">{{ tbl.org_col || '—' }}</td>
                    <td class="mono">{{ tbl.work_col || '—' }}</td>
                    <td class="mono">{{ tbl.tenant_col || '—' }}</td>
                    <td class="mono muted-cell">
                      {{ tbl.masked_columns?.length ? tbl.masked_columns.join(', ') : '—' }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </MdCard>
        </template>
      </div>

      <!-- 页签 2：生效规则总览（只读） -->
      <div v-else-if="activeTab === 'rules'" class="tab-pane">
        <div v-if="rulesLoading" class="empty-inline" role="status">正在读取生效规则快照…</div>
        <div v-else-if="rulesError" class="status-banner is-danger" role="alert">
          <XCircle :size="16" />
          <span>{{ rulesError }}</span>
          <MdButton variant="text" @click="handleRetryRules">
            <RefreshCw :size="13" />
            <span>重试</span>
          </MdButton>
        </div>

        <template v-else-if="rulesData">
          <MdCard variant="outlined">
            <div class="section-head">
              <div class="section-title">
                <ShieldCheck :size="16" />
                <span>规则文件加载状态</span>
              </div>
              <div class="head-actions">
                <span :class="['mini-pill', rulesData.loaded ? 'is-success' : 'is-danger']">
                  {{ rulesData.loaded ? '已加载' : '加载异常' }}
                </span>
                <MdButton variant="text" @click="handleRetryRules">
                  <RefreshCw :size="13" />
                  <span>刷新</span>
                </MdButton>
              </div>
            </div>

            <div v-if="!rulesData.loaded && rulesData.error" class="status-banner is-danger">
              <XCircle :size="16" />
              <span>{{ rulesData.error }}</span>
            </div>

            <div class="kv-grid">
              <div class="span-2"><span class="kv-k">ACL 路径：</span><span class="mono">{{ rulesData.acl_path || '—' }}</span></div>
              <div><span class="kv-k">ACL 更新时间：</span>{{ formatMtime(rulesData.acl_mtime) }}</div>
              <div class="span-2"><span class="kv-k">行级策略路径：</span><span class="mono">{{ rulesData.row_policy_path || '—' }}</span></div>
              <div><span class="kv-k">行级策略更新时间：</span>{{ formatMtime(rulesData.row_policy_mtime) }}</div>
              <div v-if="rulesData.business_acl" class="span-2">
                <span class="kv-k">允许数据源：</span>
                <span v-if="rulesData.business_acl.allowed_datasources.length" class="chip-list">
                  <span
                    v-for="ds in rulesData.business_acl.allowed_datasources"
                    :key="ds"
                    class="info-chip mono"
                  >
                    {{ ds }}
                  </span>
                </span>
                <span v-else>—</span>
              </div>
              <div v-if="rulesData.business_acl">
                <span class="kv-k">无工号列时回退机构级：</span>
                {{ rulesData.business_acl.self_fallback_to_org_when_no_work_col ? '是' : '否' }}
              </div>
              <div v-if="rulesData.business_acl">
                <span class="kv-k">默认公开表数：</span>
                {{ rulesData.business_acl.default_public_tables.length }}
              </div>
            </div>
          </MdCard>

          <MdCard v-if="scopeRuleEntries.length" variant="elevated">
            <div class="section-head">
              <div class="section-title">
                <UserCheck :size="16" />
                <span>角色 / 部门数据范围映射</span>
              </div>
            </div>
            <div class="scope-rules-grid">
              <div v-for="item in scopeRuleEntries" :key="item.key" class="scope-rule-box">
                <div class="scope-rule-title">{{ item.label }}</div>
                <div class="scope-rule-line"><span class="kv-k">指定工号：</span><span class="mono">{{ item.rule.users.length ? item.rule.users.join(', ') : '—' }}</span></div>
                <div class="scope-rule-line"><span class="kv-k">机构码：</span><span class="mono">{{ item.rule.dept_codes.length ? item.rule.dept_codes.join(', ') : '—' }}</span></div>
                <div class="scope-rule-line"><span class="kv-k">岗位关键词：</span>{{ item.rule.role_keywords.length ? item.rule.role_keywords.join('、') : '—' }}</div>
                <div class="scope-rule-line"><span class="kv-k">排除关键词：</span>{{ item.rule.exclude_role_keywords.length ? item.rule.exclude_role_keywords.join('、') : '—' }}</div>
              </div>
            </div>
          </MdCard>

          <MdCard v-if="rulesData.row_policy" variant="elevated">
            <div class="section-head">
              <div class="section-title">
                <Search :size="16" />
                <span>行级策略表清单</span>
                <span class="count-pill">
                  共 {{ totalPolicyTableCount }} 张
                  <template v-if="matchedPolicyTableCount > 200">（当前展示前 200 张）</template>
                </span>
              </div>
              <div class="table-search">
                <MdInput v-model="ruleTableKeyword" placeholder="搜索表名..." />
              </div>
            </div>

            <div v-if="!filteredPolicyTables.length" class="empty-inline">未匹配到行级规则表</div>
            <div v-else class="table-scroll">
              <table class="data-table">
                <thead>
                  <tr>
                    <th>表名</th>
                    <th>级别</th>
                    <th>机构列</th>
                    <th>工号列</th>
                    <th>租户列 / 值</th>
                    <th>敏感列</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="t in filteredPolicyTables" :key="t.table_name">
                    <td class="mono">{{ t.table_name }}</td>
                    <td><span class="info-chip">{{ t.level || '—' }}</span></td>
                    <td class="mono">{{ t.org_col || '—' }}</td>
                    <td class="mono">{{ t.work_col || '—' }}</td>
                    <td class="mono">
                      {{ t.tenant_col ? `${t.tenant_col}${t.tenant_val ? `=${t.tenant_val}` : ''}` : '—' }}
                    </td>
                    <td class="mono muted-cell">
                      {{ t.mask_cols?.length ? t.mask_cols.join(', ') : '—' }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </MdCard>

          <details class="raw-json-details">
            <summary>查看原始只读 JSON（供 IT 核对）</summary>
            <pre class="code-box">{{ formattedRawRulesJson }}</pre>
          </details>
        </template>
      </div>

      <!-- 页签 3：策略编辑与回滚（仅 super_admin 可见） -->
      <div v-else-if="activeTab === 'editor' && authStore.isSuperAdmin && service" class="tab-pane">
        <DaasBizAclEditor
          :service-id="service.id"
          :initial-acl="rulesData?.business_acl ?? null"
          :acl-mtime="rulesData?.acl_mtime ?? null"
          @saved="handleAclSaved"
        />
      </div>
    </div>
  </MdDrawer>
</template>

<style scoped>
.policy-drawer {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.drawer-tabs {
  display: inline-flex;
  align-self: flex-start;
  gap: 6px;
  padding: 4px;
  border-radius: var(--md-sys-shape-corner-full);
  background-color: var(--md-sys-color-surface-container);
}

.tab-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 14px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 13px;
  font-weight: 500;
  color: var(--md-sys-color-on-surface-variant);
  cursor: pointer;
}

.tab-btn.is-active {
  background-color: var(--md-sys-color-primary);
  color: var(--md-sys-color-on-primary);
  font-weight: 600;
}

.tab-pane {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.dry-run-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.form-row-2 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}

@media (max-width: 640px) {
  .form-row-2 {
    grid-template-columns: 1fr;
  }
}

.form-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.form-label {
  font-size: 12px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.required-mark {
  color: var(--md-sys-color-error);
}

.sql-label-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.preset-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.preset-chip {
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  border: 1px solid var(--md-sys-color-outline-variant);
  background-color: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface-variant);
  font-size: 11px;
  cursor: pointer;
}

.preset-chip:hover {
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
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

.form-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.readonly-hint {
  font-size: 12px;
  color: var(--md-sys-color-on-surface-variant);
}

.section-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 12px;
}

.section-title {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 14px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface);
}

.head-actions {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.table-search {
  width: 210px;
}

.kv-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 16px;
  font-size: 13px;
  color: var(--md-sys-color-on-surface);
}

.kv-grid .span-2 {
  grid-column: 1 / -1;
}

@media (max-width: 640px) {
  .kv-grid {
    grid-template-columns: 1fr;
  }
}

.kv-k {
  color: var(--md-sys-color-on-surface-variant);
}

.scope-badge,
.mini-pill,
.count-pill,
.info-chip {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 2px 8px;
  border-radius: var(--md-sys-shape-corner-full);
  font-size: 12px;
  font-weight: 600;
}

.scope-bank {
  background-color: var(--md-sys-color-primary-container);
  color: var(--md-sys-color-on-primary-container);
}

.scope-org {
  background-color: var(--sys-status-success-bg);
  color: var(--sys-status-success-text);
}

.scope-self {
  background-color: var(--sys-status-warning-bg);
  color: var(--sys-status-warning-text);
}

.scope-none {
  background-color: var(--sys-status-danger-bg);
  color: var(--sys-status-danger-text);
}

.mini-pill {
  background-color: var(--md-sys-color-surface-container-high);
  color: var(--md-sys-color-on-surface);
}

.mini-pill.is-success {
  background-color: var(--sys-status-success-bg);
  color: var(--sys-status-success-text);
}

.mini-pill.is-danger {
  background-color: var(--sys-status-danger-bg);
  color: var(--sys-status-danger-text);
}

.count-pill {
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface-variant);
  font-weight: 500;
}

.chip-list {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px;
  vertical-align: middle;
}

.info-chip {
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface);
  font-weight: 500;
}

.info-chip.is-warn {
  background-color: var(--sys-status-warning-bg);
  color: var(--sys-status-warning-text);
}

.status-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 10px;
  padding: 10px 12px;
  border-radius: var(--md-sys-shape-corner-small);
  font-size: 13px;
}

.status-banner.is-danger {
  background-color: var(--sys-status-danger-bg);
  color: var(--sys-status-danger-text);
}

.status-banner.is-warning {
  background-color: var(--sys-status-warning-bg);
  color: var(--sys-status-warning-text);
}

.sql-result-block {
  margin-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.sql-result-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  font-weight: 600;
  color: var(--md-sys-color-on-surface-variant);
}

.code-box {
  margin: 0;
  padding: 12px;
  border-radius: var(--md-sys-shape-corner-small);
  background-color: var(--md-sys-color-surface-container);
  color: var(--md-sys-color-on-surface);
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
  line-height: 1.55;
  white-space: pre-wrap;
  word-break: break-word;
  overflow: auto;
  max-height: 360px;
}

.scope-rules-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}

@media (max-width: 720px) {
  .scope-rules-grid {
    grid-template-columns: 1fr;
  }
}

.scope-rule-box {
  padding: 10px 12px;
  border-radius: var(--md-sys-shape-corner-small);
  border: 1px solid var(--md-sys-color-outline-variant);
  background-color: var(--md-sys-color-surface-container-lowest);
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
}

.scope-rule-title {
  font-weight: 700;
  color: var(--md-sys-color-on-surface);
  margin-bottom: 2px;
}

.scope-rule-line {
  line-height: 1.45;
  word-break: break-word;
}

.table-scroll {
  overflow-x: auto;
  max-height: 360px;
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: var(--md-sys-shape-corner-small);
}

.data-table {
  width: 100%;
  border-collapse: collapse;
  font-size: 12px;
}

.data-table th,
.data-table td {
  padding: 8px 10px;
  text-align: left;
  border-bottom: 1px solid var(--md-sys-color-outline-variant);
  vertical-align: top;
}

.data-table th {
  position: sticky;
  top: 0;
  background-color: var(--md-sys-color-surface-container-low);
  color: var(--md-sys-color-on-surface-variant);
  font-weight: 600;
  white-space: nowrap;
}

.muted-cell {
  color: var(--md-sys-color-on-surface-variant);
}

.raw-json-details {
  border: 1px solid var(--md-sys-color-outline-variant);
  border-radius: var(--md-sys-shape-corner-small);
  padding: 10px 12px;
  background-color: var(--md-sys-color-surface-container-lowest);
  font-size: 12px;
}

.raw-json-details summary {
  cursor: pointer;
  font-weight: 600;
  color: var(--md-sys-color-on-surface-variant);
  margin-bottom: 8px;
}

.empty-inline {
  padding: 18px;
  text-align: center;
  font-size: 13px;
  color: var(--md-sys-color-on-surface-variant);
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}
</style>
