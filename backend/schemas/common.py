"""Common response schemas."""

from typing import Any, Optional, TypeVar
from pydantic import BaseModel

T = TypeVar("T")


class BaseResponse(BaseModel):
    ok: bool = True
    request_id: Optional[str] = None


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Optional[Any] = None


class ErrorResponse(BaseModel):
    ok: bool = False
    error: ErrorDetail
    request_id: Optional[str] = None
