export type ReleaseProject = 'rgone' | 'ach' | 'plugins'
export type ChangeKind = 'feat' | 'improve' | 'fix'

export interface ReleaseEntry {
  kind: ChangeKind
  project: ReleaseProject
  title: string
  detail?: string
}

export interface ReleaseMilestone {
  id: string
  date: string
  version: string
  title: string
  summary: string
  highlight?: boolean
  entries: ReleaseEntry[]
}

export const PLATFORM_CURRENT_VERSION = '2026.12.31'

export const PLATFORM_ORIGIN_INFO = {
  achCreatedDate: '2026-11-12',
  rgoneCreatedDate: '2026-11-23',
  gitBaselineDate: '2026-11-25',
  maintainer: '如皋农商行 信息科技部',
  summary:
    'One 平台由「One 工作台门户 (RgOne)」、「AI 能力网关 (AI Capability Hub)」与「DeepSeek Harness 生态插件」协同构成，面向行内员工提供零门槛大模型接入、安全合规的 MCP 工具调度、分析成果沉淀分享及全生命周期管理能力。',
}

export const PROJECT_META: Record<ReleaseProject, { label: string; shortLabel: string }> = {
  rgone: { label: 'One 门户 (RgOne)', shortLabel: 'RgOne' },
  ach: { label: '能力网关 (ACH)', shortLabel: 'ACH' },
  plugins: { label: 'DSH 生态插件', shortLabel: 'DSH 插件' },
}

export const KIND_META: Record<ChangeKind, { label: string }> = {
  feat: { label: '新增' },
  improve: { label: '优化' },
  fix: { label: '修复' },
}

