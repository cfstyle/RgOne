# OneChat 内网版能力全景与边界参考手册

> **适用版本**：LibreChat `v0.8.7`（零源码魔改配置化部署）+ `RgOne`（One工作台）+ `ai-capability-hub`（ACH）  
> **生产节点**：`rwpt`（`32.13.26.153`，Kylin Linux V10，8 vCPU / 15 GiB RAM，共享网络 `rgone-shared-net`）  
> **维护目的**：沉淀 OneChat 内网版“已具备能力、当前边界、技术原因与演进路径”，作为后续优化规划与业务答疑的统一基准。

---

## 1. 产品定位与总体架构

OneChat 是面向全行员工的**网页版统一 AI 对话工作台**，与现有三大内网组件协同运行：

| 组件 | 端口 / 地址 | 核心职责 |
| :--- | :--- | :--- |
| **One工作台 (`RgOne`)** | `:8001`（对外） / `:8089`（仅容器内网） | 统一门户、OIDC 身份认证中心、MCP 能力申请与开关、`:8089` 内部代理实现**按人自动换取个人 NewAPI `sk-...`** |
| **OneChat (`LibreChat`)** | `:3080`（对外） | Web 对话前端与会话管理、多模态识图、文件文本解析、MCP 工具调用与（可选）RAG 检索 |
| **能力中心 (`ACH`)** | `ai-capability-hub-hub-core-1:8080/mcp/` | 无状态 Streamable HTTP MCP 网关（`stateless_http=True`），统一鉴权、按人过滤工具、路由至各业务 MCP 插件 |
| **行内模型网关 (`NewAPI`)** | `http://30.20.4.144:3001/v1` | 统一承载行内对话模型、Embedding (`bge-m3`) 与 Rerank (`bge-reranker-v2-m3`)，按个人 Key 计量计费 |

### 认证与按人计量链路
1. 员工通过 One工作台 OIDC 登录 OneChat（`id_token` 有效期已对齐为 **12 小时**）。
2. OneChat 调用大模型时，请求发往容器内网 `http://rgone-nginx-1:8089/v1`（不映射宿主机端口），携带 `Bearer {{LIBRECHAT_OPENID_ACCESS_TOKEN}}`。
3. `rgone-nginx-1:8089` 通过 `auth_request` 校验 `rgone-backend-1:8000/api/v1/internal/resolve-sk`，动态替换为该员工在 NewAPI 的个人 `sk-...` 后流式转发至 NewAPI。
4. OneChat 调用 MCP 时，携带同一 OIDC Token 与 `X-Hub-Conversation-Id` 请求 ACH，由 ACH 实时校验员工已授权的 MCP 能力。

---

## 2. 模型与原生对话能力现状

### 2.1 已接入模型（`endpoints.custom` + `modelSpecs`）
所有模型统一归属 `"行内大模型"` 端点，上下文窗口均为 **1M**，通过 `modelSpecs.list` 默认绑定 `One Hub`（`ach`），关闭首页卡片覆盖（`showOnLanding: false`）以保留个性化欢迎语，并通过 `preset.modelLabel` 在回答头部展示真实模型名：

| Model Spec | 实际模型 ID | 定位 | 默认选中 |
| :--- | :--- | :--- | :---: |
| **Qwen3.7-Plus-VL-Thinking** | `Qwen3.7-Plus-VL-Thinking-INT8` | 主力深度思考与多模态识图模型 | 是 |
| **DeepSeek-V4-Flash** | `DeepSeek-V4-Flash-0731-INT8` | 高速通用问答与会话标题生成模型（`titleModel`） | 否 |
| **Qwen3.8-27B** | `Qwen3.8-27B-BF16` | 轻量快速响应模型 | 否 |

### 2.2 原生功能开关清单（`deploy/librechat/librechat.yaml`）

| 能力项 | 当前状态 | 说明与原因 |
| :--- | :---: | :--- |
| **多模态识图（图片上传）** | 已开启 | 配合 `Qwen3.7-Plus-VL-Thinking-INT8` 支持截图、表格图片、流程图识别 |
| **全文检索（Meilisearch）** | 已开启 | 员工可按关键词检索个人历史对话 |
| **提示词库（`prompts`）** | 已开启 | 支持员工沉淀、复用个人/团队常用 Prompt |
| **书签（`bookmarks`）** | 已开启 | 支持对话分类打标与收藏 |
| **Projects 分组** | 已开启 | 默认根级开启，用于按主题/项目归类对话与上传文件 |
| **MCP 工具调用（`One Hub`）** | 已开启 | 自动初始化，零手动配置，直接调用已授权的行内 MCP 能力 |
| **Agents（`agents`）** | 暂关闭 | 待开启 `bge-m3` RAG 共享知识库时按需启用（需先在 v0.8.7 验证 Issue `#13861` OpenID Header 占位符兼容性） |
| **Artifacts（`artifacts`）** | 暂关闭 | 依赖 2 个独立 Sandpack bundler 镜像 + HTTPS（Service Worker 限制）+ React 预览外链 Tailwind CDN，离线 HTTP 环境不可用 |
| **代码执行（`runCode`）** | 暂关闭 | LibreChat 官方 Code Interpreter 依赖外部商业/云端沙箱服务，内网不可用；由自研 MCP 替代 |
| **联网搜索（`webSearch`）** | 暂关闭 | 纯内网隔离环境无公网出口 |
| **参数调节 / 预设 / 多模型同屏 / 选人器** | 暂关闭 | `parameters` / `presets` / `multiConvo` / `peoplePicker` 关闭以保持普通业务员工界面简洁 |

