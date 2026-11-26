import json
from types import SimpleNamespace

import pytest

from backend.services import browser_capture, knowledge_inventory as inventory, knowledge_migration, upload_service


@pytest.fixture
def saved(tmp_path, monkeypatch):
    monkeypatch.setattr(upload_service, 'uploads_root', lambda company: tmp_path / company)
    rows = []
    monkeypatch.setattr(upload_service, 'list_uploads', lambda company: rows if company == 'alpha' else [])
    def add(identifier, source='Mine', native=False):
        folder = tmp_path / 'alpha' / identifier
        folder.mkdir(parents=True)
        meta = {'file_id': identifier, 'index_name': source, 'filename': 'original.jpg' if native else 'browser-fixture.docx',
                'status': 'ready', 'format': 'jpg' if native else 'docx', 'size': 12, 'migration_only': native,
                'original': 'original.jpg' if native else 'original.docx', 'uploaded_at': 123}
        (folder / 'meta.json').write_text(json.dumps(meta))
        if native:
            (folder / 'original.jpg').write_bytes(b'exact-native')
        else:
            payload = SimpleNamespace(url='https://consist.wyze1.info/#/object/view/1', title='Readable article', text='content', resources=[])
            (folder / 'original.docx').write_bytes(knowledge_migration.enrich(browser_capture.document(payload.url, payload.title, payload.text), payload))
        rows.append(meta)
        return folder, meta
    return add


def test_saved_inventory_has_article_titles_and_native_files_with_source_scope(saved):
    saved('a' * 32)
    saved('b' * 32, native=True)
    saved('c' * 32, 'Private', native=True)
    result = inventory.inventory('alpha', ['Mine'])
    assert result['captures'][0]['title'] == 'Readable article'
    assert result['captures'][0]['url'].endswith('/object/view/1')
    assert [row['id'] for row in result['originals']] == ['b' * 32]
    assert inventory.inventory('beta', ['Mine']) == {'originals': [], 'captures': []}
    assert inventory.original('alpha', 'b' * 32, ['Mine'])[0].read_bytes() == b'exact-native'
    with pytest.raises(upload_service.UploadError):
        inventory.original('alpha', 'c' * 32, ['Mine'])


def test_original_file_rejects_path_escape_and_non_native_upload(saved):
    folder, meta = saved('a' * 32, native=True)
    meta['original'] = '../outside.jpg'
    (folder / 'meta.json').write_text(json.dumps(meta))
    with pytest.raises(upload_service.UploadError):
        inventory.original('alpha', 'a' * 32, ['Mine'])
    saved('b' * 32)
    with pytest.raises(upload_service.UploadError):
        inventory.original('alpha', 'b' * 32, ['Mine'])


def test_legacy_browser_capture_keeps_readable_title(saved):
    folder, _ = saved('a' * 32)
    (folder / 'original.docx').write_bytes(browser_capture.document('https://consist.wyze1.info/#/object/view/2', 'Legacy title', 'old content'))
    result = inventory.inventory('alpha', ['Mine'])
    assert result['captures'][0]['title'] == 'Legacy title'
    assert result['captures'][0]['url'].endswith('/object/view/2')
