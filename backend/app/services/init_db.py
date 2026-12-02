from __future__ import annotations
import hashlib
import json
import logging
from sqlalchemy import insert, literal, select, union_all
from sqlalchemy.orm import Session
from backend.app.core.config import settings
from backend.app.core.database import engine, SessionLocal, Base
from backend.app.core.security import hash_password, encrypt_secret
from backend.app.models.admin_user import AdminUser
from backend.app.models.employee import Employee
from backend.app.models.setting import SystemSetting
from backend.app.models.article import Article
from backend.app.models.shared_file import SharedFile
from backend.app.models.plugin import Plugin, PluginVersion
from backend.app.models.workbench_tile import WorkbenchTile, WorkbenchTileStar, WorkbenchTileUsageLog

logger = logging.getLogger("init_db")


def seed_workbench_tiles(db: Session):
    empty_rule = (
        "若下方输入区留空直接发送，请先用 3–4 个简短带选项的问题引导我补全，不要自行编造。"
    )
    presets = [
        (
            "PPT 汇报大师",
            "三阶段引导大纲、要点与口播稿",
            "skill",
            "Briefcase",
            "办公",
            (
                "你是一位资深的企业汇报与演示文稿架构师。请严格按以下三阶段推进：\n"
                "阶段① 信息对齐：确认汇报主题、目标听众、预计页数与现有素材。\n"
                "阶段② 结构大纲：输出每页「标题 + 核心结论 + 建议版式」大纲，等待我确认后再进入下一阶段。\n"
                "阶段③ 逐页精炼：按页输出精炼要点与口播稿；若当前环境已安装 PPT 生成技能，请按技能脚本产出 `.pptx` 文件。\n\n"
                f"规则：{empty_rule}\n\n"
                "【汇报主题】\n【目标听众与场景】\n【预计页数与素材】\n"
            ),
        ),
        (
            "SQL 慢查询调优专家",
            "定位全表扫描与索引失效，给出改写方案",
            "skill",
            "Database",
            "开发",
            (
                "你是一位精通 DB2 / MySQL / GoldenDB / ArgoDB 的数据库性能调优专家。\n"
                "请先确认目标数据库类型，然后定位全表扫描、隐式类型转换、索引失效、低效子查询或关联顺序问题，"
                "输出：1）瓶颈根因；2）等价改写后的 SQL；3）复合索引建议（含字段顺序理由）；4）上线前执行计划验证步骤。\n\n"
                f"规则：{empty_rule}\n\n"
                "【数据库类型】\n【待调优 SQL】\n【表结构与索引】\n【数据量与执行计划】\n"
            ),
        ),
        (
            "深度代码审查",
            "安全、并发事务、边界与可维护性四维审查",
            "skill",
            "Code",
            "开发",
            (
                "请作为资深架构师对以下代码进行四维深度审查，逐条给出高价值、可直接落地的修复代码：\n"
                "1. 安全漏洞（SQL/命令注入、越权访问、硬编码密钥与敏感日志泄露）\n"
                "2. 并发与事务一致性（竞态条件、锁粒度、事务边界与幂等性）\n"
                "3. 边界异常（空值、超时、重试风暴、资源未关闭）\n"
                "4. 可维护性（圈复杂度、重复逻辑、类型安全）\n\n"
                f"规则：{empty_rule}\n\n"
                "【语言与框架】\n【业务场景】\n【待审查代码/Diff】\n"
            ),
        ),
        (
            "技术方案与需求拆解",
            "输出边界、数据模型、接口契约与验收标准",
            "skill",
            "Briefcase",
            "开发",
            (
                "请将以下业务需求拆解为可评审、可落地的技术方案，依次输出：\n"
                "1. 目标与非目标边界\n"
                "2. 核心数据模型与状态流转\n"
                "3. 接口契约（入参、出参、幂等与鉴权）\n"
                "4. 权限控制与异常降级清单\n"
                "5. 分阶段研发任务与验收标准\n\n"
                f"规则：{empty_rule}\n\n"
                "【需求背景与目标】\n【涉及系统与约束】\n"
            ),
        ),
        (
            "会议纪要与行动项",
            "整理结论、责任人待办表与风险遗留项",
            "prompt",
            "FileText",
            "办公",
            (
                "请将以下会议笔记或语音转写整理为标准会议纪要：\n"
                "1. 核心结论（按议题提炼，简明扼要）\n"
                "2. 待办事项表（Markdown 表格：序号 | 行动项 | 责任人 | 截止日期 | 交付物）\n"
                "3. 风险与待协调遗留项\n"
                "严格要求：严禁篡改原数字、日期与人名；信息缺失处标注「待确认」。\n\n"
                f"规则：{empty_rule}\n\n"
                "【会议主题与日期】\n【参会人】\n【原始记录/转写文本】\n"
            ),
        ),
        (
            "制度条款与职责拆解",
            "提炼硬性约束、部门职责矩阵与合规红线",
            "prompt",
            "Shield",
            "合规",
            (
                "请从以下监管或行内制度文本中，精确提炼：\n"
                "1. 硬性约束条款（标注对应条款编号与适用对象）\n"
                "2. 牵头/配合部门职责矩阵\n"
                "3. 关键生效时间节点与报送频次\n"
                "4. 合规红线与问责提示\n\n"
                f"规则：{empty_rule}\n\n"
                "【制度名称/文号】\n【关注部门或业务线】\n【制度原文】\n"
            ),
        ),
        (
            "Excel 公式与清洗顾问",
            "兼容 Excel/WPS 的精确公式与报错排查",
            "prompt",
            "Zap",
            "办公",
            (
                "请确认以下表格的表头结构与计算口径后，给出：\n"
                "1. 同时兼容 Excel 与 WPS 的精确公式（标注填充方向与绝对引用）\n"
                "2. 分步操作说明（或数据透视/清洗步骤）\n"
                "3. 常见报错（#N/A、#VALUE!、文本型数字）排查方法\n\n"
                f"规则：{empty_rule}\n\n"
                "【表头列名与示例数据】\n【期望计算结果或清洗规则】\n"
            ),
        ),
        (
            "生产报错根因排查",
            "报错定位、假设排序、排查命令与止血方案",
            "prompt",
            "Sparkles",
            "开发",
            (
                "请严格按以下四步排查生产异常，严禁毫无依据地臆测：\n"
                "1. 直接报错与表象拆解\n"
                "2. 根因假设按概率排序（说明每项佐证与排除条件）\n"
                "3. 最小化只读定位命令/日志检索语句\n"
                "4. 紧急止血方案与彻底根治建议\n\n"
                f"规则：{empty_rule}\n\n"
                "【报错日志/堆栈】\n【运行环境与最近变更】\n【影响范围】\n"
            ),
        ),
        ("能力中心 (MCP)", "发现和申请 MCP 服务", "link", "Globe", "工具", "/capabilities"),
    ]
    tiles = WorkbenchTile.__table__
    seeds = union_all(*(
        select(*(literal(value) for value in (*preset, order)))
        for order, preset in enumerate(presets)
    )).subquery()
    rows = select(*seeds.c).where(~select(tiles.c.id).exists())
    db.execute(insert(tiles).from_select(
        ["title", "subtitle", "tile_type", "icon", "category", "payload", "sort_order"], rows
    ))


