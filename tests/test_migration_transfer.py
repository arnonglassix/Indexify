import hashlib
import json
from pathlib import Path

import pytest

from backend.services import index_service, migration_transfer as transfer
from backend.services import upload_service


@pytest.fixture
def transport(tmp_path, monkeypatch):
    monkeypatch.setattr(transfer, '_temporary_root', lambda company: str(tmp_path / company))
    monkeypatch.setattr(transfer, 'require_space', lambda *args: None)
    monkeypatch.setattr(index_service.index_service, 'get_indexes', lambda company: [{'name': 'Mine', 'kind': 'content', 'start_urls': ['https://consist.wyze1.info/#/']}])
    uploads = []
    monkeypatch.setattr(transfer.upload_service, 'list_uploads', lambda *args: uploads)
    monkeypatch.setattr(transfer.upload_service, '_folder', lambda company, file_id: tmp_path / 'saved' / file_id)
    def save(company, source, filename, data, media=False):
        if media:
            data = Path(data).read_bytes()
        file_id = f'{len(uploads) + 1:032x}'
        folder = tmp_path / 'saved' / file_id
        folder.mkdir(parents=True)
        folder.joinpath('original.bin').write_bytes(data)
        result = {'file_id': file_id, 'status': 'ready', 'sha256': hashlib.sha256(data).hexdigest()}
        uploads.append(result)
        return result
    monkeypatch.setattr(transfer.upload_service.upload_history, 'save_upload', save)
    monkeypatch.setattr(transfer.upload_service.upload_history, 'save_media_upload', lambda *args: save(*args, media=True))
    monkeypatch.setattr(transfer.upload_service.upload_history, 'save_original_upload', lambda *args: save(*args, media=True))
    return tmp_path, uploads


@pytest.mark.parametrize('filename', ['manual.pdf', 'image.png', 'video.mp4'])
def test_original_chunk_ack_and_finish_are_idempotent(transport, filename):
    tmp_path, uploads = transport
    data = bytes(range(256)) * 2500
    job = transfer.begin('alpha', 'Mine', filename, len(data), 'https://consist.wyze1.info/#/object/view/1')['id']
    first, last = data[:transfer.CHUNK_LIMIT], data[transfer.CHUNK_LIMIT:]
    assert transfer.append('alpha', 'Mine', job, 0, first)['offset'] == len(first)
    assert transfer.append('alpha', 'Mine', job, 0, first)['offset'] == len(first)
    with pytest.raises(ValueError):
        transfer.append('alpha', 'Mine', job, 0, b'different')
    with pytest.raises(ValueError):
        transfer.finish('alpha', 'Mine', job)
    transfer.append('alpha', 'Mine', job, len(first), last)
    result = transfer.finish('alpha', 'Mine', job)
    assert transfer.finish('alpha', 'Mine', job) == result
    assert (tmp_path / 'saved' / result['file_id'] / 'original.bin').read_bytes() == data
    assert result['migration_filename'] == filename
    assert len(uploads) == 1
    assert result['sha256'] == hashlib.sha256(data).hexdigest()


def test_transfer_rejects_cross_source_cross_company_paths_and_wrong_offsets(transport):
    job = transfer.begin('alpha', 'Mine', 'a.pdf', 20, 'https://consist.wyze1.info/#/object/view/1')['id']
    for company, source, identifier in [('beta', 'Mine', job), ('alpha', 'Theirs', job), ('alpha', 'Mine', '../outside')]:
        with pytest.raises(ValueError):
            transfer.append(company, source, identifier, 0, b'abc')
    for offset, data in [(1, b'abc'), (0, b'x' * 21), (0, b'x' * (transfer.CHUNK_LIMIT + 1))]:
        with pytest.raises(ValueError):
            transfer.append('alpha', 'Mine', job, offset, data)
    with pytest.raises(ValueError):
        transfer.begin('alpha', 'Mine', 'a.pdf', 10, 'https://other.invalid/#/object/view/1')
    with pytest.raises(ValueError):
        transfer.begin('alpha', 'Mine', 'a.exe', 10, 'https://consist.wyze1.info/#/object/view/1')


def test_sendix_original_upload_and_tenant_configuration_change(transport, monkeypatch):
    tmp_path, _ = transport
    origins = ['https://sendix.wyze1.info/#/']
    monkeypatch.setattr(index_service.index_service, 'get_indexes', lambda _: [
        {'name': 'Mine', 'kind': 'content', 'start_urls': origins}])
    url = 'https://sendix.wyze1.info/#/object/view/1'
    job = transfer.begin('alpha', 'Mine', 'a.pdf', 3, url)['id']
    transfer.append('alpha', 'Mine', job, 0, b'abc')
    origins[0] = 'https://consist.wyze1.info/#/'
    with pytest.raises(ValueError):
        transfer.finish('alpha', 'Mine', job)
    origins[0] = 'https://sendix.wyze1.info/#/'
    result = transfer.finish('alpha', 'Mine', job)
    assert (tmp_path / 'saved' / result['file_id'] / 'original.bin').read_bytes() == b'abc'


