"""Company user management and authentication service with tenant isolation."""

import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

from ..core.config import settings

from ..schemas.user import (
    CompanyUserCreate,
    CompanyUserRecord,
    CompanyUserUpdate,
    UserRole,
)

logger = logging.getLogger("gamida.backend.user_service")

PBKDF2_ITERATIONS = 600_000


def hash_password(password: str, salt: Optional[str] = None, iterations: int = PBKDF2_ITERATIONS) -> Tuple[str, str]:
    """Hashes a password using PBKDF2-HMAC-SHA256 with a unique salt."""
    if not salt:
        salt = secrets.token_hex(16)
    hashed = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    ).hex()
    return hashed, salt


def verify_password(password: str, hashed: str, salt: str, iterations: int = PBKDF2_ITERATIONS) -> bool:
    """Verifies a password against the stored PBKDF2 hash using constant-time comparison."""
    test_hash, _ = hash_password(password, salt, iterations)
    return hmac.compare_digest(test_hash, hashed)


class CompanyUserService:
    def __init__(self, base_dir: str = "") -> None:
        self.base_dir = base_dir or os.path.join(str(settings.STATE_ROOT), "companies_users")
        os.makedirs(self.base_dir, exist_ok=True)
        self._lock = threading.RLock()
        # In-memory index: company_id -> dict of user_id -> user_dict
        self._cache: Dict[str, Dict[str, Dict[str, Any]]] = {}
        # company_id -> (mtime_ns, size) of the file each cache entry was built from.
        self._cache_stamp: Dict[str, Tuple[int, int]] = {}

    def _normalize_id(self, val: str) -> str:
        from ..core.security import normalize_company_scope
        return normalize_company_scope(val)

    def _get_tenant_file(self, company_id: str) -> str:
        cid = self._normalize_id(company_id)
        return os.path.join(self.base_dir, f"{cid}_users.json")

    def _file_stamp(self, file_path: str) -> Optional[Tuple[int, int]]:
        try:
            stat = os.stat(file_path)
        except OSError:
            return None
        return (stat.st_mtime_ns, stat.st_size)

    def _load_tenant_users(self, company_id: str) -> Dict[str, Dict[str, Any]]:
        cid = self._normalize_id(company_id)
        file_path = self._get_tenant_file(cid)
        # Session validation reads this file several times per request, so reuse the
        # parsed copy while the file on disk is unchanged. A missing file is never
        # served from cache, so creating one later is picked up immediately.
        stamp = self._file_stamp(file_path)
        if stamp is not None and cid in self._cache and self._cache_stamp.get(cid) == stamp:
            return self._cache[cid]
        users = {}
        if os.path.exists(file_path):
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        for u in data:
                            uid = u.get("user_id")
                            if uid:
                                users[uid] = u
            except Exception as exc:
                logger.error("Failed loading tenant users for %s: %s", cid, exc)

        self._cache[cid] = users
        self._cache_stamp[cid] = stamp
        return users

    def _save_tenant_users(self, company_id: str) -> None:
        cid = self._normalize_id(company_id)
        users = self._cache.get(cid, {})
        file_path = self._get_tenant_file(cid)
        os.makedirs(os.path.dirname(file_path), exist_ok=True)
        from pathlib import Path
        from .catalog_storage import atomic_json
        atomic_json(Path(file_path), list(users.values()))
        # The cache already holds exactly what was written, so re-stamp it rather
        # than forcing the next reader to parse the file again.
        self._cache_stamp[cid] = self._file_stamp(file_path)

    def list_users(self, company_id: str) -> List[CompanyUserRecord]:
        cid = self._normalize_id(company_id)
        with self._lock:
            users_map = self._load_tenant_users(cid)
            res = []
            for u in users_map.values():
                res.append(
                    CompanyUserRecord(
                        user_id=u["user_id"],
                        company_id=u["company_id"],
                        email=u["email"],
                        full_name=u["full_name"],
                        role=UserRole(u.get("role", "viewer")),
                        active=u.get("active", True),
                        created_at=u.get("created_at", 0),
                        updated_at=u.get("updated_at", 0),
                        last_login_at=u.get("last_login_at"),
                    )
                )
            return sorted(res, key=lambda x: x.created_at)

    def get_user(self, company_id: str, user_id: str) -> Optional[CompanyUserRecord]:
        cid = self._normalize_id(company_id)
        with self._lock:
            users_map = self._load_tenant_users(cid)
            u = users_map.get(user_id)
            if not u:
                return None
            return CompanyUserRecord(
                user_id=u["user_id"],
                company_id=u["company_id"],
                email=u["email"],
                full_name=u["full_name"],
                role=UserRole(u.get("role", "viewer")),
                active=u.get("active", True),
                created_at=u.get("created_at", 0),
                updated_at=u.get("updated_at", 0),
                last_login_at=u.get("last_login_at"),
            )

    def create_user(self, company_id: str, payload: CompanyUserCreate) -> CompanyUserRecord:
        cid = self._normalize_id(company_id)
        if not cid:
            raise ValueError("company_id is required")

        email_clean = payload.email.strip().lower()
        if not email_clean or "@" not in email_clean:
            raise ValueError("Valid email is required")

        with self._lock:
            users_map = self._load_tenant_users(cid)
            # Check for duplicate email in this company
            for existing in users_map.values():
                if existing.get("email", "").lower() == email_clean:
                    raise ValueError(f"User with email '{email_clean}' already exists in company '{cid}'")

            now = int(time.time())
            uid = f"usr_{uuid.uuid4().hex[:10]}"
            pwd_hash, salt = hash_password(payload.password)

            user_doc = {
                "user_id": uid,
                "company_id": cid,
                "email": email_clean,
                "full_name": payload.full_name.strip(),
                "role": payload.role.value,
                "active": payload.active,
                "password_hash": pwd_hash,
                "password_salt": salt,
                "password_iterations": PBKDF2_ITERATIONS,
                "created_at": now,
                "updated_at": now,
                "last_login_at": None,
            }
            users_map[uid] = user_doc
            self._save_tenant_users(cid)

            return CompanyUserRecord(
                user_id=uid,
                company_id=cid,
                email=email_clean,
                full_name=user_doc["full_name"],
                role=payload.role,
                active=payload.active,
                created_at=now,
                updated_at=now,
            )

    def update_user(self, company_id: str, user_id: str, payload: CompanyUserUpdate) -> CompanyUserRecord:
        cid = self._normalize_id(company_id)
        with self._lock:
            users_map = self._load_tenant_users(cid)
            user_doc = users_map.get(user_id)
            if not user_doc:
                raise ValueError(f"User '{user_id}' not found in company '{cid}'")

            now = int(time.time())
            if payload.full_name is not None:
                user_doc["full_name"] = payload.full_name.strip()
            if payload.role is not None:
                user_doc["role"] = payload.role.value
            if payload.active is not None:
                user_doc["active"] = payload.active
            if payload.password:
                pwd_hash, salt = hash_password(payload.password)
                user_doc["password_hash"] = pwd_hash
                user_doc["password_salt"] = salt
                user_doc["password_iterations"] = PBKDF2_ITERATIONS

            user_doc["updated_at"] = now
            self._save_tenant_users(cid)
            from .session_service import revoke_user
            revoke_user(cid, user_id)

            return CompanyUserRecord(
                user_id=user_id,
                company_id=cid,
                email=user_doc["email"],
                full_name=user_doc["full_name"],
                role=UserRole(user_doc["role"]),
                active=user_doc["active"],
                created_at=user_doc["created_at"],
                updated_at=now,
                last_login_at=user_doc.get("last_login_at"),
            )

    def delete_user(self, company_id: str, user_id: str) -> bool:
        cid = self._normalize_id(company_id)
        with self._lock:
            users_map = self._load_tenant_users(cid)
            if user_id in users_map:
                del users_map[user_id]
                self._save_tenant_users(cid)
                from .session_service import revoke_user
                revoke_user(cid, user_id)
                return True
            return False

    def authenticate(self, company_id: str, email: str, password: str) -> Optional[CompanyUserRecord]:
        cid = self._normalize_id(company_id)
        email_clean = email.strip().lower()

        with self._lock:
            users_map = self._load_tenant_users(cid)
            for user_doc in users_map.values():
                if user_doc.get("email", "").lower() == email_clean:
                    if not user_doc.get("active", True):
                        return None
                    pwd_hash = user_doc.get("password_hash", "")
                    salt = user_doc.get("password_salt", "")
                    iterations = int(user_doc.get('password_iterations', 100_000))
                    if verify_password(password, pwd_hash, salt, iterations):
                        if iterations < PBKDF2_ITERATIONS:
                            user_doc['password_hash'], user_doc['password_salt'] = hash_password(password)
                            user_doc['password_iterations'] = PBKDF2_ITERATIONS
                        user_doc["last_login_at"] = int(time.time())
                        self._save_tenant_users(cid)
                        return CompanyUserRecord(
                            user_id=user_doc["user_id"],
                            company_id=cid,
                            email=email_clean,
                            full_name=user_doc["full_name"],
                            role=UserRole(user_doc.get("role", "viewer")),
                            active=True,
                            created_at=user_doc["created_at"],
                            updated_at=user_doc["updated_at"],
                            last_login_at=user_doc["last_login_at"],
                        )
            return None


company_user_service = CompanyUserService()