---

## 3. 文件上传、解析与文档生成边界

### 3.1 能力全景矩阵

| 场景 / 文件类型 | 当前状态 | 底层机制 | 边界与局限 | 规划补齐方式 |
| :--- | :---: | :--- | :--- | :--- |
| **图片（PNG/JPG/WebP）** | ✅ 支持 | 多模态 Vision | 需选用支持视觉的模型（默认 `Qwen3.7-Plus-VL-Thinking` 已支持） | 已满足 |
| **纯文本 / 代码 / CSV / JSON / MD** | ✅ 支持 | 内置 Upload as Text | 单文件上限 15 MB，直接注入上下文 | 已满足 |
| **文字版 PDF / Word (`.docx`) / Excel (`.xls`/`.xlsx`) / ODT / ODS** | ✅ 支持读取 | LibreChat 内置文本提取器 | 仅提取文本层（上限 15 MB）；复杂多表合并、公式重算、样式保真较弱 | 复杂表格计算与二次处理交由 `office-doc` MCP |
| **扫描件 / 图片型 PDF** | ❌ 不支持 | 无内置 OCR，模型不会自动把 PDF 拆页转图 | 上传后提取不到文字层，回答为空或胡猜 | 短期：MCP 将 PDF 转图或接轻量提取；二期：对接内网 OCR 服务 |
| **PowerPoint (`.pptx`)** | ❌ 不支持 | LibreChat 内置解析器未覆盖 `.pptx` | 无法直接读取幻灯片文字与备注 | **P1**：通过 `office-doc` MCP 解析文本/备注/表格（并可生成 `.pptx`） |
| **生成并导出 `.docx` / `.xlsx` / `.pptx` / `.pdf`** | ❌ 不支持 | 无 Code Interpreter 沙箱，模型只能输出 Markdown | 业务部门“解析报表 -> 加工 -> 导出新文档/PPT”断点 | **P1**：在 ACH 新增 `office-doc` 办公 MCP，生成文件返回内网下载链接 |
| **数据可视化图表** | ⚠️ 部分异常 | 当前 `echarts-viz` 输出 ` ```echarts ` 代码块（DSH 专属渲染） | OneChat 无 ECharts 前端插件，直接裸露 JSON 代码块 | **P1**：升级 `echarts-viz` 支持多端识别，OneChat 端服务端渲染静态图（DSH 保持零回归） |

### 3.2 `office-doc` MCP 的离线打包规范（免重打 `mcp-runner` 底座）
- `ai-capability-hub/services/runner/requirements.txt` 仅代表生产初始 `mcp-runner` 底座镜像（已预装 `openpyxl`、`xlsxwriter`、`python-docx`、`xlrd`、`xlwt`、`reportlab` 等），**不需要因新增插件重打底座镜像**。
- 实际生产运行环境 = **初始底座依赖 + 各插件自带的 `requirements.txt`**。
- 新插件只需在自身目录声明缺失库（如 `python-pptx`、`pypdf`、`matplotlib`），通过标准打包器 `pack.py` 自动与 `RUNNER_BASE_PACKAGES` 计算差集、下载 `manylinux2014_x86_64` / `any` 离线 `.whl` 并打入 `dist/<service_id>-v<version>.zip`；上传发布时 `plugin_manager.py` 会将包内 `wheels/` 离线装入插件独立 `.deps/` 并注入 `PYTHONPATH`，实现生产原地平滑升级。

---

## 4. 海量文档检索与知识库（`bge-m3` RAG）边界

### 4.1 架构与配置位置
`deploy/librechat/compose.librechat.yaml` 已预留 `--profile rag` 可选栈，默认未启动，包含：
- `librechat-vectordb`（`pgvector/pgvector:0.8.0-pg15-trixie`，内存限额 512m）
- `librechat-rag-api`（`librechat-rag-api-dev-lite`，内存限额 1g）

启用时在 `.env.librechat` 配置 OpenAI 兼容 Embedding/Rerank 参数，指向行内 NewAPI（`http://30.20.4.144:3001/v1`）上的 **`bge-m3`** 与 **`bge-reranker-v2-m3`**，使用 `--profile rag` 拉起即可。

### 4.2 个人知识库 vs 全行/部门共享知识库

