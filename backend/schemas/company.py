"""Company schemas for multi-tenant isolation."""

from typing import List, Optional
from pydantic import BaseModel, Field


class CompanySecurityConfig(BaseModel):
    api_keys: List[str] = Field(default_factory=list)
    ip_allowlist_enabled: bool = False
    ip_allowlist: List[str] = Field(default_factory=list)


class CompanyRecord(BaseModel):
    company_id: str
    company_name: str
    domain_type: str = "general"
    description: Optional[str] = ""
    contact_email: Optional[str] = ""
    vendors: List[str] = Field(default_factory=list)
    admin_keys: List[str] = Field(default_factory=list)
    api_keys: List[str] = Field(default_factory=list)
    ip_allowlist_enabled: bool = False
    ip_allowlist: List[str] = Field(default_factory=list)
    metadata: Optional[dict] = None
    data_types: Optional[List[str]] = None
    updated_at: Optional[int] = None
    created_at: Optional[int] = None


class CompanyUpsertRequest(BaseModel):
    company_id: Optional[str] = None
    company_name: Optional[str] = None
    name: Optional[str] = None
    domain_type: Optional[str] = None
    description: Optional[str] = None
    contact_email: Optional[str] = None
    vendors: Optional[List[str]] = None
    admin_keys: Optional[List[str]] = None
    api_keys: Optional[List[str]] = None
    ip_allowlist_enabled: Optional[bool] = None
    ip_allowlist: Optional[List[str]] = None
    metadata: Optional[dict] = None
    # "catalog", "content", or both. Unset keeps what the company already has.
    data_types: Optional[List[str]] = None


class SecurityUpdateRequest(BaseModel):
    ip_allowlist_enabled: Optional[bool] = None
    ip_allowlist: Optional[List[str]] = None
    api_keys: Optional[List[str]] = None


class CompanyFeatureFlags(BaseModel):
    crawling_enabled: bool = True
    smart_ai_enabled: bool = True
    vector_search_enabled: bool = True
    glassix_mcp_enabled: bool = True
    auth_crawling_enabled: bool = True
    auto_healing_enabled: bool = True
    drift_alert_pct: float = 30.0


class CompanyCrawlSchedule(BaseModel):
    company_id: str
    schedule_enabled: bool = False
    trigger_type: str = "daily"  # "daily", "interval", "weekly", "custom"
    time_of_day: str = "02:00"   # HH:MM in 24h
    interval_hours: int = 24     # e.g., 6, 12, 24
    days_of_week: List[str] = Field(default_factory=lambda: ["sun", "mon", "tue", "wed", "thu"])
    cron_expression: Optional[str] = "0 2 * * *"
    mode: str = "crawl-sync"     # "crawl" or "crawl-sync"
    max_pages: int = 1200
    max_depth: int = 4
    force_playwright: bool = False
    sync_to_glassix: bool = True
    last_run_at: Optional[int] = None
    last_run_status: Optional[str] = "idle"
    next_run_at: Optional[int] = None
    updated_at: Optional[int] = None


class CompanyCrawlScheduleSaveRequest(BaseModel):
    schedule_enabled: bool = False
    trigger_type: str = "daily"
    time_of_day: str = "02:00"
    interval_hours: int = 24
    days_of_week: Optional[List[str]] = None
    cron_expression: Optional[str] = None
    mode: str = "crawl-sync"
    max_pages: int = 1200
    max_depth: int = 4
    force_playwright: bool = False
    sync_to_glassix: bool = True


class CompanyCrawlTriggerResponse(BaseModel):
    ok: bool
    company_id: str
    message: str
    job_id: str
    triggered_at: int
    mode: str

