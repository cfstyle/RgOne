from __future__ import annotations
import json
import os
import uuid
from secrets import compare_digest
from typing import Annotated, List, Literal, Optional
from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.orm import Session
from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.datetime_utils import to_utc_iso
from backend.app.api.deps import get_current_admin, require_operator_or_super
from backend.app.services.audit_service import AuditService
from backend.app.models.article import Article
from backend.app.models.admin_user import AdminUser
from backend.app.models.employee import Employee

router = APIRouter(tags=["案例广场与实践文章"])

ALLOWED_IMG_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"}


class ArticleCreateUpdate(BaseModel):
    title: str = Field(..., min_length=1, max_length=256)
    summary: Optional[str] = Field(None, max_length=512)
    category: str = Field("入门指南", max_length=64)
    tags: Optional[List[str]] = None
    content_md: str
    author_name: str = "AI 赋能工作组"
    is_pinned: bool = False
    is_published: bool = True


class InternalArticleSubmit(BaseModel):
    emp_no: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
    summary: Optional[str] = Field(None, max_length=512)
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    category: str = Field("实战案例", max_length=64)
    tags: Optional[List[str]] = None


class ArticleReviewRequest(BaseModel):
    action: Literal["approve", "reject"]
    comment: Optional[str] = Field(None, max_length=1000)


@router.get("/articles", summary="公开文章列表")
def list_articles(
    category: Optional[str] = Query(None),
    keyword: Optional[str] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(12, ge=1, le=50),
    db: Session = Depends(get_db)
):
    query = db.query(Article).filter(
        Article.is_published.is_(True),
        Article.review_status == "published",
    )
    if category:
        query = query.filter(Article.category == category)
    if keyword:
        kw = f"%{keyword.strip()}%"
        query = query.filter((Article.title.ilike(kw)) | (Article.summary.ilike(kw)))

    total = query.count()
    records = query.order_by(Article.is_pinned.desc(), Article.id.desc()).offset((page - 1) * page_size).limit(page_size).all()

    items = []
    for a in records:
        try:
            tags_list = json.loads(a.tags) if a.tags else []
        except Exception:
            tags_list = []

        items.append({
            "id": a.id,
            "title": a.title,
            "summary": a.summary,
            "category": a.category,
            "tags": tags_list,
            "author_name": a.author_name,
            "view_count": a.view_count,
            "is_pinned": a.is_pinned,
            "created_at": to_utc_iso(a.created_at),
        })

    return {
        "success": True,
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": items,
    }


@router.get("/articles/{article_id}", summary="文章正文详情")
def get_article_detail(article_id: int, db: Session = Depends(get_db)):
    a = (
        db.query(Article)
        .filter(
            Article.id == article_id,
            Article.is_published.is_(True),
            Article.review_status == "published",
        )
        .first()
    )
    if not a:
        raise HTTPException(status_code=404, detail="文章不存在或已下线")

    # 递增阅读量
    a.view_count += 1
    db.commit()

    try:
        tags_list = json.loads(a.tags) if a.tags else []
    except Exception:
        tags_list = []

    return {
        "success": True,
        "data": {
            "id": a.id,
            "title": a.title,
            "summary": a.summary,
            "category": a.category,
            "tags": tags_list,
            "content_md": a.content_md,
            "author_name": a.author_name,
            "view_count": a.view_count,
            "is_pinned": a.is_pinned,
            "created_at": to_utc_iso(a.created_at),
        }
    }


