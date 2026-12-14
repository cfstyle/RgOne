from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, StringConstraints

AccessScope = Literal["intranet", "login"]


class ShareChartItem(BaseModel):
    id: str = Field(..., min_length=1, max_length=128)
    title: str = Field(default="交互式图表", max_length=256)
    option: Dict[str, Any]
    summary: Optional[Dict[str, Any]] = None


class ShareServiceItem(BaseModel):
    id: str = Field(..., min_length=1, max_length=128)
    name: str = Field(..., min_length=1, max_length=128)


class SharePayloadModel(BaseModel):
    question: str = Field(default="", max_length=8000)
    markdown: str = Field(default="")
    charts: List[ShareChartItem] = Field(default_factory=list)
    used_services: List[ShareServiceItem] = Field(default_factory=list)


class ShareCreateRequest(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    payload: SharePayloadModel
    access_scope: AccessScope = "intranet"
    expires_at: Optional[datetime] = None


class ShareUpdateRequest(BaseModel):
    title: Optional[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]] = None
    description: Optional[Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]] = None
    access_scope: Optional[AccessScope] = None
    expires_at: Optional[datetime] = None
    is_revoked: Optional[bool] = None


class ShareSubmitCaseRequest(BaseModel):
    category: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)] = "实战案例"
    tags: Optional[List[str]] = None


class SharePolishChartRef(BaseModel):
    id: str = Field(..., min_length=1, max_length=128)
    title: str = Field(default="", max_length=256)


class SharePolishRequest(BaseModel):
    question: str = Field(default="", max_length=8000)
    markdown: str = Field(..., min_length=1)
    title: str = Field(default="", max_length=128)
    chart_ids: List[str] = Field(default_factory=list)
    charts: List[SharePolishChartRef] = Field(default_factory=list)


class InternalShareCreateRequest(BaseModel):
    emp_no: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    payload: SharePayloadModel
    access_scope: AccessScope = "intranet"
    expires_at: Optional[datetime] = None