export const PLATFORM_MILESTONES: ReleaseMilestone[] = [
  {
    id: '2026.12.31',
    date: '2026-12-31',
    version: 'v2026.12.31',
    title: 'OneChat v0.8.9 全站汉化、离线预览 v2、品牌与四季/生肖皮肤及使用指南',
    summary: '补齐 OneChat (LibreChat v0.8.9) 全部 2,685 条简体中文词条并完成全量品牌脱敏（LibreChat → OneChat）；升级离线预览 v2（Monaco 离线代码视图、ECharts/Chart.js/Lucide CDN 本地化、artifact 自动预览与运行代码交付分流）；上线常驻品牌栏、「如意 · 快速 / 如心 · 思考」动效、OIDC 自动跳转、反馈直达、/docs/onechat 使用指南，以及四季、传统节日、12·8 行庆、12 生肖轮换与 12·13 国家公祭日变灰皮肤（59 张透明高清素材）。',
    highlight: true,
    entries: [
      {
        kind: 'feat',
        project: 'rgone',
        title: 'OneChat v3 品牌注入、四季/传统节日/12 生肖轮换与 12·13 公祭日变灰皮肤',
        detail: '新增 onechat-brand.{css,js} 与 apply-brand-patch.mjs，在零 React 侵入下实现常驻 1✦ / OneChat 侧边栏品牌头、「如意 · 快速 / 如心 · 思考」模式氛围动效（临时对话自动让位）、全球/全页面头像同步及输入框波浪边与可交互挂件；内置 2026–2030 农历基准表与 59 张 PNG 素材，支持四季、全套传统节日、12·8 行庆动态周年、春节/元宵按农历年自动切换 12 生肖与 12·13 国家公祭日全站肃穆变灰（含 ?theme= 与 ?zodiac= 调试开关）。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: '纯 HTTP 内网离线预览 v2（Monaco 离线代码视图 + ECharts/Chart.js/Lucide 本地化）',
        detail: 'apply-offline-preview-patch.mjs 升级至 v2，短路 template==="static"（保持 sandbox="allow-scripts allow-forms allow-downloads"，严禁 allow-same-origin）并重写 jsDelivr/unpkg/cdnjs/bootcdn/staticfile 公网 CDN 至同源 /assets/offline-preview/*，同步离线托管 monaco-editor@0.55.1/min/vs 解决断网点击「代码」切换白屏；补齐 12/12 组单元测试并修复 setup.sh Docker --user 权限问题。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: '上线 /docs/onechat 纯 Markdown 使用指南与 OneChat 反馈弹窗直达',
        detail: '新增独立技术文档页 OneChatGuideView.vue（6 大行内实战章节、滚动高亮目录、支持纯 HTTP 一键复制的话术模板、无外网依赖）；PortalLayout.vue 支持 ?feedback=1&from=onechat 自动唤起反馈弹窗并清理 query；setup.sh 同步启用 OPENID_AUTO_REDIRECT=true 并升级底栏 CUSTOM_FOOTER 入口。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: 'OneChat v0.8.9 全站简体中文补全（2,685 条缺失词条 + 全局品牌脱敏）',
        detail: '新增 zh-Hans-overrides.json 与 apply-zh-locale-patch.mjs，在保留原生已有翻译（含「运行代码」）的前提下补齐 2,685 条新词条（{{...}} 占位符 100% 校验通过），并在合并后全局清洗原生/补全词条中的独立 LibreChat 品牌词为 OneChat。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: '后台系统监控新增 5 分钟实时活跃指标与 Code Interpreter 离线部署脚本',
        detail: '新增 realtime_activity_service.py 并在 AdminMonitorView.vue 补充 5 分钟实时活跃展示；纳入 deploy/code-interpreter/deploy-offline.sh。',
      },
      {
        kind: 'improve',
        project: 'rgone',
        title: '启用 artifacts 自动预览、优化交付分流提示词与 Meilisearch 内存调优',
        detail: 'librechat.yaml 开启 interface.artifacts: true、runCode 与 execute_code，模型名定稿为「如意 · 快速」「如心 · 思考」并升级四条交付分流 promptPrefix；compose.librechat.yaml 调优 Meilisearch 内存上限至 1g 并挂载全部补丁与静态资产；export-images.sh 与 install.sh 递归同步并校验所有新增资产。',
      },
      {
        kind: 'fix',
        project: 'rgone',
        title: '优化 MCP 启停提示文案',
        detail: '完善 CapabilitiesView.vue 与 WorkbenchMcp.vue 中 MCP 能力启用/停用后的 Toast 提示文案，避免用户误判生效状态。',
      },
    ],
  },
  {
    id: '2026.12.30',
    date: '2026-12-30',
    version: 'v2026.12.30',
    title: '轻量级系统监控、内外网双短链与 v2 动态封面、MCP 中文名及 OneChat 推广收口',
    summary: '上线宿主机与核心容器轻量监控页（零常驻内存、90 天趋势与企微阈值告警）；落地内外网双短链分工、4 套 v2 场景化动态分享封面及小秘书卡片防空壳保护；ACH 统一注入 MCP 工具中文展示名提升对话可读性，并配套 OneChat 双模式图标、模型收敛、只读脱敏体检与评测集。',
    entries: [
      {
        kind: 'feat',
        project: 'rgone',
        title: '上线后台「系统监控」页与零常驻宿主机采集告警',
        detail: '新增纯标准库采集脚本 deploy/collect-system-metrics.py 与幂等 cron 安装脚本（每 1 分钟写独立 DELETE 模式 metrics.db，0644/0755 供容器只读，保留 90 天自动清理）；复用 XiaomishuService 新增 /api/v1/internal/system-alert（内存 ≥82% 或容器重启/OOM，15 分钟冷却，仅 2xx 记账）；后台 /admin/monitor 支持 24h/7d/30d/90d 降采样趋势与 80% 警戒线。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: '内外网双短链分工与 v2 场景化动态分享封面',
        detail: 'share_url 默认返回内网短链供复制与对话展示，新增 external_share_url 专供二维码与企微卡片，SSR og:image 保持外网基址；share_cover_service.py 升级至 v2 缓存与 4 套场景封面模板（曜石白/碧玉青/琥珀金/金融蓝），按关键词自动匹配。',
      },
      {
        kind: 'improve',
        project: 'rgone',
        title: 'OneChat 双模式图标、模型收敛、只读体检与评测集',
        detail: '新增专业/轻量模式图标（onechat-think.png / onechat-fast.png）并接入 compose.librechat.yaml 与 librechat.yaml；提供 converge-models.py（唯一性校验、自动备份与避坑注释保留）、严格脱敏的 diagnose-rollout.sh（支持 --emp 查日志）及 deploy/librechat/evals 评测集。',
      },
      {
        kind: 'feat',
        project: 'ach',
        title: 'hub-core v0.2.3 统一注入 MCP 工具中文展示名',
        detail: '在 GovernanceMiddleware.on_list_tools 为未显式声明标题的工具透明注入中文 title 与 annotations.title（{服务中文名} · {简短动作}，总长 ≤36 字），保留英文 name 与既有 annotations，支持 HUB_INJECT_TOOL_CN_TITLE 开关秒级回退。',
      },
      {
        kind: 'fix',
        project: 'ach',
        title: '小秘书卡片防空壳首页链接与内外网短链自动改写',
        detail: 'rgone-portal v1.0.6 同步返回内网 share_url 与外网 external_share_url（cover_url 基于外网推导）；xiaomishu v1.1.2 拦截根域名首页占位 url，并新增 XIAOMISHU_CARD_SHARE_ORIGIN 自动将误传的内网短链及内网 favicon/cover.jpg 改写为企微可达外网地址。',
      },
    ],
  },
  {
    id: '2026.12.28',
    date: '2026-12-28',
    version: 'v2026.12.28',
    title: '双向 SSO/SLO 会话重构、多域名无缝切换、内存瘦身与全链路 OA 附件解析',
    summary: '补齐双向 SSO 会话同步与按会话 sid 精确撤销的单点登出（SLO），消除 15 分钟边界 401 掉线与被动登出循环并缩短 MCP 缓存刷新延迟；上线 one.rg / chat.rg 同机多域名接入、一键迁移脚本与 OneChat 内存瘦身；ACH 强化临时产物短 TTL 签名校验，联动 office-doc v1.1.0、doc-converter 与 fanwei-oa-mcp v1.9.0 完成多格式解析升级，并修复离线打包与镜像源适配。',
    entries: [
      {
        kind: 'feat',
        project: 'rgone',
        title: '支持 one.rg / chat.rg 同机多域名接入与一键域名迁移',
        detail: 'Nginx 80 端口新增 chat.rg 反代并保留默认虚拟主机兼容旧 IP，后端 /api/v1/auth/session 运行时下发 ONECHAT_PUBLIC_URL 同步驱动导航入口与双向单点登出，配套 deploy/migrate-domain.sh（支持 --check 预演、--apply 自动备份与过渡期双活回调）。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: '双向 SSO 会话同步与按会话 (sid) 精确撤销的单点登出 (SLO)',
        detail: '新增 /api/v1/auth/session 静默会话同步与 RP-Initiated 单点登出；撤销机制由工号级水位线升级为按会话 sid 精确撤销（旧 Cookie 授权时自动引导重登换发 sid），前端补充跨标签页 storage 同步与切回前台 visibilitychange 校验。',
      },
      {
        kind: 'fix',
        project: 'rgone',
        title: '修复被动 401 登出死循环并隔离 DSH 内嵌上下文',
        detail: '被动收到 401 时仅清理当前端本地登录态，避免误调 /logout 级联踢掉其他端会话；/embed/ 内嵌视图跳过主门户会话同步与 storage 监听，防止桌面端干扰，并微调顶栏 OneChat 按钮视觉样式。',
      },
      {
        kind: 'fix',
        project: 'rgone',
        title: '对齐 OneChat 会话有效期并增强代理 Token 诊断',
        detail: 'setup.sh 与 .env.librechat.example 自动补齐 SESSION_EXPIRY（12h）、REFRESH_TOKEN_EXPIRY（7d）与 OPENID_REUSE_MAX_SESSION_AGE_MS（6h），消除默认 15 分钟边界中途 401 掉线；resolve-sk 接入 verify_proxy_token 输出明确拒绝原因并兼容 id_token 校验。',
      },
      {
        kind: 'improve',
        project: 'rgone',
        title: 'OneChat 内存瘦身与文件上传治理',
        detail: 'setup.sh 新增 --disable-rag 一键停用向量 RAG 组件释放约 1.5–2 GB 内存（合规制度查询统一走制度问答 MCP），librechat.yaml 补齐 fileConfig 上传限额，并新增 7 天过期上传清理脚本 cleanup-uploads.sh。',
      },
      {
        kind: 'improve',
        project: 'rgone',
        title: '缩短 MCP 工具列表刷新延迟并修复同步部署流程',
        detail: 'setup.sh 自动配置 MCP_USER_CONNECTION_IDLE_TIMEOUT=60000 与 MCP_REGISTRY_CACHE_TTL=30000 加速工具变更生效；install.sh 同步 librechat/ 模板时改为执行完整 setup.sh，确保新增默认项自动落盘。',
      },
      {
        kind: 'feat',
        project: 'ach',
        title: '临时产物安全增强与短 TTL 签名下载',
        detail: 'hub-core /artifacts 扩展支持 .doc/.xls/.ppt/.wps/.et/.ofd/.sql/.txt/.zip 等全量办公与研发附件格式，对 OA 附件启用 30 分钟独立短 TTL 与 HMAC 短期签名校验（强制 attachment 下载 + no-store），零额外配置。',
      },
      {
        kind: 'fix',
        project: 'ach',
        title: '修复离线导出、插件打包过滤与 doc-converter 镜像源适配',
        detail: 'export-offline.sh 排除 .deps、doc-converter 与 fanwei-oa-mcp 目录，package-mcp.py 打包 zip 排除 .deps 目录；doc-converter Dockerfile 自动补全 APT_MIRROR 协议并同步替换 Debian security 源。',
      },
      {
        kind: 'feat',
        project: 'plugins',
        title: '通用办公文档助手 office-doc v1.1.0 多格式解析升级与 doc-converter 转换服务',
        detail: '新增文件头魔数嗅探（自动识别 HTML/XML/RTF/DOCX 伪装的“假 .doc”）、UTF-8/GB18030 纯文本与脚本直读、纯 Python .ofd 与 .zip 安全拆包解析，并新增独立轻量 doc-converter Sidecar 容器承接老版二进制 .doc/.ppt/.wps/.et 转换。',
      },
      {
        kind: 'improve',
        project: 'plugins',
        title: '协同 OA 附件下载双端统一（fanwei-oa-mcp v1.9.0）',
        detail: '下载原文件统一落盘并输出 30 分钟有效安全下载链接，彻底消除大体积 Base64 撑爆对话上下文问题，客户端（DSH）与网页端（OneChat）均可一键原文件名下载，并支持零传输直接衔接 office-doc 解析。',
      },
    ],
  },
  {
    id: '2026.12.25',
    date: '2026-12-25',
    version: 'v2026.12.25',
    title: 'OneChat 全面上线：门户融合、一人一 Key 代理、bge-m3 RAG 与多端出图/办公文档 MCP',
    summary: '完成 OneChat（LibreChat）P0 鉴权代理与 P1 门户融合升级：门户顶栏与首页以 OneChat 为主角并内置 Chrome < 105 升级引导；ACH 新增临时产物服务与客户端来源透传，上线 echarts-viz v1.1.0 多端出图与通用办公插件 office-doc v1.0.0。',
    entries: [
      {
        kind: 'feat',
        project: 'rgone',
        title: '门户导航重构、OneChat 统一入口与 Chrome 109 升级引导',
        detail: '顶栏突出 OneChat 胶囊入口并将「快速上手 / 插件市场」收纳至「桌面端 (DSH)」下拉菜单（原直链路由 100% 保留）；首页主按钮切换为打开 OneChat；内置 Chromium < 105 检测弹窗并联动下载中心高亮 Chrome 109 离线安装包。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: 'MCP 能力中心与 OneChat 实时联动及页脚双向闭环',
        detail: '能力中心顶部新增实时联动提示条与一键打开 OneChat 按钮，开关变更后刷新或新建对话即见最新工具；OneChat 页脚直链返回 One 工作台与能力中心，并向 ACH 透传 X-Hub-Client: onechat。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: 'bge-m3 RAG 向量知识库配置模板与条件自检',
        detail: '升级 setup.sh 与 .env.librechat.example 对接行内 bge-m3；启用 RAG_API_URL 后自动校验 pgvector/rag-api 离线镜像、Embedding 参数与健康探活；export-librechat-images.sh 支持 --with-rag 选项。',
      },
      {
        kind: 'improve',
        project: 'rgone',
        title: 'librechat/ 并入一体化增量打包与 /mcp-artifacts/ 同源反代',
        detail: 'export-images.sh app 自动打包受控 librechat/ 模板与品牌静态资源（严格排除 .env.librechat 与 patches/）；install.sh 新增 sync_librechat_bundle 自动备份同步并保留生产环境变量；Nginx 新增 /mcp-artifacts/ 反代并加固 OIDC 代理诊断日志与容器上海时区。',
      },
      {
        kind: 'feat',
        project: 'ach',
        title: 'hub-core 临时产物端点 (/artifacts) 与客户端来源透传',
        detail: '新增 GET /artifacts/{artifact_id}/{filename}（32 位 hex UUID、防路径穿越、白名单后缀、图片 inline / Office attachment RFC 5987 编码、TTL 自动清理及零配置 /mcp-artifacts 基址推导），向可信内部端点透传 X-Hub-Caller-Source 与 X-Hub-Client。',
      },
      {
        kind: 'feat',
        project: 'plugins',
        title: 'echarts-viz v1.1.0 多端自适应出图（DSH 零回归）',
        detail: '新增 output_mode=auto|echarts|image 与 matplotlib Agg 高清 PNG 渲染器（覆盖 11 类图表，支持内置开源中文字体）；OneChat/LibreChat 自动输出 ![标题](image_url)，DSH 端 100% 保持原样返回 ```echarts 交互代码块。',
      },
      {
        kind: 'feat',
        project: 'plugins',
        title: '新增通用办公文档助手 office-doc v1.0.0',
        detail: '提供 read_office_document（.pptx/.pdf/.docx/.xlsx/.xls 解析与扫描件 PDF 识别）、generate_word_doc、generate_excel_workbook（含 =SUM 汇总行）、generate_ppt_deck（16:9 三主题五版式）及 transform_excel_data 确定性清洗汇总导出能力。',
      },
    ],
  },
  {
    id: '2026.12.24',
    date: '2026-12-24',
    version: 'v2026.12.24',
    title: 'daas-biz 权限治理闭环、OIDC 单点登录与独立多模型评测框架',
    summary: '打通「在线权限可视化编辑 → 校验 Diff → 原子热生效与一键回滚 → 模拟工号试跑 → Trace 导出 → 多模型评测」全链路闭环，上线轻量级 OIDC SSO 与 LibreChat 一期模板，并加固 OA 离职同步与管理端鉴权体验。',
    entries: [
      {
        kind: 'feat',
        project: 'rgone',
        title: '轻量级 OIDC 单点登录与 LibreChat 一期部署模板',
        detail: '新增 OIDC Provider 能力与 Session Cookie SSO，支持携带 oidc_next 参数自动唤起登录框，强化令牌校验并配套 rwpt Compose 一期部署模板。',
      },
      {
        kind: 'fix',
        project: 'rgone',
        title: 'OA 同步缺失员工自动停用与 80% 覆盖率安全阈值',
        detail: '对账本地在职但未出现在 OA 全量返回中的人员并级联停用 NewAPI Key 与 ACH 凭证；若返回覆盖率低于 80%（缺失超 20%），自动跳过并告警以防上游截断误伤。',
      },
      {
        kind: 'fix',
        project: 'rgone',
        title: '管理端 401/403 鉴权交互加固与内网 HTTP 剪贴板降级',
        detail: '严格区分管理员凭证过期（401 自动退回首页并弹出管理员登录框）与无权限（403 全局节流提示），补充总览加载失败提示，并将验证弹窗、下载页与示例问法的复制操作统一接入剪贴板降级工具。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: 'daas-biz 权限总览、工号试跑与可视化 ACL 编辑器',
        detail: 'MCP 服务列表为「业务数据分析助手」新增「权限与试跑」抽屉：支持按员工工号只读试跑数据范围与 SQL AST 改写结果；超级管理员专享「策略编辑」Tab（表单 / JSON 双模式切换、保存前强制校验与红绿 Diff 预览、历史备份一键回滚）。',
      },
      {
        kind: 'feat',
        project: 'ach',
        title: '通用 admin-ext 透传通道与 daas-biz 可写策略 API (v1.0.3)',
        detail: '新增受控管理扩展透传路由（RBAC 门控与 X-Admin-Operator 操作人留痕），daas-biz 落地只读规则查询、SQL 试跑及 business_acl.json 校验/原子写入/自动备份/可逆回滚接口，所有管理路由均对大模型 tools/list 不可见。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: 'MCP 在线调试支持按工号模拟身份',
        detail: '全量 MCP 工具在线调试新增可选「模拟员工工号」输入，结果区直观回显真实员工画像与在职状态，便于管理员复现并排查权限拦截问题。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: '审计日志 Trace 链路聚合视图与 L2 用例一键导出',
        detail: '配套 ACH /audit-logs/traces 聚合接口，将同一次会话的多步工具调用聚合成可读链路，并支持一键导出兼容评测框架的 l2_case_*.json。',
      },
      {
        kind: 'feat',
        project: 'ach',
        title: '独立评测框架 evals/（L1 回归 + L2 多模型对比矩阵）',
        detail: '新增轻量级 CLI 评测套件，支持批量回归 daas-biz 规则边界，并基于行内 NewAPI 执行多模型 Function Calling 对比评测（内置只读工具白名单 Fail-Closed 拦截与词边界防护），产出 Markdown 与离线单文件 HTML 报告。',
      },
      {
        kind: 'improve',
        project: 'rgone',
        title: '管理端固定侧边栏、门户顶栏与工程文档体系优化',
        detail: '修复管理端长页面滚动时侧边栏及「返回员工门户」按钮随内容滑出视口的问题，优化门户顶栏紧凑布局；重构 README、PROJECT_MEMORY、架构与运维手册并新增 80+8001 双端口接入指南。',
      },
      {
        kind: 'fix',
        project: 'ach',
        title: 'echarts-viz 组合图右 Y 轴修复与 daas-biz 名称更新',
        detail: 'echarts-viz (v1.0.4) 改为仅折线系列绑定右侧 Y 轴，避免多柱组合图误映射；daas-biz 更名为「业务数据分析助手」并优化业务向描述。',
      },
      {
        kind: 'fix',
        project: 'rgone',
        title: '北京时间用量聚合对齐与前端稳定性修复',
        detail: '修复日志同步与个人用量图表在容器 UTC 环境下的时区偏差，补齐审计 Trace 查询 AbortController 竞态守卫，修复 ACL 编辑器多值文本框交互与裸反引号渲染问题，清零全库 ESLint/TS 报错。',
      },
    ],
  },
  {
    id: '2026.12.21',
    date: '2026-12-21',
    version: 'v2026.12.21',
    title: '安全审计与 RBAC 体系、全景分析看板与部门 MCP 排行',
    summary: '补齐后台三权分立权限与安全审计闭环，上线分享内容治理、员工/工具 360° 全景抽屉及部门维度 MCP 渗透率统计排行。',
    entries: [
      {
        kind: 'feat',
        project: 'rgone',
        title: '后台三权分立 RBAC、安全审计日志与敏感配置脱敏',
        detail: '新增超级管理员、运维与审计三类角色权限守卫及员工列表角色筛选，上线安全审计日志检索与导出、管理员 OTP 登录及系统设置密钥掩码回显。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: 'MCP 全景看板与部门用量渗透率排行',
        detail: 'MCP 看板新增「部门用量排行」Tab，按部门汇总调用总量、活跃/在职人数、部门渗透率、人均调用、成功率与异常被拒数，自动归类未匹配白名单的系统账号并支持行内展开活跃员工明细。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: '员工 360° 与工具 360° 全景下钻抽屉',
        detail: '支持从热门工具、活跃人员、部门排行明细等入口一键查看员工 Token + MCP 联动画像与工具调用分布，打通工具与员工全景抽屉双向跳转。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: '管理后台分享内容治理中心',
        detail: '新增全行分享管理页面，汇总分享总量、活跃/撤回与浏览点赞数据，支持关键词与状态筛选以及管理员强制撤回与恢复。',
      },
      {
        kind: 'improve',
        project: 'rgone',
        title: '图表体系与页面视觉节奏优化',
        detail: '升级 ECharts 6 渲染风格并优化工作台 MCP 用量图表与审计表格布局；统一 KPI 卡片规范与分享快照页排版节奏，加宽 360° 画像抽屉视野。',
      },
    ],
  },
  {
    id: '2026.12.17',
    date: '2026-12-17',
    version: 'v2026.12.17',
    title: '员工组织画像、OA 每日同步与网关上下文审计',
    summary: '打通员工组织信息自动同步、离职安全吊销联动与 MCP 网关调用上下文审计链路。',
    entries: [
      {
        kind: 'feat',
        project: 'rgone',
        title: '员工组织字段扩充与平滑迁移',
        detail: '员工白名单新增机构编码、岗位名称与密级字段，支持存量数据库启动自动无损补齐及管理端列表/弹窗维护、Excel 导入模板兼容扩展。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: 'OA 人员组织每日自动同步与安全熔断',
        detail: '支持每日 07:30 自动同步及管理后台手动触发，仅更新白名单内人员信息，离职自动吊销网关与能力中心凭证；手工停用不自动恢复，异常或空列表自动熔断。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: '内网员工画像协同查询与平台版本时间线',
        detail: '向能力网关开放受控内网员工组织画像接口，并在门户右上角新增「版本说明与关于」独立时间线页面。',
      },
      {
        kind: 'feat',
        project: 'ach',
        title: 'MCP 网关请求上下文透明注入与插件包静态门禁',
        detail: '网关统一透明注入用户提问上下文用于全链路审计，并在插件打包阶段执行 AST 静态安全校验。',
      },
    ],
  },
  {
    id: '2026.12.15',
    date: '2026-12-15',
    version: 'v2026.12.15',
    title: '企微动态卡片分享、离线二维码与全端移动适配',
    summary: 'AI 分析分享链接支持企业微信富媒体卡片预览、独立分享域名解耦及手机端流畅浏览。',
    entries: [
      {
        kind: 'feat',
        project: 'rgone',
        title: '企微 SSR 元信息与动态浅色封面图生成',
        detail: '分享页面自动为企微与社交爬虫注入标题摘要元信息，并按内容实时渲染 Studio Minimal 浅色封面图（支持更新时自动刷新缓存）。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: '离线可扫码分享二维码与分享域解耦',
        detail: '内置纯离线二维码生成弹窗，支持配置独立外网分享入口地址而不影响后台安全边界。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: '门户与管理后台移动端响应式适配',
        detail: '优化 720px 以下窄屏设备的导航栏横向滚动、卡片栅格与表格展示体验。',
      },
      {
        kind: 'fix',
        project: 'rgone',
        title: '修复长图导出指标白名单与桌面端图例边界溢出',
        detail: '过滤冗余指标胶囊并约束图表图例与网格安全边距，防止大尺寸图表在长图导出时被截断。',
      },
      {
        kind: 'feat',
        project: 'ach',
        title: 'MCP 分享直发企微卡片支持动态封面',
        detail: '门户分享服务 (rgone-portal v1.0.5) 与小秘书服务 (xiaomishu v1.1.1) 支持携带动态封面推送个人企微分析卡片。',
      },
    ],
  },
  {
    id: '2026.12.14',
    date: '2026-12-14',
    version: 'v2026.12.14',
    title: 'AI 分析成果分享闭环、长效凭证与插件离线打包体系',
    summary: '在客户端实现“一键分享成果 → 短链/长图 → AI 润色投稿案例广场”全流程闭环。',
    entries: [
      {
        kind: 'feat',
        project: 'plugins',
        title: 'DSH 对话「分享成果」快捷入口与多轮精确采集',
        detail: '@rgone/workbench (v1.0.17 ~ v1.0.23) 支持识别实机对话节点与隐藏思考块过滤，按轮次准确采集提问、正文、ECharts 图表与所用 MCP 服务。',
      },
      {
        kind: 'fix',
        project: 'plugins',
        title: '图表指纹+语义双层去重与长图体积压缩',
        detail: '消除工具调用图表与正文代码块重复渲染，导出高清长图自动压缩至 1.85MB 以内并修复剪贴板与下载权限拦截；@rgone/echarts-renderer (v1.2.2) 消除双标题问题。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: 'AI 分析短链、智能润色与一键投稿案例广场',
        detail: '工作台支持生成行内分享短链、导出 2 倍高清长图、使用大模型智能润色并保留交互图表占位标记直接投稿至案例广场。',
      },
      {
        kind: 'feat',
        project: 'ach',
        title: '客户端长效 MCP 凭证永久有效与分享 MCP 工具上线',
        detail: 'ide-client 凭证默认调整为永久有效并兼容老凭证平滑续期；新增 create_analysis_share 与 send_wecom_card_to_self 工具。',
      },
      {
        kind: 'feat',
        project: 'ach',
        title: '标准化插件打包工具链与私有离线依赖安装',
        detail: '推出标准 pack.py 打包脚手架、依赖差异检查及 .deps 私有目录离线安装能力，强化工具白名单、频控与异步返回校验。',
      },
    ],
  },
  {
    id: '2026.12.11',
    date: '2026-12-11',
    version: 'v2026.12.11',
    title: 'MCP 权限审批通知闭环、零重启热重载与债券业务扩展',
    summary: '打通 MCP 工具权限申请小秘书提醒、管理员一键开通、客户端零重启热生效及资金业务 MCP 迭代。',
    entries: [
      {
        kind: 'feat',
        project: 'rgone',
        title: '小秘书审批提醒回调与员工权限侧边抽屉',
        detail: '员工提交工具权限申请自动小秘书通知审批人，审批结果即时回推本人；管理员可在员工列表抽屉直接开通或撤销单工具权限。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: '周度 Token 用量趋势、额度限额与姓名还原字典',
        detail: '新增按北京时间自然周统计的用量趋势图、员工 Token 自定义配额与强制重置保留额度能力，审计记录支持离职员工姓名还原。',
      },
      {
        kind: 'feat',
        project: 'plugins',
        title: '工作台切换 MCP 服务零重启热重载',
        detail: '与宿主 @deepseek-ai/dsh-mcp-manager 联动，在工作台开关 MCP 服务或获批新工具后无需重启客户端即可生效。',
      },
      {
        kind: 'fix',
        project: 'rgone',
        title: '修复静态入口缓存与角标同步问题',
        detail: '禁用 index.html 强缓存确保发版即时生效，修复已授权列表覆盖新工具提示角标及审计日志重复姓名筛选问题。',
      },
      {
        kind: 'feat',
        project: 'ach',
        title: 'ticm-query v1.2.x 升级与插件上下文静态检查',
        detail: '支持 L2 债券交易导入、29 列业务字段显式覆盖与防重复台账；上传插件包强制校验 FastMCP 请求头上下文规范，policy-query 升级至 v2.0.3。',
      },
    ],
  },
  {
    id: '2026.12.08',
    date: '2026-12-08',
    version: 'v2026.12.08',
    title: '影院式门户首页焕新、企业全景图谱与智能问数飞轮',
    summary: '门户首页全面重构为 Studio Minimal 视觉体验，并密集上线四大核心业务 MCP 服务。',
    entries: [
      {
        kind: 'feat',
        project: 'rgone',
        title: 'Studio Minimal 影院式首页与实时模型监控',
        detail: '上线自动播放剧场级宣传视频、实时拉取网关模型可用率、20 槽位健康条、平均延迟与吞吐 TPS 指标，统一浏览器图标与品牌标题。',
      },
      {
        kind: 'feat',
        project: 'plugins',
        title: 'ECharts 插件支持企业关系图谱与全屏交互',
        detail: '@rgone/echarts-renderer (v1.1.0 ~ v1.2.1) 按需引入关系图、股权树、桑基图、漏斗/仪表/热力图，新增全屏/重置工具栏并修复全屏白屏问题。',
      },
      {
        kind: 'feat',
        project: 'ach',
        title: '上线四大银行业务 MCP 服务与黄金 SQL 飞轮',
        detail: '连续推出 ruyicha（企业全景与股权图谱）、ticm-query（资金交易市场）、policy-query（行内规章与职责检索）、daas-hr（人事问数），daas-query 新增黄金 SQL 检索。',
      },
      {
        kind: 'fix',
        project: 'ach',
        title: '修复脱敏边界、时区口径与网关延迟统计偏差',
        detail: '修正对公企业名称误脱敏问题，审计日志与日统计统一对齐上海时区，修复模型耗时单位偏差并加固工具参数 JSON 强校验。',
      },
    ],
  },
  {
    id: '2026.12.04',
    date: '2026-12-04',
    version: 'v2026.12.04',
    title: '极简离线增量升级体系与双端渲染稳定性加固',
    summary: '确立单镜像/纯代码双轨离线升级链路，并彻底解决工作台白屏与图表排版遮挡顽疾。',
    entries: [
      {
        kind: 'feat',
        project: 'rgone',
        title: 'MCP 权限真值统一与双端一致配置指引',
        detail: '重构门户与工作台授权状态机并支持原地申请弹窗，推出共享 McpQuickstartGuide 组件；patch 补丁默认走全内网 /npm 源。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: '离线增量发版与旧版网关模板自动平滑升级',
        detail: '支持 install.sh 自更新、SQLite 自动备份及老版本配置特征识别升级，补齐审计详情脱敏响应摘要展示。',
      },
      {
        kind: 'fix',
        project: 'plugins',
        title: '工作台保活防偏航与 ECharts 防撞字护栏',
        detail: '@rgone/workbench (v1.0.13 ~ v1.0.15) 修复磁贴侧边栏白屏与保活统计不更新；@rgone/echarts-renderer (v1.0.2 ~ v1.0.5) 支持 JSON 围栏图表并根治标题/坐标轴重叠。',
      },
      {
        kind: 'feat',
        project: 'ach',
        title: '服务 QUICKSTART 规范检查与超轻量纯代码热升级',
        detail: '新增 <200KB 纯代码增量升级通道，发布服务时自动校验 QUICKSTART 文档与工具路由注释。',
      },
      {
        kind: 'fix',
        project: 'ach',
        title: '修复审计日志假成功记录与自动放行统计遗漏',
        detail: '准确识别工具业务异常避免误判成功，个人 MCP 汇总同步纳入自动放行的基础 L0 服务。',
      },
    ],
  },
  {
    id: '2026.12.02',
    date: '2026-12-02',
    version: 'v2026.12.02',
    title: 'One 工作台正式成型、20 个银行场景磁贴与 90 天长效会话',
    summary: '内嵌客户端工作台完成三标签重构与银行预设体系搭建，支持标准 npm 与外部依赖插件离线分发。',
    entries: [
      {
        kind: 'feat',
        project: 'rgone',
        title: 'One 工作台双视图与 20 个银行预设效率磁贴',
        detail: '推出「常用指令 / 工具 / 分享」工作台及右侧边栏独立磁贴模式，内置覆盖办公、开发、合规、信贷、营销五大条线的 20 个银行预设磁贴，支持公开广场、点赞与使用统计。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: '90 天员工免重登、意见反馈与案例投稿审核',
        detail: '延长员工登录有效期至 90 天，上线全局意见需求反馈、案例投稿审核流程与两步式「快速上手」配置引导。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: '标准 npm 包兼容与离线插件依赖补传',
        detail: '插件市场支持标准 npm 包结构、带离线依赖的内置插件同步及管理员直传补包，加固 SQLite WAL 并发锁与热备脚本。',
      },
      {
        kind: 'feat',
        project: 'ach',
        title: '上线 daas-query 智能问数与 rgone-portal 案例投稿服务',
        detail: '内置智能问数核心服务与门户投稿 MCP 能力，新增个人 MCP 用量查询接口与 SQLite WAL 并发优化。',
      },
    ],
  },
  {
    id: '2026.11.30',
    date: '2026-11-30',
    version: 'v2026.11.30',
    title: '双系统深度融通：统一鉴权、能力中心与插件市场上线',
    summary: 'RgOne 与 ACH 彻底打通统一身份认证、权限治理与离线插件生态，形成一体化平台基座。',
    entries: [
      {
        kind: 'feat',
        project: 'rgone',
        title: '融合 MCP 能力中心、离线插件市场与四合一配置补丁',
        detail: '引入 Verdaccio 离线插件市场、门户能力自助开关、管理后台 MCP 审计/权限/环境变量配置，并一键生成四合一 cordis.patch.yml 补丁。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: '小秘书动态验证码登录与 M3 界面组件标准化',
        detail: '接入行内小秘书推送 6 位登录动态验证码，统一 Material Design 3 弹窗、抽屉、开关与下拉组件规范。',
      },
      {
        kind: 'feat',
        project: 'plugins',
        title: '孵化 @rgone/workbench 与 @rgone/echarts-renderer 插件',
        detail: '初步上线内嵌客户端 One 工作台与对话内 ECharts 可视化图表渲染能力。',
      },
      {
        kind: 'feat',
        project: 'ach',
        title: '统一门户 JWT 实时核验与无状态 MCP HTTP 网关',
        detail: '对接 RgOne 身份核验与离职吊销联动，支持无状态 Streamable HTTP、个人服务开关、客户端源 IP 审计，并上线 xiaomishu 与 echarts-viz 服务。',
      },
      {
        kind: 'fix',
        project: 'rgone',
        title: '修复作用域包 %2f 编码透传与弹窗层级遮挡',
        detail: '修正 Nginx 反代对 @scope/pkg 编码字符的解码问题，解决抽屉与弹窗层级冲突及开发态模拟验证码双锁隔离。',
      },
    ],
  },
  {
    id: '2026.11.25',
    date: '2026-11-23 ~ 11-25',
    version: 'v1.0.0',
    title: 'RgOne 门户项目立项与双仓库基线发布',
    summary: 'RgOne 项目目录于 2026-11-23 创建，11-25 完成 RgOne 与 ACH 首批 Git 基线提交与离线构建打通。',
    entries: [
      {
        kind: 'feat',
        project: 'rgone',
        title: 'One 自助接入与管理门户初始建成（2026-11-23 立项）',
        detail: '搭建 FastAPI + SQLite + Vue 3 门户基座，实现员工白名单管理、工号查验、自动申领/重置专属大模型 API Key、明细用量看板、安装包下载与案例文章中心。',
      },
      {
        kind: 'feat',
        project: 'rgone',
        title: '完成网关分页同步修复与离线镜像构建',
        detail: '适配 new-api 分页日志与消费同步逻辑，支持本地基础镜像与国内依赖镜像离线打包。',
      },
      {
        kind: 'feat',
        project: 'ach',
        title: 'AI Capability Hub 纳入统一容器基线（2026-11-25 首次提交）',
        detail: '统一 Python 3.11 共享 mcp-runner 运行底座，修复镜像源参数与基础 MCP 服务启动依赖。',
      },
    ],
  },
  {
    id: '2026.11.12',
    date: '2026-11-12',
    version: 'v0.1.0 · Origin',
    title: 'AI Capability Hub (ACH) 独立孵化立项',
    summary: '平台最早起点：2026-11-12 创建 ai-capability-hub 项目目录，启动行内 MCP 能力网关原型研发。',
    entries: [
      {
        kind: 'feat',
        project: 'ach',
        title: '启动 MCP 能力注册中心与安全网关原型设计（2026-11-12 立项）',
        detail: '在引入 Git 基线管理前，完成能力注册表、服务进程沙箱托管、工具级权限模型及初期业务 MCP 原型的本地孵化。',
      },
    ],
  },
]
