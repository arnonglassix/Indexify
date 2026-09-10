"""Unit tests for company user management, RBAC, password hashing, and tenant isolation."""

import json
import pathlib

import pytest
from backend.schemas.user import CompanyUserCreate, CompanyUserUpdate, UserRole
from backend.services.user_service import company_user_service, hash_password, verify_password


def test_password_hashing_and_verification():
    raw_pass = "SuperSecret2028!"
    pwd_hash, salt = hash_password(raw_pass)

    assert pwd_hash != raw_pass
    assert len(salt) == 32  # 16 bytes hex
    assert verify_password(raw_pass, pwd_hash, salt) is True
    assert verify_password("WrongPassword", pwd_hash, salt) is False


def test_company_user_creation_and_tenant_isolation(tmp_path):
    company_user_service.base_dir = str(tmp_path)
    company_user_service._cache.clear()

    # Create user in Company A (e.g. assuta)
    user_a = company_user_service.create_user(
        company_id="assuta",
        payload=CompanyUserCreate(
            email="dr.cohen@assuta.co.il",
            full_name="ד״ר כהן",
            password="Password123!",
            role=UserRole.OWNER,
        ),
    )
    assert user_a.company_id == "assuta"
    assert user_a.role == UserRole.OWNER
    assert user_a.email == "dr.cohen@assuta.co.il"

    # Create user in Company B (e.g. toyota_parts)
    user_b = company_user_service.create_user(
        company_id="toyota_parts",
        payload=CompanyUserCreate(
            email="manager@toyota.co.il",
            full_name="ישראל ישראלי",
            password="Password123!",
            role=UserRole.CATALOG_EDITOR,
        ),
    )
    assert user_b.company_id == "toyota_parts"

    # Verify Strict Isolation: Company A must not see Company B users
    users_assuta = company_user_service.list_users("assuta")
    assert len(users_assuta) == 1
    assert users_assuta[0].email == "dr.cohen@assuta.co.il"

    users_toyota = company_user_service.list_users("toyota_parts")
    assert len(users_toyota) == 1
    assert users_toyota[0].email == "manager@toyota.co.il"

    # Verify authentication per company
    auth_ok = company_user_service.authenticate("assuta", "dr.cohen@assuta.co.il", "Password123!")
    assert auth_ok is not None
    assert auth_ok.full_name == "ד״ר כהן"

    # Cannot authenticate against wrong company
    auth_wrong_company = company_user_service.authenticate("toyota_parts", "dr.cohen@assuta.co.il", "Password123!")
    assert auth_wrong_company is None


def test_user_update_and_deactivation(tmp_path):
    company_user_service.base_dir = str(tmp_path)
    company_user_service._cache.clear()

    user = company_user_service.create_user(
        company_id="gamida_safety",
        payload=CompanyUserCreate(
            email="safety@gamida.co.il",
            full_name="רונן כהן",
            password="Pass2028!X",
            role=UserRole.CATALOG_EDITOR,
        ),
    )

    # Promote to admin and deactivate
    updated = company_user_service.update_user(
        company_id="gamida_safety",
        user_id=user.user_id,
        payload=CompanyUserUpdate(role=UserRole.ADMIN, active=False),
    )
    assert updated.role == UserRole.ADMIN
    assert updated.active is False

    # Deactivated user cannot authenticate
    auth = company_user_service.authenticate("gamida_safety", "safety@gamida.co.il", "Pass2028!")
    assert auth is None


def test_tenant_users_reload_after_the_file_changes_on_disk(tmp_path):
    """Parsed tenant users are cached per request. A revocation written to the file
    must never keep serving the previous copy, or a disabled user would stay valid."""
    company_user_service.base_dir = str(tmp_path)
    company_user_service._cache.clear()
    company_user_service._cache_stamp.clear()

    user = company_user_service.create_user(
        "acme",
        CompanyUserCreate(
            email="revoke.me@acme.example",
            full_name="Revoke Me",
            password="Password123!",
            role=UserRole.VIEWER,
        ),
    )
    assert company_user_service.get_user("acme", user.user_id).active is True

    # Rewrite the file the way another writer would, bypassing the service cache.
    path = pathlib.Path(company_user_service._get_tenant_file("acme"))
    records = json.loads(path.read_text(encoding="utf-8"))
    for record in records:
        record["active"] = False
        record["full_name"] = "Revoked By An External Writer"
    path.write_text(json.dumps(records), encoding="utf-8")

    reloaded = company_user_service.get_user("acme", user.user_id)
    assert reloaded.active is False
    assert reloaded.full_name == "Revoked By An External Writer"


def test_tenant_users_file_created_later_is_picked_up(tmp_path):
    """A missing file must not be cached as an empty tenant."""
    company_user_service.base_dir = str(tmp_path)
    company_user_service._cache.clear()
    company_user_service._cache_stamp.clear()

    assert company_user_service.list_users("late") == []
    created = company_user_service.create_user(
        "late",
        CompanyUserCreate(
            email="first@late.example",
            full_name="First Owner",
            password="Password123!",
            role=UserRole.OWNER,
        ),
    )
    assert [u.user_id for u in company_user_service.list_users("late")] == [created.user_id]
