"""Persistent local operator keys so the admin portal can auto-fill Settings."""

from __future__ import annotations

import json
import logging
import secrets
from pathlib import Path
from typing import Any, Dict, Optional

from ..core.config import settings

logger = logging.getLogger("holycow.operator_keys")


class OperatorKeyService:
    def __init__(self, file_path: Optional[Path] = None) -> None:
        self.file_path = Path(file_path or settings.OPERATOR_KEYS_FILE)

    def _load_file(self) -> Dict[str, str]:
        if not self.file_path.exists():
            return {}
        try:
            raw = json.loads(self.file_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return {
                    "api_key": str(raw.get("api_key") or "").strip(),
                    "super_admin_key": str(raw.get("super_admin_key") or "").strip(),
                }
        except Exception as exc:
            logger.warning("Failed reading operator keys: %s", exc)
        return {}

    def _save_file(self, payload: Dict[str, str]) -> None:
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        self.file_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def ensure(self) -> Dict[str, Any]:
        env_api = next(iter(settings.GLOBAL_API_KEYS), "") or str(settings.GLOBAL_API_KEY or "").strip()
        env_super = next(iter(settings.SUPER_ADMIN_KEYS), "")
        stored = self._load_file()

        api_key = env_api or stored.get("api_key") or f"hc_global_{secrets.token_urlsafe(18)}"
        super_key = env_super or stored.get("super_admin_key") or f"hc_super_{secrets.token_urlsafe(18)}"

        persist = {
            "api_key": stored.get("api_key") or ("" if env_api else api_key),
            "super_admin_key": stored.get("super_admin_key") or ("" if env_super else super_key),
        }
        if not persist["api_key"]:
            persist["api_key"] = api_key if not env_api else persist["api_key"]
        if not persist["super_admin_key"]:
            persist["super_admin_key"] = super_key if not env_super else persist["super_admin_key"]
        if not env_api:
            persist["api_key"] = api_key
        if not env_super:
            persist["super_admin_key"] = super_key
        if persist.get("api_key") or persist.get("super_admin_key"):
            self._save_file({
                "api_key": persist.get("api_key") or stored.get("api_key") or "",
                "super_admin_key": persist.get("super_admin_key") or stored.get("super_admin_key") or "",
            })

        if api_key:
            settings.GLOBAL_API_KEYS.add(api_key)
        if super_key:
            settings.SUPER_ADMIN_KEYS.add(super_key)

        return {
            "api_key": api_key,
            "super_admin_key": super_key,
            "api_key_source": "env" if env_api else "generated",
            "super_admin_source": "env" if env_super else "generated",
        }


operator_key_service = OperatorKeyService()