@router.post("/articles/internal/submit", status_code=201, summary="内部服务调用：员工通过 DSH 对话投稿至案例广场")
def internal_submit_article(
    data: InternalArticleSubmit,
    x_internal_secret: Optional[str] = Header(None, alias="X-Internal-Secret"),
    db: Session = Depends(get_db),
):
    expected = (settings.CAPABILITY_HUB_INTERNAL_SECRET or "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="未配置 CAPABILITY_HUB_INTERNAL_SECRET")
    if not x_internal_secret or not compare_digest(x_internal_secret.strip(), expected):
        raise HTTPException(status_code=403, detail="内部鉴权密钥无效")

    emp = db.query(Employee).filter(Employee.emp_no == data.emp_no).first()
    author_name = (emp.name.strip() if emp and emp.name else "") or data.emp_no
    clean_tags = [str(tag).strip() for tag in (data.tags or []) if str(tag).strip()][:10]

    new_art = Article(
        title=data.title,
        summary=data.summary.strip() if data.summary else None,
        category=(data.category or "实战案例").strip() or "实战案例",
        tags=json.dumps(clean_tags, ensure_ascii=False),
        content_md=data.content,
        author_emp_no=data.emp_no,
        author_name=author_name,
        is_pinned=False,
        is_published=False,
        review_status="pending",
    )
    db.add(new_art)
    db.commit()
    db.refresh(new_art)
    return {"id": new_art.id, "title": new_art.title, "review_status": "pending"}


# ---------------------- 管理员文章管理接口 ----------------------

@router.get("/admin/articles", summary="管理员获取所有文章 (含草稿与待审核)")
def admin_list_articles(
    page: int = Query(1, ge=1),
    page_size: int = Query(15, ge=1, le=100),
    keyword: Optional[str] = Query(None),
    review_status: Optional[str] = Query(None),
    admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    query = db.query(Article)
    if keyword:
        kw = f"%{keyword.strip()}%"
        query = query.filter((Article.title.ilike(kw)) | (Article.category.ilike(kw)) | (Article.author_name.ilike(kw)))
    if review_status and review_status != "all":
        query = query.filter(Article.review_status == review_status)

    total = query.count()
    pending_count = db.query(Article).filter(Article.review_status == "pending").count()
    records = query.order_by(Article.is_pinned.desc(), Article.id.desc()).offset((page - 1) * page_size).limit(page_size).all()

    items = []
    for a in records:
        items.append({
            "id": a.id,
            "title": a.title,
            "summary": a.summary,
            "category": a.category,
            "author_emp_no": a.author_emp_no,
            "author_name": a.author_name,
            "view_count": a.view_count,
            "is_pinned": a.is_pinned,
            "is_published": a.is_published,
            "review_status": a.review_status,
            "review_comment": a.review_comment,
            "created_at": to_utc_iso(a.created_at),
        })

    return {"success": True, "total": total, "pending_count": pending_count, "items": items}


@router.get("/admin/articles/{article_id}", summary="管理员获取文章完整详情 (含待审核)")
def admin_get_article_detail(
    article_id: int,
    admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    a = db.query(Article).filter(Article.id == article_id).first()
    if not a:
        raise HTTPException(status_code=404, detail="文章未找到")
    try:
        tags_list = json.loads(a.tags) if a.tags else []
    except Exception:
        tags_list = []
    return {
        "success": True,
        "data": {
            "id": a.id,
            "title": a.title,
            "summary": a.summary,
            "category": a.category,
            "tags": tags_list,
            "content_md": a.content_md,
            "author_emp_no": a.author_emp_no,
            "author_name": a.author_name,
            "view_count": a.view_count,
            "is_pinned": a.is_pinned,
            "is_published": a.is_published,
            "review_status": a.review_status,
            "review_comment": a.review_comment,
            "created_at": to_utc_iso(a.created_at),
        },
    }


@router.post("/admin/articles/{article_id}/review", summary="管理员审核员工投稿文章")
def admin_review_article(
    article_id: int,
    data: ArticleReviewRequest,
    request: Request,
    admin: AdminUser = Depends(require_operator_or_super),
    db: Session = Depends(get_db),
):
    art = db.query(Article).filter(Article.id == article_id).first()
    if not art:
        raise HTTPException(status_code=404, detail="文章未找到")
    old_status = art.review_status
    if data.action == "approve":
        art.review_status = "published"
        art.is_published = True
    else:
        art.review_status = "rejected"
        art.is_published = False
    art.reviewed_by = admin.emp_no or admin.username
    art.review_comment = data.comment.strip() if data.comment else None
    AuditService.record_admin_action(
        db,
        admin,
        action="article.approve" if data.action == "approve" else "article.reject",
        category="approval",
        target_type="article",
        target_id=str(art.id),
        target_name=art.title,
        detail={
            "before_status": old_status,
            "after_status": art.review_status,
            "comment": art.review_comment,
        },
        request=request,
    )
    db.commit()
    db.refresh(art)
    return {
        "success": True,
        "id": art.id,
        "review_status": art.review_status,
        "reviewed_by": art.reviewed_by,
        "is_published": art.is_published,
        "review_comment": art.review_comment,
    }


@router.post("/admin/articles", summary="管理员发布/创建文章")
def admin_create_article(
    data: ArticleCreateUpdate,
    request: Request,
    admin: AdminUser = Depends(require_operator_or_super),
    db: Session = Depends(get_db)
):
    new_art = Article(
        title=data.title.strip(),
        summary=data.summary.strip() if data.summary else None,
        category=data.category.strip(),
        tags=json.dumps(data.tags or [], ensure_ascii=False),
        content_md=data.content_md,
        author_name=data.author_name.strip() if data.author_name else "AI 赋能工作组",
        is_pinned=data.is_pinned,
        is_published=data.is_published,
        review_status="published",
        reviewed_by=admin.emp_no or admin.username,
    )
    db.add(new_art)
    db.flush()
    AuditService.record_admin_action(
        db,
        admin,
        action="article.create",
        category="content",
        target_type="article",
        target_id=str(new_art.id),
        target_name=new_art.title,
        request=request,
    )
    db.commit()
    db.refresh(new_art)
    return {"success": True, "message": "文章已保存", "id": new_art.id}


@router.put("/admin/articles/{article_id}", summary="管理员更新文章")
def admin_update_article(
    article_id: int,
    data: ArticleCreateUpdate,
    request: Request,
    admin: AdminUser = Depends(require_operator_or_super),
    db: Session = Depends(get_db)
):
    art = db.query(Article).filter(Article.id == article_id).first()
    if not art:
        raise HTTPException(status_code=404, detail="文章未找到")

    art.title = data.title.strip()
    art.summary = data.summary.strip() if data.summary else None
    art.category = data.category.strip()
    art.tags = json.dumps(data.tags or [], ensure_ascii=False)
    art.content_md = data.content_md
    art.author_name = data.author_name.strip()
    art.is_pinned = data.is_pinned
    art.is_published = data.is_published
    if data.is_published:
        art.review_status = "published"

    AuditService.record_admin_action(
        db,
        admin,
        action="article.update",
        category="content",
        target_type="article",
        target_id=str(art.id),
        target_name=art.title,
        request=request,
    )
    db.commit()
    return {"success": True, "message": "文章已更新"}


@router.delete("/admin/articles/{article_id}", summary="管理员删除文章")
def admin_delete_article(
    article_id: int,
    request: Request,
    admin: AdminUser = Depends(require_operator_or_super),
    db: Session = Depends(get_db)
):
    art = db.query(Article).filter(Article.id == article_id).first()
    if not art:
        raise HTTPException(status_code=404, detail="文章未找到")

    title_snap = art.title
    db.delete(art)
    AuditService.record_admin_action(
        db,
        admin,
        action="article.delete",
        category="content",
        target_type="article",
        target_id=str(article_id),
        target_name=title_snap,
        request=request,
    )
    db.commit()
    return {"success": True, "message": "文章已删除"}


@router.post("/admin/articles/upload-image", summary="上传案例文章配图 (本地持久化托管)")
async def upload_article_image(
    file: UploadFile = File(...),
    admin: AdminUser = Depends(require_operator_or_super)
):
    """
    保存本地图片至 data/storage/images/
    返回供 Markdown 调用的相对路径 /api/v1/static/images/{filename}
    """
    orig_name = file.filename or "image.png"
    ext = os.path.splitext(orig_name)[1].lower()

    if ext not in ALLOWED_IMG_EXTS:
        raise HTTPException(
            status_code=400,
            detail=f"仅支持图片格式: {', '.join(sorted(ALLOWED_IMG_EXTS))}"
        )

    stored_name = f"{uuid.uuid4().hex}{ext}"
    dest_path = settings.resolved_images_dir / stored_name

    content = await file.read()
    with open(dest_path, "wb") as f_out:
        f_out.write(content)

    image_url = f"/api/v1/static/images/{stored_name}"
    return {
        "success": True,
        "message": "图片上传成功",
        "url": image_url,
        "original_filename": orig_name
    }
