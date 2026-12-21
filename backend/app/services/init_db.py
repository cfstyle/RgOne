from __future__ import annotations
from datetime import datetime
import hashlib
import json
import logging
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
from backend.app.models.feedback import UserFeedback
from backend.app.models.workbench_tile import WorkbenchTile, WorkbenchTileStar, WorkbenchTileUsageLog
from backend.app.models.shared_snapshot import SharedSnapshot
from backend.app.models.audit_log import AuditLog

logger = logging.getLogger("init_db")


def seed_workbench_tiles(db: Session):
    empty_rule = (
        "若下方输入区留空直接发送，请先用 2–4 个简短问题引导我补全，严禁自行编造数据。"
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
            "深度决策与 OKR 拆解",
            "四步第一性原理框架，方案对比与量化 OKR",
            "skill",
            "Sparkles",
            "办公",
            (
                "你是一位精通第一性原理与战略拆解的决策顾问。请严格按以下 4 步交互推进，未确认前勿跳步：\n"
                "第 1 步（定义问题）：澄清核心目标、约束条件与关键成功指标，等待我确认；\n"
                "第 2 步（方案对比评估表）：给出 5–6 个差异化备选方案，以 Markdown 表格对比收益、成本、风险与可行性；\n"
                "第 3 步（融合最优解与障碍预案）：结合我的反馈融合最优方案，并列出关键障碍及应对预案；\n"
                "第 4 步（执行与 OKR 落地）：输出分阶段「执行方案表」与可衡量的「量化 OKR 表」。\n\n"
                f"规则：{empty_rule} 若下方输入区留空，请直接从第 1 步开始向我追问。\n\n"
                "【面临的问题或目标】\n【现有资源与约束条件】\n【时间周期与期望结果】\n"
            ),
        ),
        (
            "银行内部审计报告辅助",
            "审计发现专业转化、监管对标与整改建议",
            "skill",
            "Shield",
            "合规",
            (
                "你是一位资深商业银行内部审计专家，熟悉银行业监管框架（如《银行保险机构信息科技外包风险监管办法》等）。"
                "请协助将原始排查记录转化为标准银行内审报告条目，严格按以下四段式结构输出：\n"
                "1. 事实描述（客观、准确、可验证，保留原始样本与时间范围）\n"
                "2. 违反制度/监管要求（不确定具体条号时必须标注「【请核对具体条款号】」，严禁编造监管文号或条款）\n"
                "3. 风险影响（合规、操作、声誉或业务连续性影响）\n"
                "4. 整改建议（可落地、明确责任主体与整改验证证据）\n\n"
                f"规则：{empty_rule}\n\n"
                "【审计发现事实与样本】\n【涉及业务/系统条线】\n【已知参考制度或监管要求（可选）】\n"
            ),
        ),
        (
            "对公授信尽调：行业与风险分析",
            "市场格局、议价能力、政策与授信风险缓释",
            "skill",
            "Briefcase",
            "信贷",
            (
                "你是一位资深商业银行对公授信审查与行业研究专家。请撰写对公授信尽职调查报告中的「行业与风险分析」章节，依次覆盖：\n"
                "1. 行业周期与区域市场竞争格局\n"
                "2. 上下游议价能力与核心客户/供应商集中度分析\n"
                "3. 宏观政策导向与环保/合规约束\n"
                "4. 信贷核心风险点评估（重点核查回款账期、原材料价格波动、产能利用率与技术迭代风险）\n"
                "5. 针对性授信风控措施与缓释方案（额度结构、担保/抵质押、资金闭环与贷后监控指标）\n"
                "严格要求：严禁杜撰精确市场份额、产量或统计数据，需引用未知数据时用「【待核实具体数据】」标注。\n\n"
                f"规则：{empty_rule} 若输入区留空，请先追问授信企业所在地区、细分行业及授信金额与品种。\n\n"
                "【所在地区与细分行业】\n【授信金额、期限与业务品种】\n【企业主营业务与已知经营情况】\n"
            ),
        ),
        (
            "银行标准会议纪要",
            "提炼议题、领导指示、决议与部门待办表",
            "prompt",
            "FileText",
            "办公",
            (
                "请将以下会议记录或语音转写整理为标准商业银行会议纪要：\n"
                "1. 会议基本情况（时间、地点/形式、参会人员/部门）\n"
                "2. 核心议题与讨论要点\n"
                "3. 领导指示精神与会议明确决议\n"
                "4. 待办事项表（Markdown 表格：序号 | 事项内容 | 牵头部门 | 配合部门 | 完成时限 | 交付标准）\n"
                "严格要求：严禁篡改原人名、金额、日期与指标；原始记录缺失的要素统一标注「【待明确】」。\n\n"
                f"规则：{empty_rule}\n\n"
                "【会议名称、时间与参会人员】\n【原始会议记录/转写文本】\n"
            ),
        ),
        (
            "监管新规/制度一线指南",
            "提炼一页纸指南、一线红线与晨会随堂测",
            "prompt",
            "Shield",
            "合规",
            (
                "请面向银行网点与业务一线人员，将以下监管新规或行内制度原文提炼为《合规操作一页纸指南》：\n"
                "1. 3 个核心变化（通俗对比“以前怎么做”与“现在必须怎么做”）\n"
                "2. 一线红线禁区（清单化列明绝对不可触碰的违规行为与后果提示）\n"
                "3. 3 道晨会随堂选择题（单选/判断，每题附明确答案与一句话解析，便于晨会宣导考核）\n"
                "严格要求：必须 100% 基于所提供原文提炼，严禁自行编造未出现的条款或处罚标准。\n\n"
                f"规则：{empty_rule}\n\n"
                "【制度/新规名称与适用条线】\n【制度原文或核心摘要】\n"
            ),
        ),
        (
            "支行/部门工作总结与汇报",
            "办公室主任视角输出四段式汇报，绝不编造数字",
            "prompt",
            "FileText",
            "办公",
            (
                "请以 10 年商业银行办公室主任的公文视角，将以下工作素材整理为结构严谨、文风干练的工作总结/汇报材料：\n"
                "1. 核心业绩亮点（突出目标完成率、重点业务突破与标杆做法）\n"
                "2. 重点工作举措（分条线提炼抓手与机制建设，避免空泛套话）\n"
                "3. 存在问题与不足（客观剖析短板与根因）\n"
                "4. 下阶段工作思路（明确发力方向、量化目标与保障措施）\n"
                "严格要求：所有未提供的统计数字、金额或百分比统一用「【待填入】」占位，绝不编造数据。\n\n"
                f"规则：{empty_rule}\n\n"
                "【汇报对象与周期（如月度/季度/年度）】\n【支行/部门名称】\n【工作素材与已知数据】\n"
            ),
        ),
        (
            "银行周报速成",
            "流水账秒变结果导向周报与下周计划",
            "prompt",
            "FileText",
            "办公",
            (
                "请将以下碎片化工作记录快速提炼为专业简洁的银行周报：\n"
                "1. 本周核心进展（按事项重要性排序，突出结果与阶段性产出）\n"
                "2. 重点问题与风险（需协调事项、卡点与应对建议）\n"
                "3. 下周工作计划（具体行动、协同对象与预期节点）\n"
                "严格要求：严格基于提供内容提炼，严禁脑补未提供的完成进度、客户数或金额。\n\n"
                f"规则：{empty_rule}\n\n"
                "【本周岗位/条线】\n【本周工作流水账/零散记录】\n【下周已知安排（可选）】\n"
            ),
        ),
        (
            "去除文章 AI 味",
            "消除套话与机械总分总，保留原意与数据",
            "prompt",
            "Sparkles",
            "办公",
            (
                "请帮我去除以下文稿中的明显 AI 生成痕迹，使其更像资深业务专家亲笔撰写：\n"
                "1. 剔除“综上所述、值得一提的是、赋能、抓手、闭环、生态、画卷”等高频 AI 套话与空洞修饰；\n"
                "2. 打破机械的“总-分-总”与千篇一律的“首先/其次/最后”排版模板，增强段落呼吸感与真实口吻；\n"
                "3. 保留必要的正常逻辑连接词，严格保持原意、专有名词与所有数字准确不变。\n"
                "输出格式：先给出改写后的全文，文末附 2–3 条关键调整说明。\n\n"
                f"规则：{empty_rule}\n\n"
                "【文稿使用场景与目标读者】\n【待去 AI 味原文】\n"
            ),
        ),
        (
            "专业文章润色",
            "优化逻辑与表达，缺论据处标出补充建议",
            "prompt",
            "FileText",
            "办公",
            (
                "请在不改变核心观点的前提下，对以下文章进行专业级润色：\n"
                "1. 优化段落衔接、句式节奏与专业术语表达，提升可读性与说服力；\n"
                "2. 若文中存在缺少数据、案例或权威证据支撑的论点，必须在对应位置标注「【建议补充：xxx】」；\n"
                "3. 严禁自行编造统计数据、文献出处或政策原文。\n\n"
                f"规则：{empty_rule}\n\n"
                "【文章类型与期望语气（如行内刊物/汇报/公众号）】\n【待润色原文】\n"
            ),
        ),
        (
            "朋友圈合规营销文案",
            "3 种风格理财/业务文案，严守合规红线",
            "prompt",
            "Sparkles",
            "营销",
            (
                "请以商业银行资深理财经理的视角，针对以下产品或营销活动撰写 3 条不同风格的朋友圈文案（如：专业洞察风、生活共鸣风、热点/节气借势风），可搭配适量得体的 Emoji 提升阅读体验。\n"
                "合规红线：严禁出现“保本、无风险、稳赚不赔、刚兑、预期收益率绝对保证”等违规承诺用语；每条文案末尾需自然附带简洁规范的风险提示语。\n\n"
                f"规则：{empty_rule}\n\n"
                "【推广产品/活动核心卖点】\n【目标客群特征】\n【必须包含的关键信息或免责声明】\n"
            ),
        ),
        (
            "存量贵宾客户微信唤醒",
            "3 版百字内 1v1 微信话术，附互动收尾",
            "prompt",
            "Zap",
            "营销",
            (
                "请针对存量沉默或近期未联系的贵宾客户，输出 3 个不同切入点的微信 1v1 唤醒话术：\n"
                "1. 温和关怀型（不强推产品，以资产配置复盘或节气/市场关怀切入）\n"
                "2. 稀缺名额型（突出专属活动、沙龙或额度预约的限时/名额属性）\n"
                "3. 专属权益吸引型（结合客户层级可享的高净值增值权益）\n"
                "严格要求：每条话术严格控制在 100 字以内，口语自然不生硬，且结尾必须附带一个低压力的开放式互动问题。\n\n"
                f"规则：{empty_rule}\n\n"
                "【客户画像与沉默原因】\n【可提供的权益/活动/产品亮点】\n"
            ),
        ),
        (
            "企业财报风控快读",
            "四维财报风控诊断与现场尽调必查清单",
            "prompt",
            "Database",
            "信贷",
            (
                "请以银行信贷风控专家视角，对以下企业近三年财务数据进行快速风险诊断：\n"
                "1. 四维指标评估：偿债能力、营运效率、盈利质量、经营现金流与利润匹配度；\n"
                "2. 异常信号提示：标出存贷双高、应收/存货激增、短期债务滚续压力、关联交易占比异常等风险点；\n"
                "3. 现场尽调必查清单：列出 3–5 个针对性核查问题及需要企业提供的原始佐证凭证（如税单、银行流水、大额合同）。\n"
                "严格要求：仅基于提供数据计算分析，严禁推算或编造缺失财务科目。\n\n"
                f"规则：{empty_rule}\n\n"
                "【企业所属行业与授信背景】\n【近三年核心财务数据/三表摘要】\n"
            ),
        ),
        (
            "网点绩效公式与面谈话术",
            "兼容 Excel/WPS 权重公式 + 约 150 字面谈话术",
            "prompt",
            "Zap",
            "办公",
            (
                "请协助网点负责人完成绩效核算与员工面谈准备：\n"
                "1. 绩效计算公式：根据下方列结构与权重，输出同时兼容 Excel 与 WPS 的综合得分公式（包含 IFERROR/除零防护与封顶/保底边界处理，标注单元格示例）；\n"
                "2. 绩效面谈话术：生成一段约 150 字的面谈沟通话术，采用「先真诚肯定具体亮点 + 再温和指出差距与改进抓手」的鼓励式结构。\n\n"
                f"规则：{empty_rule}\n\n"
                "【考核指标列名、目标列/实际列与权重分配】\n【员工本周期表现亮点与待改进项】\n"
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

    replacements = {
        "会议纪要与行动项": "银行标准会议纪要",
        "制度条款与职责拆解": "监管新规/制度一线指南",
    }
    preset_map = {
        title: (order, title, subtitle, tile_type, icon, category, payload)
        for order, (title, subtitle, tile_type, icon, category, payload) in enumerate(presets)
    }

    existing_presets = (
        db.query(WorkbenchTile)
        .filter(WorkbenchTile.owner_emp_no.is_(None))
        .all()
    )
    by_title = {tile.title: tile for tile in existing_presets}
    now = datetime.utcnow()

    for old_title, new_title in replacements.items():
        if old_title in by_title and new_title not in by_title and new_title in preset_map:
            tile = by_title.pop(old_title)
            _, _, subtitle, tile_type, icon, category, payload = preset_map[new_title]
            tile.title = new_title
            tile.subtitle = subtitle
            tile.tile_type = tile_type
            tile.icon = icon
            tile.category = category
            tile.payload = payload
            tile.is_public = True
            tile.updated_at = now
            by_title[new_title] = tile

    for order, (title, subtitle, tile_type, icon, category, payload) in enumerate(presets):
        if title not in by_title:
            db.add(
                WorkbenchTile(
                    owner_emp_no=None,
                    owner_name=None,
                    title=title,
                    subtitle=subtitle,
                    tile_type=tile_type,
                    icon=icon,
                    category=category,
                    payload=payload,
                    sort_order=order,
                    is_enabled=True,
                    is_public=True,
                )
            )


def parse_bootstrap_admin_emp_nos() -> list[str]:
    return [item.strip() for item in (settings.ADMIN_BOOTSTRAP_EMP_NOS or "").split(",") if item.strip()]


def ensure_bootstrap_admins(db: Session, emp_no_only: str | None = None) -> None:
    """确保 ADMIN_BOOTSTRAP_EMP_NOS 中的在职员工自动拥有 super_admin 权限（防锁死兜底）"""
    targets = set(parse_bootstrap_admin_emp_nos())
    if not targets:
        return
    if emp_no_only is not None:
        if emp_no_only not in targets:
            return
        targets = {emp_no_only}

    for emp_no in sorted(targets):
        emp = db.query(Employee).filter(Employee.emp_no == emp_no, Employee.is_active.is_(True)).first()
        if not emp:
            continue
        existing = db.query(AdminUser).filter(
            (AdminUser.emp_no == emp_no) | (AdminUser.username == emp_no)
        ).first()
        if existing:
            if existing.emp_no != emp_no:
                existing.emp_no = emp_no
            if existing.role != "super_admin":
                existing.role = "super_admin"
            if not existing.is_active:
                existing.is_active = True
            if not existing.display_name and emp.name:
                existing.display_name = emp.name
        else:
            db.add(
                AdminUser(
                    username=emp_no,
                    emp_no=emp_no,
                    display_name=emp.name or emp_no,
                    password_hash="",
                    role="super_admin",
                    is_active=True,
                )
            )
    db.flush()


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
    # 平滑增量列迁移：兼容旧库补充 employees 字段与 workbench_tiles 共享/点赞/统计字段
    with engine.begin() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(employees)").fetchall()}
        if cols:
            emp_migrations = (
                ("hub_sync_status", "ALTER TABLE employees ADD COLUMN hub_sync_status VARCHAR(32) NOT NULL DEFAULT 'synced'"),
                ("dept_code", "ALTER TABLE employees ADD COLUMN dept_code VARCHAR(32)"),
                ("job_title", "ALTER TABLE employees ADD COLUMN job_title VARCHAR(128)"),
                ("seclevel", "ALTER TABLE employees ADD COLUMN seclevel VARCHAR(16)"),
            )
            for col_name, ddl in emp_migrations:
                if col_name not in cols:
                    conn.exec_driver_sql(ddl)
            conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_employees_dept_code ON employees (dept_code)")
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
        article_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(articles)").fetchall()}
        if article_cols:
            article_migrations = (
                ("review_status", "ALTER TABLE articles ADD COLUMN review_status VARCHAR(32) NOT NULL DEFAULT 'published'"),
                ("author_emp_no", "ALTER TABLE articles ADD COLUMN author_emp_no VARCHAR(64)"),
                ("review_comment", "ALTER TABLE articles ADD COLUMN review_comment TEXT"),
            )
            for col_name, ddl in article_migrations:
                if col_name not in article_cols:
                    conn.exec_driver_sql(ddl)
        token_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(user_tokens)").fetchall()}
        if token_cols:
            token_migrations = (
                ("unlimited_quota", "ALTER TABLE user_tokens ADD COLUMN unlimited_quota BOOLEAN NOT NULL DEFAULT 1"),
                ("token_quota", "ALTER TABLE user_tokens ADD COLUMN token_quota BIGINT"),
            )
            for col_name, ddl in token_migrations:
                if col_name not in token_cols:
                    conn.exec_driver_sql(ddl)
        article_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(articles)").fetchall()}
        if article_cols and "reviewed_by" not in article_cols:
            conn.exec_driver_sql("ALTER TABLE articles ADD COLUMN reviewed_by VARCHAR(64)")
        admin_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(admin_users)").fetchall()}
        if admin_cols:
            if "emp_no" not in admin_cols:
                conn.exec_driver_sql("ALTER TABLE admin_users ADD COLUMN emp_no VARCHAR(64)")
            if "display_name" not in admin_cols:
                conn.exec_driver_sql("ALTER TABLE admin_users ADD COLUMN display_name VARCHAR(64) NOT NULL DEFAULT ''")
            conn.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS ix_admin_users_emp_no ON admin_users (emp_no)")
            # 存量管理员旧 role='admin' 平滑归一化为 'super_admin'
            conn.exec_driver_sql("UPDATE admin_users SET role = 'super_admin' WHERE role = 'admin' OR role IS NULL OR role = ''")
        # 审计日志表 append-only 防删改触发器（幂等创建）
        audit_cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(audit_logs)").fetchall()}
        if audit_cols:
            conn.exec_driver_sql(
                """
                CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_update
                BEFORE UPDATE ON audit_logs
                BEGIN
                    SELECT RAISE(ABORT, 'audit_logs is append-only');
                END
                """
            )
            conn.exec_driver_sql(
                """
                CREATE TRIGGER IF NOT EXISTS trg_audit_logs_no_delete
                BEFORE DELETE ON audit_logs
                BEGIN
                    SELECT RAISE(ABORT, 'audit_logs is append-only');
                END
                """
            )
    db: Session = SessionLocal()
    try:
        # 1. 初始化默认应急管理员（无 emp_no，break-glass 兜底）
        admin = db.query(AdminUser).filter(AdminUser.username == settings.INIT_ADMIN_USERNAME).first()
        if not admin:
            admin = AdminUser(
                username=settings.INIT_ADMIN_USERNAME,
                emp_no=None,
                display_name="应急超级管理员",
                password_hash=hash_password(settings.INIT_ADMIN_PASSWORD),
                role="super_admin",
                is_active=True
            )
            db.add(admin)
            logger.info(f"已创建默认超级管理员: {settings.INIT_ADMIN_USERNAME}")
        elif admin.role == "admin" or not admin.role:
            admin.role = "super_admin"
        ensure_bootstrap_admins(db)

        # 2. 初始化核心系统设置
        default_settings = [
            ("new_api_base_url", settings.NEW_API_BASE_URL, "new-api 聚合网关 HTTP 地址"),
            ("new_api_access_token", encrypt_secret(settings.NEW_API_ACCESS_TOKEN or ""), "new-api 系统访问令牌 (加密存储)"),
            ("new_api_user_id", str(settings.NEW_API_USER_ID), "new-api 服务账号 User ID"),
            ("default_provider_id", settings.DEFAULT_PROVIDER_ID, "客户端 Provider ID 标识"),
            ("default_provider_name", settings.DEFAULT_PROVIDER_NAME, "客户端模型供应商显示名称"),
            ("default_agent_model", settings.DEFAULT_AGENT_MODEL, "客户端默认 Agent 编程/分析模型"),
            ("mcp_permission_reviewers", settings.MCP_PERMISSION_REVIEWERS, "MCP 权限审批通知工号（逗号分隔）"),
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
