"""User and authentication schemas for multi-tenant company isolation."""

import enum
from typing import List, Optional
from pydantic import BaseModel, EmailStr, Field, field_validator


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
    # The user's own actions, and the sources they are limited to. None means the
    # role's actions, and every source.
    permissions: Optional[List[str]] = None
    sources: Optional[List[str]] = None
    # What the user may actually do once the role is applied.
    actions: List[str] = Field(default_factory=list)


class _AccessFields(BaseModel):
    permissions: Optional[List[str]] = None
    sources: Optional[List[str]] = None

    @field_validator("permissions")
    @classmethod
    def _known_permissions(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        from ..services.permissions import clean_actions
        return clean_actions(value)

    @field_validator("sources")
    @classmethod
    def _source_names(cls, value: Optional[List[str]]) -> Optional[List[str]]:
        from ..services.permissions import clean_sources
        return clean_sources(value)


class CompanyUserCreate(_AccessFields):
    email: str
    full_name: str
    password: str = Field(min_length=10, max_length=128)
    role: UserRole = UserRole.CATALOG_EDITOR
    active: bool = True


class CompanyUserUpdate(_AccessFields):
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
