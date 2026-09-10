"""User and authentication schemas for multi-tenant company isolation."""

import enum
from typing import Optional
from pydantic import BaseModel, EmailStr, Field


class UserRole(str, enum.Enum):
    OWNER = "owner"
    ADMIN = "admin"
    CATALOG_EDITOR = "catalog_editor"
    VIEWER = "viewer"


class CompanyUserRecord(BaseModel):
    user_id: str
    company_id: str
    email: str
    full_name: str
    role: UserRole = UserRole.CATALOG_EDITOR
    active: bool = True
    created_at: int
    updated_at: int
    last_login_at: Optional[int] = None


class CompanyUserCreate(BaseModel):
    email: str
    full_name: str
    password: str = Field(min_length=10, max_length=128)
    role: UserRole = UserRole.CATALOG_EDITOR
    active: bool = True


class CompanyUserUpdate(BaseModel):
    full_name: Optional[str] = None
    role: Optional[UserRole] = None
    active: Optional[bool] = None
    password: Optional[str] = Field(default=None, min_length=10, max_length=128)


class CompanyLoginRequest(BaseModel):
    company_id: str = Field(min_length=1, max_length=128)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class CompanyLoginResponse(BaseModel):
    ok: bool
    token: str
    user: CompanyUserRecord
    message: str = ""
