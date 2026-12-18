"""管理端 JSON 接口的请求 / 响应模型。"""

from pydantic import BaseModel, Field


class AdminLoginRequest(BaseModel):
    phone: str = Field(..., min_length=6, max_length=32)
    password: str = Field(..., min_length=1, max_length=64)


class AdminMemberBrief(BaseModel):
    id: int
    name: str


class AdminLoginResponse(BaseModel):
    member: AdminMemberBrief


class AdminMeResponse(BaseModel):
    id: int
    name: str
    unread: int
