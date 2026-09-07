import json
from zipfile import ZipFile

import pytest

from scripts.backup_runtime import backup, restore


def test_runtime_restore_roundtrip_and_no_overwrite(tmp_path):
    root = tmp_path / "original"
    (root / "state").mkdir(parents=True)
    (root / "state" / "companies.json").write_text('[{"company_id":"alpha"}]')
    archive = backup(root, tmp_path / "backups")
    destination = tmp_path / "restored"
    assert restore(archive, destination) == 1
    assert (destination / "state" / "companies.json").read_bytes() == (root / "state" / "companies.json").read_bytes()
    with pytest.raises(ValueError, match="empty"):
        restore(archive, destination)


def test_restore_rejects_unmanifested_path_traversal(tmp_path):
    archive = tmp_path / "malicious.zip"
    with ZipFile(archive, "w") as writer:
        writer.writestr("backup-manifest.json", json.dumps({"files": {}}))
        writer.writestr("../escape.txt", "data")
    with pytest.raises(ValueError, match="Unsafe"):
        restore(archive, tmp_path / "restored")
    assert not (tmp_path / "escape.txt").exists()