def test_expired_spool_is_rejected_and_reclaimed_on_next_begin(transport):
    job = transfer.begin('alpha', 'Mine', 'a.pdf', 10, 'https://consist.wyze1.info/#/object/view/1')['id']
    path = transfer.root('alpha') / job / 'meta.json'
    record = json.loads(path.read_text())
    record['updated_at'] = 0
    path.write_text(json.dumps(record))
    with pytest.raises(ValueError):
        transfer.append('alpha', 'Mine', job, 0, b'a')
    transfer.begin('alpha', 'Mine', 'b.pdf', 10, 'https://consist.wyze1.info/#/object/view/1')
    assert not path.exists()


def test_cancel_releases_partial_storage_but_not_finished_uploads(transport):
    job = transfer.begin('alpha', 'Mine', 'a.pdf', 3, 'https://consist.wyze1.info/#/object/view/1')['id']
    transfer.append('alpha', 'Mine', job, 0, b'abc')
    transfer.cancel('alpha', 'Mine', job)
    assert not (transfer.root('alpha') / job / 'data.part').exists()
    with pytest.raises(ValueError):
        transfer.finish('alpha', 'Mine', job)
    job = transfer.begin('alpha', 'Mine', 'a.pdf', 3, 'https://consist.wyze1.info/#/object/view/1')['id']
    transfer.append('alpha', 'Mine', job, 0, b'abc')
    result = transfer.finish('alpha', 'Mine', job)
    transfer.cancel('alpha', 'Mine', job)
    assert transfer.finish('alpha', 'Mine', job) == result


def test_source_origin_change_fences_late_file_before_publication(transport, monkeypatch):
    _, uploads = transport
    job = transfer.begin('alpha', 'Mine', 'a.pdf', 3, 'https://consist.wyze1.info/#/object/view/1')['id']
    transfer.append('alpha', 'Mine', job, 0, b'abc')
    monkeypatch.setattr(index_service.index_service, 'get_indexes', lambda company: [{'name': 'Mine', 'kind': 'content', 'start_urls': ['https://other.invalid/']}])
    with pytest.raises(ValueError):
        transfer.finish('alpha', 'Mine', job)
    assert uploads == []


def test_original_storage_keeps_opaque_bytes_without_extraction(tmp_path, monkeypatch):
    monkeypatch.setattr(upload_service, '_find_index', lambda *args: {'name': 'Mine', 'kind': 'content'})
    monkeypatch.setattr(upload_service, 'uploads_root', lambda company: tmp_path / company)
    monkeypatch.setattr(upload_service, '_convert_content', lambda *args: pytest.fail('Originals must not require searchable text'))
    source = tmp_path / 'source.pdf'
    source.write_bytes(b'%PDF-1.7\nopaque scanned original\x00\xff')
    meta = upload_service.save_original_upload('alpha', 'Mine', 'scan.pdf', source)
    folder = tmp_path / 'alpha' / meta['file_id']
    assert (folder / meta['original']).read_bytes() == source.read_bytes()
    assert meta['migration_only'] and meta['rows'] == 0 and meta['status'] == 'ready'
    assert not (folder / 'pages.jsonl').exists()
    assert upload_service.save_original_upload('alpha', 'Mine', 'scan.pdf', source)['file_id'] == meta['file_id']


def test_failed_original_copy_preserves_source_and_cleans_only_new_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(upload_service, '_find_index', lambda *args: {'name': 'Mine', 'kind': 'content'})
    monkeypatch.setattr(upload_service, 'uploads_root', lambda company: tmp_path / company)
    source = tmp_path / 'source.pdf'
    source.write_bytes(b'original')
    existing = tmp_path / 'alpha' / 'existing'
    existing.mkdir(parents=True)
    (existing / 'keep').write_text('keep')
    def failed_copy(source, target):
        Path(target).write_bytes(b'partial')
        raise OSError('disk failure')
    monkeypatch.setattr(upload_service.shutil, 'copyfile', failed_copy)
    with pytest.raises(OSError, match='disk failure'):
        upload_service.save_original_upload('alpha', 'Mine', 'scan.pdf', source)
    assert source.read_bytes() == b'original'
    assert list((tmp_path / 'alpha').iterdir()) == [existing]
