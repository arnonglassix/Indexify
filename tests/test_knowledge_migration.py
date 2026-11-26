import base64
import io
import json
from types import SimpleNamespace
import zipfile

import pytest

from backend.services import browser_capture, knowledge_migration as migration


def test_migration_retains_raster_and_marks_video_as_reference(tmp_path, monkeypatch):
    from PIL import Image
    image_data = io.BytesIO()
    Image.new('RGB', (2, 2)).save(image_data, format='PNG')
    png = image_data.getvalue()
    url = 'https://consist.wyze1.info/#/object/view/12'
    payload = SimpleNamespace(url=url, title='<Knowledge>', text='Body & details', resources=[
        {'url': 'https://fixture.invalid/image.png?token=secret', 'kind': 'image', 'label': 'diagram', 'data': base64.b64encode(png).decode()},
        {'url': 'https://fixture.invalid/video.mp4?signature=secret', 'kind': 'video', 'label': 'video'},
    ])
    folder = tmp_path / 'article'
    folder.mkdir()
    folder.joinpath('original.docx').write_bytes(migration.enrich(browser_capture.document(url, payload.title, payload.text), payload))
    monkeypatch.setattr(migration.upload_service, 'list_uploads', lambda company, source: [{'file_id': 'one', 'filename': 'browser-one.docx', 'status': 'ready'}] if (company, source) == ('alpha', 'Mine') else [])
    monkeypatch.setattr(migration.upload_service, '_folder', lambda company, file_id: folder)
    with zipfile.ZipFile(migration.export_source('alpha', 'Mine')) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        report = manifest['report']
        assert report['articles'] == 1
        assert report['resources_copied'] == 1
        assert report['resources_reference_only'] == 1
        assert report['complete_migration'] is False
        article = manifest['articles'][0]
        assert archive.read(article['html']).decode().find('&lt;Knowledge&gt;') >= 0
        assert 'secret' not in archive.read('manifest.json').decode()
        asset = article['resources'][0]['path']
        assert archive.read(asset) == png
    with zipfile.ZipFile(migration.export_source('alpha', 'Other')) as archive:
        assert json.loads(archive.read('manifest.json'))['report']['articles'] == 0


def test_legacy_export_reports_missing_resource_inventory(tmp_path, monkeypatch):
    url = 'https://consist.wyze1.info/#/object/view/1'
    tmp_path.joinpath('original.docx').write_bytes(browser_capture.document(url, 'Article', 'legacy body'))
    monkeypatch.setattr(migration.upload_service, 'list_uploads', lambda *args: [{'file_id': 'one', 'filename': 'browser-one.docx', 'status': 'ready'}])
    monkeypatch.setattr(migration.upload_service, '_folder', lambda *args: tmp_path)
    with zipfile.ZipFile(migration.export_source('alpha', 'Mine')) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        assert manifest['articles'][0]['text'] == 'legacy body'
        assert manifest['report']['warnings'][0]['reason'] == 'legacy_text_only_capture'


def test_unsafe_resources_are_not_exportable():
    for value in ['javascript:alert(1)', 'https://user:password@fixture.invalid/', '//fixture.invalid/x']:
        assert migration.public_url(value) == ''
    payload = SimpleNamespace(url='https://fixture.invalid/', title='A', text='text', resources=[{'url': 'https://fixture.invalid/image', 'kind': 'image', 'data': 'invalid!'}])
    with pytest.raises(ValueError):
        migration.enrich(browser_capture.document(payload.url, 'A', 'text'), payload)


def test_original_documents_remain_identical_bytes_with_checksum(tmp_path, monkeypatch):
    import hashlib
    binary = b'%PDF-fixture\x00\xfforiginal bytes, not extracted text'
    tmp_path.joinpath('original.pdf').write_bytes(binary)
    meta = {'file_id': 'one', 'filename': 'manual.pdf', 'format': 'pdf', 'status': 'ready', 'sha256': hashlib.sha256(binary).hexdigest()}
    monkeypatch.setattr(migration.upload_service, 'list_uploads', lambda *args: [meta])
    monkeypatch.setattr(migration.upload_service, '_folder', lambda *args: tmp_path)
    with zipfile.ZipFile(migration.export_source('alpha', 'Mine')) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        original = manifest['original_files'][0]
        assert original['status'] == 'original_bytes'
        assert archive.read(original['path']) == binary
    meta['sha256'] = 'wrong'
    with zipfile.ZipFile(migration.export_source('alpha', 'Mine')) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        assert manifest['original_files'] == []
        assert manifest['report']['warnings'][0]['reason'] == 'checksum_mismatch'


def test_faq_hierarchy_and_native_attachment_survive_portable_export(tmp_path, monkeypatch):
    import hashlib
    url = 'https://consist.wyze1.info/#/object/view/12'
    binary = b'%PDF-original\x00\xff'
    document_id = 'a' * 32
    payload = SimpleNamespace(url=url, title='Question article', text='body',
        hierarchy=['Knowledge', 'Support'], questions_answers=[{'question': 'How?', 'answer': '<exact & answer>', 'provenance': 'visible_details'}],
        resources=[{'url': url, 'kind': 'document', 'label': 'Original PDF', 'upload_id': document_id},
                   {'url': url, 'kind': 'document', 'label': 'Discovery', 'reason': 'original_transfer_pending'},
                   {'url': url, 'kind': 'document', 'label': 'Other file at same public URL', 'reason': 'transfer timed out'}])
    for directory in ['article', document_id]:
        (tmp_path / directory).mkdir()
    (tmp_path / 'article' / 'original.docx').write_bytes(migration.enrich(browser_capture.document(url, payload.title, payload.text), payload))
    (tmp_path / document_id / 'original.pdf').write_bytes(binary)
    monkeypatch.setattr(migration.upload_service, '_folder', lambda company, file_id: tmp_path / file_id)
    monkeypatch.setattr(migration.upload_service, 'list_uploads', lambda *args: [
        {'file_id': 'article', 'filename': 'browser-one.docx', 'status': 'ready'},
        {'file_id': document_id, 'filename': 'manual.pdf', 'format': 'pdf', 'status': 'ready', 'sha256': hashlib.sha256(binary).hexdigest(), 'migration_source_url': url}])
    with zipfile.ZipFile(migration.export_source('alpha', 'Mine')) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        article = manifest['articles'][0]
        assert article['hierarchy'] == payload.hierarchy
        assert article['questions_answers'] == payload.questions_answers
        assert article['resources'][0]['representation'] == 'original_bytes'
        assert len(article['resources']) == 2
        assert manifest['report']['unresolved_resources'][0]['reason'] == 'transfer timed out'
        assert archive.read(article['resources'][0]['path']) == binary
        assert '../originals/' in archive.read(article['html']).decode()
        assert '&lt;exact &amp; answer&gt;' in archive.read(article['html']).decode()
        assert manifest['report']['question_answer_pairs'] == 1
        assert manifest['report']['scope']['articles']['source_total'] is None
        assert manifest['report']['complete_migration'] is False
