# 行内大模型自助接入与案例门户 (RgOne Portal)

[![Python](https://img.shields.io/badge/Python-3.9%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.109%2B-009688.svg)](https://fastapi.tiangolo.com/)
[![Vue](https://img.shields.io/badge/Vue-3.5%2B-4FC08D.svg)](https://vuejs.org/)
[![Material 3](https://img.shields.io/badge/Design-Material%203-6750A4.svg)](https://m3.material.io/)
[![Offline](https://img.shields.io/badge/Deployment-100%25%20Offline-success.svg)](#)

RgOne 面向行内环境，提供 DeepSeek Harness 客户端接入、模型网关用量查询、MCP 能力管理和私有插件市场。员工使用工号及小秘书验证码登录，可复制模型接入参数或下载 `cordis.patch.yml`。配置步骤和常见问题见[用户与管理员操作指南](docs/USER_GUIDE.md)。

---

## 目录结构

```text
RgOne/
├── backend/                  # 后端源码目录 (FastAPI + SQLAlchemy 2.0)
│   ├── app/
│   │   ├── api/              # RESTful API 路由 (v1/auth, me, guide, market, shares, internal_mcp, admin* 等)
│   │   ├── core/             # 配置中心、安全加密 (Fernet+bcrypt+JWT)、数据库引擎 (SQLite WAL)
│   │   ├── models/           # 数据库实体表 (employees, user_tokens, usage_logs_cache 等)
│   │   ├── schemas/          # Pydantic 校验与响应模型
│   │   ├── services/         # 核心业务服务 (new_api_client 适配层、auth_service、init_db)
│   │   └── main.py           # FastAPI 入口与静态文件挂载
│   ├── tests/                # 自动化测试套件 (认证/RBAC/OA同步/插件市场/分享/用量等)
│   └── requirements.txt      # 后端依赖清单
├── frontend/                 # 前端源码目录 (基于 my-vue3-m3-starter，100% 离线化)
│   ├── src/                  # Vue 3 + Material 3 组件库与页面
│   ├── index.html            # 已移除外网 CDN 与在线字体，完全基于本地中文字体栈
│   └── package.json
├── dsh-plugins/              # 内置 DSH 客户端插件源码与清单（rgone-workbench / rgone-echarts 等）
├── deploy/                   # 离线镜像打包、增量升级、Nginx 模板与 SQLite 热备脚本
├── data/                     # 数据与文件持久化目录
│   ├── app.db                # SQLite 数据库文件 (自动生成)
│   └── storage/
│       ├── downloads/        # 客户端安装包与共享资料托管 (支持大文件流式传输)
│       └── images/           # 案例文章插图
├── docs/                     # 面向人员阅读的工程与运维文档
│   ├── ARCHITECTURE.md       # 系统架构设计、数据库模型与接口规范
│   ├── DEPLOYMENT.md         # 内网环境部署、服务配置与 Nginx 示例
│   ├── UPGRADE_GUIDE.md      # 双仓增量升级手册
│   ├── dual_port_guide.md    # 80 + 8001 双端口与内网域名接入指南
│   └── USER_GUIDE.md         # 员工快速上手手册与管理员操作指南
├── PROJECT_MEMORY.md         # 面向 AI 与维护者的紧凑模块地图与发布红线
├── .env.example              # 环境变量模板
└── README.md
```

---

## 快速开始

隔离内网首次部署时，联网构建机运行 `bash deploy/export-images.sh all`，得到包含四个镜像的 `build/rgone-offline-amd64.tar.gz`。将包传入内网后运行 `tar --no-same-owner -xzf rgone-offline-amd64.tar.gz && bash rgone/install.sh`。日常代码更新只打 `app` 包。详见[离线部署手册](docs/DEPLOYMENT.md)。

### 1. 激活环境并启动后端
```powershell
# 激活本机的 py311 环境 (Python 3.11)
conda activate py311

# 运行后端自动化测试
python -m pytest backend/tests -v

# 启动服务
python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --reload
```

### 2. 访问服务
* **API 文档 (Swagger UI)**: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
* **初始化管理员与演示账号（仅限本地开发）**：由 `.env` 中的 `INIT_ADMIN_USERNAME` / `INIT_ADMIN_PASSWORD` 及 `backend/app/services/init_db.py` 初始化，生产环境部署时务必在 `.env` 中修改强密码并配置 `ADMIN_BOOTSTRAP_EMP_NOS`。

---

## 详细文档链接
* [架构与数据模型规范文档](docs/ARCHITECTURE.md)
* [生产与离线部署手册](docs/DEPLOYMENT.md)
* [双仓增量升级手册](docs/UPGRADE_GUIDE.md)
* [双端口与内网域名接入指南（80 + 8001）](docs/dual_port_guide.md)
* [员工与管理员使用指南](docs/USER_GUIDE.md)
* [AI 协作记忆与工程红线（维护者 / AI 速查）](PROJECT_MEMORY.md)
