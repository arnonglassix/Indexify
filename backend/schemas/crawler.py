"""Crawler schemas for control and monitoring."""

from typing import Any, Dict, List, Optional, Union
from pydantic import BaseModel, Field


class CrawlerRunRequest(BaseModel):
    mode: str = "crawl"
    vendors: Optional[Union[List[str], str]] = None
    out: Optional[str] = "./out_catalogs"
    sync_to_glassix: bool = False
    company_id: Optional[str] = None
    max_pages: Optional[int] = None
    max_depth: Optional[int] = None
    dashboard: bool = True
    ignore_robots: bool = True
    force_playwright: bool = False
    no_js_fallback: bool = False
    save_html_snapshots: bool = False
    extra_args: Optional[List[str]] = None


class CrawlerControlRequest(BaseModel):
    company_id: Optional[str] = None


class CrawlerStatusResponse(BaseModel):
    running: bool
    paused: bool = False
    stopped: bool = False
    active_company_id: Optional[str] = None
    started_at: Optional[float] = None
    elapsed_sec: Optional[float] = None
    last_exit_code: Optional[int] = None
    last_command: List[str] = Field(default_factory=list)
    log_path: Optional[str] = None
    log_tail: List[str] = Field(default_factory=list)


class CrawlerLogResponse(BaseModel):
    lines: List[str] = Field(default_factory=list)
    has_more: bool = False
