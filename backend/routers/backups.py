"""Authenticated application backup management."""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from typing import Literal

from ..services.backup_service import backup_service, BackupError
from ..services.cloud_backup_service import cloud_backup_service

router = APIRouter(tags=['Backups'])


class CreateBackup(BaseModel):
    mode: Literal['configuration', 'data'] = 'configuration'


class CloudConfig(BaseModel):
    enabled: bool = False
    remote: str = Field(default='', max_length=100)
    folder: str = Field(default='holycow-backups', max_length=250)
    interval_hours: int = Field(default=24, ge=1, le=168)
    mode: Literal['configuration', 'data'] = 'data'


def scope(request):
    cid = request.path_params.get('company_id', '')
    if not cid and not request.state.principal.is_operator:
        raise HTTPException(403, 'Operator credentials are required')
    return cid


def call(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except BackupError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(503, 'Backup operation failed. Check storage, archive integrity and service availability.') from exc


@router.get('/v1/admin/backups')
@router.get('/v1/admin/companies/{company_id}/backups')
def history(request: Request):
    return {'ok': True, 'items': call(backup_service.history, scope(request))}


@router.post('/v1/admin/backups')
@router.post('/v1/admin/companies/{company_id}/backups')
def create(request: Request, payload: CreateBackup):
    return call(backup_service.create, scope(request), payload.mode, str(request.base_url).rstrip('/'))


@router.get('/v1/admin/backups/cloud')
def cloud_settings(request: Request):
    scope(request)
    try:
        remotes, error = cloud_backup_service.remotes(), None
    except BackupError as exc:
        remotes, error = [], str(exc)
    return {'config': cloud_backup_service.config(), 'status': cloud_backup_service.status(),
            'next_run_at': cloud_backup_service.due_at(), 'remotes': remotes, 'connection_error': error}


@router.put('/v1/admin/backups/cloud')
def save_cloud(request: Request, payload: CloudConfig):
    scope(request)
    return call(cloud_backup_service.save, payload.model_dump())


@router.post('/v1/admin/backups/cloud/test')
def test_cloud(request: Request, payload: CloudConfig):
    scope(request)
    return call(cloud_backup_service.test_connection, payload.model_dump())


@router.post('/v1/admin/backups/cloud/run')
def run_cloud(request: Request):
    scope(request)
    return call(cloud_backup_service.launch)


@router.get('/v1/admin/backups/{backup_id}/download')
@router.get('/v1/admin/companies/{company_id}/backups/{backup_id}/download')
def download(request: Request, backup_id: str):
    path = call(backup_service.resolve, backup_id, scope(request))
    return FileResponse(path, media_type='application/zip', filename=f'holycow-{backup_id}.zip',
                        headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})


@router.post('/v1/admin/backups/{backup_id}/verify')
@router.post('/v1/admin/companies/{company_id}/backups/{backup_id}/verify')
def verify_backup(request: Request, backup_id: str):
    return call(backup_service.verify_backup, backup_id, scope(request))
