"""Durable interval scheduling and verified uploads through host-configured rclone."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid

from ..core.config import settings

from .backup_service import backup_service, BackupError
from .catalog_storage import atomic_json
from .crawler_process import crawler_lease


class CloudBackupService:
    def __init__(self, backups=backup_service):
        self.backups = backups
        self._stop = threading.Event()
        self._scheduler = None
        self._worker = None
        self._mutex = threading.RLock()

    def _read(self, name, default):
        path = self.backups.root / name
        return json.loads(path.read_text(encoding='utf-8')) if path.exists() else default

    def config(self):
        return self._read('cloud-settings.json', {'enabled': False, 'remote': '', 'folder': 'holycow-backups', 'interval_hours': 24, 'mode': 'data'})

    def status(self):
        status = self._read('cloud-status.json', {'state': 'never', 'next_run_at': None})
        if status.get('state') == 'running':
            try:
                with crawler_lease(self.backups.root / 'cloud-run.lock'):
                    status = self._read('cloud-status.json', status)
                    if status.get('state') == 'running':
                        status.update(state='failed', finished_at=time.time(), error='Backup was interrupted. Local archives are retained; the schedule will retry.')
                        atomic_json(self.backups.root / 'cloud-status.json', status)
            except (BlockingIOError, PermissionError):
                pass
        return status

    def executable(self):
        portable = settings.PROJECT_ROOT / 'runtime_backups' / 'tools' / ('rclone.exe' if os.name == 'nt' else 'rclone')
        path = os.environ.get('BACKUP_RCLONE_EXECUTABLE') or shutil.which('rclone') or str(portable)
        if not path or not Path(path).is_file():
            raise BackupError('rclone is not installed on the backend host. Configure a cloud connection first.')
        return str(path)

    def _command(self, args, timeout=120):
        try:
            result = subprocess.run([self.executable(), *args, '--contimeout', '20s', '--timeout', '60s', '--retries', '2'],
                                    capture_output=True, text=True, encoding='utf-8', timeout=timeout,
                                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except subprocess.TimeoutExpired as exc:
            raise BackupError('Cloud operation timed out; the local backup is retained.') from exc
        # Provider errors may contain tokens or credential-bearing URLs; never return raw output.
        if result.returncode:
            raise BackupError('Cloud operation failed. Check the host cloud connection, permissions and available space.')
        return result.stdout

    def remotes(self):
        # Listing is local, but starting rclone on a busy Windows host can take well over
        # ten seconds; a shorter limit failed the connection test with no remote at fault.
        return [line[:-1] for line in self._command(['listremotes'], timeout=30).splitlines() if re.fullmatch(r'[A-Za-z0-9_-]+:', line)]

    def _validate(self, config):
        remote = str(config.get('remote', ''))
        folder = str(config.get('folder', '')).strip('/')
        if not re.fullmatch(r'[A-Za-z0-9_-]+', remote) or not folder or not re.fullmatch(r'[\w /.-]+', folder) or any(p in {'.', '..', ''} for p in folder.split('/')):
            raise BackupError('Choose a configured remote and a valid relative folder')
        if config.get('mode') not in {'configuration', 'data'} or not 1 <= int(config.get('interval_hours', 24)) <= 168:
            raise BackupError('Invalid mode or interval (1–168 hours)')
        return {**config, 'folder': folder}

    def destination(self, config):
        clean = self._validate(config)
        return f"{clean['remote']}:{clean['folder']}"

    def test_connection(self, config):
        self._validate(config)
        if config['remote'] not in self.remotes():
            raise BackupError('Cloud connection is not configured on this host')
        destination = self.destination(config) + '/connection-check-' + uuid.uuid4().hex + '.txt'
        self.backups.root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='cloud-test-', dir=self.backups.root) as directory:
            probe = Path(directory) / 'probe.txt'
            downloaded = Path(directory) / 'received.txt'
            probe.write_bytes(b'HOLYCOW cloud backup connection check\n')
            try:
                self._command(['copyto', str(probe), destination, '--immutable'])
                self._command(['copyto', destination, str(downloaded)])
                if downloaded.read_bytes() != probe.read_bytes():
                    raise BackupError('Cloud connection verification failed')
            finally:
                # Delete only this test's unique sentinel, never user files or folders.
                try:
                    self._command(['deletefile', destination])
                except BackupError:
                    pass
        return {'ok': True, 'message': 'Cloud write and read access verified.'}

    def save(self, config):
        with self._mutex:
            if config.get('enabled'):
                config = self._validate(config)
                self.test_connection(config)
            config = {k: config[k] for k in ('enabled', 'remote', 'folder', 'interval_hours', 'mode')}
            # Reset due time only for changed schedules; first run starts one interval after saving.
            old = self.config()
            if {k: old.get(k) for k in config} != config:
                config['schedule_started_at'] = time.time()
            else:
                config['schedule_started_at'] = old.get('schedule_started_at', time.time())
            atomic_json(self.backups.root / 'cloud-settings.json', config)
            return config

    def due_at(self, config=None, status=None):
        config, status = config or self.config(), status or self.status()
        if not config.get('enabled'):
            return None
        start = config.get('schedule_started_at', time.time())
        if status.get('state') == 'failed' and status.get('finished_at', 0) >= start:
            return status['finished_at'] + 900
        return max(start, status.get('last_success_at') or 0) + config['interval_hours'] * 3600

    def launch(self):
        with self._mutex:
            if self._worker and self._worker.is_alive():
                raise BackupError('A cloud backup is already running')
            config = self._validate(self.config())
            self.executable()
            self._worker = threading.Thread(target=self.run, args=(config,), daemon=True, name='cloud-backup-upload')
            self._worker.start()
        return {'ok': True, 'state': 'running'}

    def run(self, config=None, scheduled=False):
        self.backups.root.mkdir(parents=True, exist_ok=True)
        try:
            with crawler_lease(self.backups.root / 'cloud-run.lock'):
                if scheduled:
                    config = self.config()
                    due = self.due_at(config)
                    if due is None or due > time.time():
                        return
                self._run(config or self.config())
        except (BlockingIOError, PermissionError):
            # Another backend process owns the run. Never overwrite its status.
            return

    def _run(self, config):
        status = {'state': 'running', 'started_at': time.time(), 'last_success_at': self.status().get('last_success_at')}
        atomic_json(self.backups.root / 'cloud-status.json', status)
        try:
            destination = self.destination(config)
            summary = self.backups.create(mode=config['mode'])
            path = self.backups.resolve(summary['backup_id'])
            status['backup_id'] = summary['backup_id']
            atomic_json(self.backups.root / 'cloud-status.json', status)
            with path.open('rb') as handle:
                digest = hashlib.file_digest(handle, 'sha256').hexdigest()
            sidecar = path.with_suffix('.zip.sha256')
            sidecar.write_text(f'{digest}  {path.name}\n', encoding='utf-8')
            self._command(['copyto', str(path), f'{destination}/{path.name}', '--immutable'], timeout=3600)
            self._command(['copyto', str(sidecar), f'{destination}/{sidecar.name}', '--immutable'], timeout=120)
            # Reading back works even for providers without hashes and encrypted remotes.
            with tempfile.TemporaryDirectory(prefix='cloud-verify-', dir=self.backups.root) as directory:
                downloaded = Path(directory) / path.name
                self._command(['copyto', f'{destination}/{path.name}', str(downloaded)], timeout=3600)
                with downloaded.open('rb') as handle:
                    if hashlib.file_digest(handle, 'sha256').hexdigest() != digest:
                        raise BackupError('Cloud verification failed; the local backup is retained.')
            status.update(state='success', last_success_at=time.time(), destination=destination, error=None)
        except Exception as exc:
            status.update(state='failed', error=str(exc) if isinstance(exc, BackupError) else 'Backup failed. Check host storage and service availability.')
        finally:
            status['finished_at'] = time.time()
            atomic_json(self.backups.root / 'cloud-status.json', status)

    def start(self):
        if self._scheduler and self._scheduler.is_alive():
            return
        self._stop.clear()
        def loop():
            while not self._stop.wait(30):
                try:
                    due = self.due_at()
                    if due is not None and due <= time.time():
                        self.run(scheduled=True)
                except Exception:
                    # Keep scheduling alive when state temporarily cannot be read.
                    continue
        self._scheduler = threading.Thread(target=loop, daemon=True, name='cloud-backup-scheduler')
        self._scheduler.start()

    def stop(self):
        self._stop.set()


cloud_backup_service = CloudBackupService()
