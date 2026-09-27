"""A listed media or presentation file is served only from inside its own folder."""
import os

import pytest

from backend.services.tenant_sources import contained, real_folder


def test_a_file_inside_the_folder_is_kept_and_anything_else_is_not(tmp_path):
    folder = tmp_path / "Vendor"
    (folder / "media").mkdir(parents=True)
    (folder / "media" / "a.jpg").write_bytes(b"x")
    (tmp_path / "secret.txt").write_text("private", encoding="utf-8")
    real = real_folder(folder)

    assert contained(real, "media/a.jpg") == os.path.realpath(folder / "media" / "a.jpg")
    assert contained(real, "media/../media/a.jpg") == os.path.realpath(folder / "media" / "a.jpg")
    assert contained(real, "../secret.txt") is None           # climbs out
    assert contained(real, str(tmp_path / "secret.txt")) is None  # absolute path elsewhere
    assert contained(real, "media") is None                   # a folder, not a file
    assert contained(real, "media/missing.jpg") is None
    assert contained(real, "") is None


def test_a_link_that_leads_out_of_the_folder_is_refused(tmp_path):
    folder = tmp_path / "Vendor"
    folder.mkdir()
    outside = tmp_path / "outside.jpg"
    outside.write_bytes(b"x")
    try:
        os.symlink(outside, folder / "link.jpg")
    except (OSError, NotImplementedError):
        pytest.skip("creating symbolic links is not permitted here")
    assert contained(real_folder(folder), "link.jpg") is None