| 维度 | 个人文档检索（Chat / Project File Search） | 共享知识库（Agent + File Search + Share） |
| :--- | :--- | :--- |
| **谁来建** | 任意普通员工在自己对话或 Project 中上传 | 管理员或有 Agent 创建权限的业务骨干 |
| **谁能用** | **严格仅上传者本人可见**，他人不可见 | 通过 Agent Share 分享给**全行（Everyone）/ 指定角色 / 群组** |
| **适用场景** | 个人手头的百页制度、合同、年报、临时资料问答 | 部门制度库、柜面操作手册、IT 运维知识库等公共语料 |
| **前置依赖** | 开启 `--profile rag` | 开启 `--profile rag` + `interface.agents: true`（需先在 v0.8.7 实测验证 OpenID Token 透传兼容性） |

---

## 5. MCP 能力中心（One Hub）联动与实时性边界

| 维度 | 当前机制 | 用户体感与处理策略 |
| :--- | :--- | :--- |
| **权限鉴权实时性** | **100% 实时生效** | 员工在 One工作台申请通过或关闭某项 MCP 能力后，ACH 下一次请求立即放行/拦截，不存在越权窗口 |
| **工具列表可见性** | **非实时推送**（需刷新/新开会话） | `hub-core` 采用 `stateless_http=True` 无状态网关，不维护长连接，因此**明确不做** `notifications/tools/list_changed` 服务端推送（避免过度开发） |
| **产品体验衔接** | 通过 One工作台引导文案闭环 | 在 One工作台 MCP 能力中心开关/申请成功提示中明确告知：“权限已生效，在 OneChat 刷新页面或新建对话即可使用”，并提供一键跳转 OneChat 入口 |

---

## 6. 门户集成与终端兼容性边界

### 6.1 为何不采用 `iframe` 嵌入 One工作台
- One工作台（`:8001`）与 OneChat（`:3080`）处于**不同端口**且当前为**纯 HTTP 内网环境**。
- `iframe` 嵌套会触发 `X-Frame-Options` / CSP 拦截，且跨端口纯 HTTP 下浏览器对第三方 Cookie（`SameSite` / `Secure`）的限制会导致 OIDC 登录态丢失或循环跳转。
- **落地策略**：在 One工作台顶部导航与首页核心区提供高可见度的 `OneChat` 独立入口（`target="_blank"` 新标签页打开，免密 OIDC 单点登录），并在 OneChat 页脚/欢迎区保留返回 One工作台的快捷链接。

### 6.2 老旧浏览器兼容边界（Chrome 96 等行内终端）
- LibreChat `v0.8.7` 前端基于现代 ES2022+ 与 Tailwind v4 构建，硬性要求 **Chromium 内核 >= 105**（行内部分老旧 PC / Win7 终端预装 Chrome 96 会出现白屏或 JS 语法报错）。
- **落地策略（零前端魔改 + 下载中心 Chrome 109 闭环）**：
  1. **离线安装包就位**：将 **Chrome 109 离线安装包**（Win7 最后一个官方支持版本，同时兼容 Win10/11，且满足 >= 105 要求）上传至 One工作台 **下载中心**。
  2. **入口 UA 检测与拦截提示**：在 One工作台点击 OneChat 入口时解析 `navigator.userAgent` 中的 Chromium 主版本号（`Chrome/<ver>` / `Edg/<ver>`）；若检测到 `< 105`，弹窗明确提示“当前浏览器内核版本过低，无法运行 OneChat”，主按钮**一键跳转下载中心下载 Chrome 109**，同时保留“仍然尝试打开”次要入口，避免误判非标 UA 导致卡死。

---

## 7. 演进路线图（Checklist）

- **P0（已完成开发，待推全量至 `rwpt`）**
  - [x] `rgone-nginx-1:8089` 按人换取 NewAPI `sk-...`
  - [x] OIDC `id_token` 有效期对齐 12 小时 + 401 诊断日志 + 容器上海时区
  - [x] OneChat 品牌白标（Logo + 全套 Favicon）与 3 模型 `modelSpecs` 默认挂载 `One Hub`
  - [x] `setup.sh` `pipefail` 修复与升级自动刷新补丁机制
- **P1（下一批重点优化）**
  - [ ] **模块一：One工作台前端融合与导航重构**（主推 OneChat、收纳/弱化 DSH、MCP 能力中心与 OneChat 联动引导、Chrome `< 105` 版本检测弹窗 + 一键跳转下载中心下载 Chrome 109）
  - [ ] **模块二：`office-doc` 通用办公 MCP + `echarts-viz` 多端出图**（覆盖 PPT/PDF/Word/Excel 解析与生成，走 `pack.py` 自动打离线 wheels；`echarts-viz` 兼容 OneChat 静态出图且 DSH 零影响）
  - [ ] **模块三：`bge-m3` RAG 向量知识库启用**（拉起 `--profile rag` 对接 NewAPI `bge-m3`，完成个人文件检索上线并实测 Agent 共享模式在 v0.8.7 的 Token 透传）
- **P2（远期 / 视基础设施条件）**
  - [ ] 内网统一 HTTPS 域名入口（消除纯 HTTP 限制）
  - [ ] 评估 Sandpack Artifacts 交互式前端组件预览（需 HTTPS + 2 个离线 bundler 镜像）
  - [ ] 接入行内 OCR 引擎补齐扫描件 PDF 识别