def seed_demo_employees(db: Session):
    """
    仅在测试环境或显式演示模式下注入示范员工白名单。
    生产初始化绝对不自动写入示范账号，绝不覆盖已有员工的姓名或部门信息。
    """
    demo_employees = [
        ("06700956", "陈飞", "金融科技部 · 核心架构组", "0956"),
        ("06701099", "李晓华", "网络金融部 · 产品运营组", "1099"),
        ("06700888", "王大力", "风险管理部 · 智能风控组", "0888"),
        ("001024", "陈飞", "金融科技部 · 核心架构组", "1024"),
    ]
    for emp_no, name, dept, phone in demo_employees:
        emp = db.query(Employee).filter(Employee.emp_no == emp_no).first()
        if not emp:
            db.add(Employee(
                emp_no=emp_no,
                name=name,
                department=dept,
                phone_last4=phone,
                is_active=True
            ))
    db.commit()


def init_database():
    """初始化数据库表与基础种子数据（生产安全：仅建表、默认管理员与基础配置，不污染员工白名单）"""
    Base.metadata.create_all(bind=engine)
    # 平滑增量列迁移：兼容旧库补充 employees.hub_sync_status 与 workbench_tiles 共享/点赞/统计字段
    with engine.begin() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(employees)").fetchall()}
        if cols and "hub_sync_status" not in cols:
            conn.exec_driver_sql(
                "ALTER TABLE employees ADD COLUMN hub_sync_status VARCHAR(32) NOT NULL DEFAULT 'synced'"
            )
        tile_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(workbench_tiles)").fetchall()}
        if tile_cols:
            tile_migrations = (
                ("is_public", "ALTER TABLE workbench_tiles ADD COLUMN is_public BOOLEAN NOT NULL DEFAULT 0"),
                ("owner_name", "ALTER TABLE workbench_tiles ADD COLUMN owner_name VARCHAR(64)"),
                ("star_count", "ALTER TABLE workbench_tiles ADD COLUMN star_count INTEGER NOT NULL DEFAULT 0"),
                ("use_count", "ALTER TABLE workbench_tiles ADD COLUMN use_count INTEGER NOT NULL DEFAULT 0"),
            )
            for col_name, ddl in tile_migrations:
                if col_name not in tile_cols:
                    conn.exec_driver_sql(ddl)
    db: Session = SessionLocal()
    try:
        # 1. 初始化默认管理员
        admin = db.query(AdminUser).filter(AdminUser.username == settings.INIT_ADMIN_USERNAME).first()
        if not admin:
            admin = AdminUser(
                username=settings.INIT_ADMIN_USERNAME,
                password_hash=hash_password(settings.INIT_ADMIN_PASSWORD),
                role="admin",
                is_active=True
            )
            db.add(admin)
            logger.info(f"已创建默认超级管理员: {settings.INIT_ADMIN_USERNAME}")

        # 2. 初始化核心系统设置
        default_settings = [
            ("new_api_base_url", settings.NEW_API_BASE_URL, "new-api 聚合网关 HTTP 地址"),
            ("new_api_access_token", encrypt_secret(settings.NEW_API_ACCESS_TOKEN or ""), "new-api 系统访问令牌 (加密存储)"),
            ("new_api_user_id", str(settings.NEW_API_USER_ID), "new-api 服务账号 User ID"),
            ("default_provider_id", settings.DEFAULT_PROVIDER_ID, "客户端 Provider ID 标识"),
            ("default_provider_name", settings.DEFAULT_PROVIDER_NAME, "客户端模型供应商显示名称"),
            ("default_agent_model", settings.DEFAULT_AGENT_MODEL, "客户端默认 Agent 编程/分析模型"),
            ("last_log_sync_ts", "0", "最后一次增量日志同步时间戳(秒)"),
        ]
        for key, val, desc in default_settings:
            existing = db.query(SystemSetting).filter(SystemSetting.key == key).first()
            if not existing:
                db.add(SystemSetting(key=key, value=val, description=desc))

        # 3. 初始化示范案例文章（空库时初始化）
        first_article = db.query(Article).first()
        if not first_article:
            demo_article = Article(
                title="DeepSeek Harness 客户端金融代码辅助最佳实践",
                summary="介绍如何在 DeepSeek Harness 客户端中利用行内聚合网关高效进行代码重构、单元测试生成与 SQL 调优。",
                category="代码实践",
                tags=json.dumps(["DeepSeek", "代码辅助", "提效"], ensure_ascii=False),
                content_md="""# DeepSeek Harness 客户端内网高效使用指南

欢迎使用行内自建大模型门户！本指南帮助你在 3 分钟内完成环境搭建与实战上手。

## 一、为什么选用 DeepSeek Harness？

* **行内网关接入**：通过 `new-api` 使用行内提供的模型。门户补丁关闭 DeepSeek 会话日志上传。
* **个人凭据**：模型 API Key 在 DSH 的模型设置中填写。工号登录后取得的个人 MCP Token 用于 RgOne 能力中心，包含该 Token 的补丁请保存在自己的设备上。

## 二、核心配置核对清单

| 配置项 | 推荐值 | 说明 |
| :--- | :--- | :--- |
| **Provider ID** | 门户「快速上手」显示值 | 保持与补丁一致 |
| **显示名称** | 门户「快速上手」显示值 | 界面标识 |
| **API 地址** | 门户「快速上手」显示值 | 当前部署的网关端点 |
| **API 协议** | `OpenAI Chat Completions` | 标准兼容协议 |

手工配置时，填写模型 API Key 后，先「获取可用模型」并「添加所选」，再点击「创建提供商」。MCP 和插件市场使用「快速上手」下载的配置文件补丁。

## 三、代码示例：SQL 批量调优 Prompt

```sql
-- 原始慢 SQL
SELECT u.name, o.order_id, o.amount
FROM users u
LEFT JOIN orders o ON u.id = o.user_id
WHERE o.created_at >= '2026-01-01'
ORDER BY o.amount DESC
LIMIT 100;
```

**提示词推荐：**
> "请作为资深数据库性能专家，分析上述 SQL 在大表关联下的执行计划瓶颈，并给出包含覆盖索引设计与下推过滤的优化重写方案。"
""",
                author_name="行内 AI 赋能工作组",
                view_count=128,
                is_pinned=True,
                is_published=True
            )
            db.add(demo_article)

        # 4. 精确识别并清理历史 43 字节占位安装包推荐标记（严格限定 category == 'installer'，绝不误伤普通推荐资料）
        known_placeholder_shas = {
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
            hashlib.sha256(b"MOCK_DEEPSEEK_HARNESS_INSTALLER_PLACEHOLDER").hexdigest(),
            hashlib.sha256(b"MOCK_DEEPSEEK_HARNESS_INSTALLER_PAYLOAD").hexdigest(),
        }
        small_installers = db.query(SharedFile).filter(
            SharedFile.category == "installer",
            SharedFile.file_size <= 128,
            SharedFile.is_recommended == True
        ).all()
        for sf in small_installers:
            # 严格依据 SHA-256 摘要或已知占位指纹判断
            if sf.sha256 in known_placeholder_shas:
                sf.is_recommended = False
            else:
                disk_path = settings.resolved_downloads_dir / sf.stored_filename
                if disk_path.exists():
                    try:
                        content_sample = disk_path.read_bytes()[:64]
                        if b"MOCK_" in content_sample or b"PLACEHOLDER" in content_sample:
                            sf.is_recommended = False
                    except Exception:
                        pass

        seed_workbench_tiles(db)
        db.commit()

        # 5. 开发模拟模式且员工表为空时自动注入演示白名单（生产模式绝不注入）
        if (
            settings.app_mode == "development"
            and settings.MOCK_XIAOMISHU_OTP is True
            and db.query(Employee).count() == 0
        ):
            seed_demo_employees(db)
            logger.info("开发模拟模式检测到员工表为空，已自动注入演示员工白名单")

        logger.info("数据库初始化与系统配置注入完毕（生产员工白名单保持纯净）")
    except Exception as e:
        db.rollback()
        logger.error(f"初始化数据库失败: {e}")
        raise
    finally:
        db.close()
