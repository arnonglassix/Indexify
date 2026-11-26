"""Media extraction and lifecycle with isolated files, credentials and fake AI. No paid calls."""
import json
from io import BytesIO
from pathlib import Path
import zipfile

import pytest
from PIL import Image

from backend.core.config import settings
from backend.services import media_service as media, media_provider as provider
from backend.services.catalog_storage import atomic_json
from pipeline.crawler.media import discover_media, document_media, youtube_url


def image_bytes(color='red'):
    handle = BytesIO()
    Image.new('RGB', (60, 40), color).save(handle, 'PNG')
    return handle.getvalue()


def extracted(text='נתק את החשמל והוצא את המסנן'):
    return {'duration_seconds': 0, 'segments': [{'original_text': text, 'visual_description': 'מסנן נשלף',
        'hebrew_text': text, 'uncertainties': '', 'start_seconds': None, 'end_seconds': None, 'method': 'vision'}]}


@pytest.fixture
def setup_media(tmp_path, monkeypatch):
    from backend.services.index_service import index_service
    from backend.services.company_service import company_service
    monkeypatch.setattr(settings, 'STATE_ROOT', tmp_path / 'state')
    monkeypatch.setattr(settings, 'OUT_ROOT', tmp_path / 'out')
    monkeypatch.setattr(index_service, 'get_indexes', lambda cid: [{'name': 'Help', 'kind': 'content', 'media_enabled': True, 'enabled': True}])
    monkeypatch.setattr(company_service, 'company_data_types', lambda cid: ['content'])
    monkeypatch.setattr(media, 'api_key', lambda cid, cfg=None: 'fixture-not-a-real-key')
    atomic_json(media.root('acme') / 'config.json', {**media.DEFAULTS, 'verified': True})
    folder = settings.OUT_ROOT / 'companies' / 'acme' / 'Help'
    folder.mkdir(parents=True)
    (folder / 'image.png').write_bytes(image_bytes())
    item = {'url': 'https://fixture.invalid/filter.png', 'source_url': 'https://fixture.invalid/help',
            'title': 'החלפת מסנן', 'kind': 'image', 'provider': 'direct', 'local_path': 'image.png'}
    (folder / 'media.jsonl').write_text(json.dumps(item) + '\n', encoding='utf-8')
    monkeypatch.setattr(provider, 'extract', lambda *args, **kwargs: extracted())
    return folder, item


def test_discover_lazy_images_links_embeds_and_structured_video():
    html = '''<title>Filter guide</title><main>
    <a href="/large.png"><img src="data:image/gif;base64,x" data-src="/small.png" alt="filter"></a>
    <picture><source srcset="/a.webp 400w, /b.webp 900w"><img src="/b.webp"></picture>
    <iframe src="https://www.youtube.com/embed/abcdefghijk"></iframe>
    <video><source src="/guide.mp4"></video><a href="https://youtu.be/abcdefghijk?t=12">Video</a>
    <iframe src="https://player.vimeo.com/video/123"></iframe>
    <script type="application/ld+json">{"@type":"VideoObject","contentUrl":"/other.webm"}</script></main>'''
    rows = discover_media(html, 'https://fixture.invalid/help')
    image = next(r for r in rows if r['url'].endswith('/small.png'))
    assert image['link_url'] == 'https://fixture.invalid/large.png'
    assert image['label'] == 'filter'
    assert len([r for r in rows if r['provider'] == 'youtube']) == 1
    assert any(r['url'].endswith('/guide.mp4') and r['kind'] == 'video' for r in rows)
    assert any(r['provider'] == 'unsupported' for r in rows)
    assert any(r['url'].endswith('/b.webp') for r in rows)
    assert not youtube_url('https://youtube.com.evil.invalid/watch?v=abcdefghijk')


def test_media_only_page_survives_readable_gate():
    from pipeline.crawler.readable import extract_readable
    page = extract_readable('https://fixture.invalid/help', '<title>Guide</title><iframe src="https://youtu.be/abcdefghijk"></iframe>', include_media=True)
    assert page and page.media[0]['kind'] == 'video'


def test_process_search_citations_and_tenant_isolation(setup_media):
    assert media.sync_sources('acme') == 1
    assert media.process_one('acme')
    rows = media.search_rows('acme')
    assert len(rows) == 1 and rows[0]['doc_type'] == 'media'
    assert 'הוצא את המסנן' in rows[0]['description']
    assert rows[0]['citations'][0]['source_url'] == 'https://fixture.invalid/help'
    assert media.usage('acme')['images'] == 1
    assert media.search_rows('other') == []
    assert media.list_assets('acme', sources=['Other']) == []
    assert (media.root('acme') / 'previews' / f"{media.list_assets('acme')[0]['id']}.jpg").is_file()
    # The thumbnail is offered only while its preview exists (the previews are listed once per call).
    item = media.list_assets('acme')[0]
    assert item['thumbnail_url'] == f"/v1/media/companies/acme/{item['id']}/thumbnail"
    (media.root('acme') / 'previews' / f"{item['id']}.jpg").unlink()
    assert media.list_assets('acme')[0]['thumbnail_url'] is None


def test_unchanged_reuses_cache_changed_bytes_reprocess(setup_media, monkeypatch):
    folder, _ = setup_media
    calls = []
    monkeypatch.setattr(provider, 'extract', lambda *a, **k: calls.append(1) or extracted())
    media.sync_sources('acme'); media.process_one('acme')
    mid = media.list_assets('acme')[0]['id']
    media.action('acme', mid, 'retry'); media.process_one('acme')
    assert len(calls) == 1 and media.usage('acme')['images'] == 1
    (folder / 'image.png').write_bytes(image_bytes('blue'))
    media.action('acme', mid, 'retry'); media.process_one('acme')
    assert len(calls) == 2


def test_new_document_version_preserves_identity_and_last_good_result(setup_media, monkeypatch):
    folder, item = setup_media
    item['document_hash'] = 'version-one'
    (folder / 'media.jsonl').write_text(json.dumps(item), encoding='utf-8')
    media.sync_sources('acme'); media.process_one('acme')
    mid = media.list_assets('acme')[0]['id']
    item['document_hash'] = 'version-two'
    (folder / 'media.jsonl').write_text(json.dumps(item), encoding='utf-8')
    (folder / 'image.png').write_bytes(image_bytes('blue'))
    media.sync_sources('acme')
    assert media.list_assets('acme')[0]['id'] == mid
    assert media.list_assets('acme')[0]['status'] == 'pending'
    def fail(*a, **k):
        raise provider.MediaError('fixture outage')
    monkeypatch.setattr(provider, 'extract', fail)
    media.process_one('acme')
    assert media.list_assets('acme')[0]['status'] == 'failed'
    assert media.search_rows('acme')[0]['media'][0]['media_id'] == mid


def test_daily_quota_defers_without_discarding_source(setup_media):
    media.sync_sources('acme')
    with media.database('acme') as db:
        db.execute('INSERT INTO usage VALUES(?,200,0)', (media._day(),))
    media.process_one('acme')
    assert media.list_assets('acme')[0]['status'] == 'quota'
    assert media.search_rows('acme') == []


def test_late_completion_cannot_resurrect_removed_source(setup_media, monkeypatch):
    folder, _ = setup_media
    media.sync_sources('acme')
    def finish(*args, **kwargs):
        (folder / 'media.jsonl').unlink()
        media.sync_sources('acme')
        return extracted()
    monkeypatch.setattr(provider, 'extract', finish)
    media.process_one('acme')
    assert not media.search_rows('acme') and not media.list_assets('acme')
    with media.database('acme') as db:
        assert db.execute('SELECT result FROM assets').fetchone()[0] is None


def test_exclusion_survives_rescan_and_failed_refresh_keeps_result(setup_media, monkeypatch):
    folder, _ = setup_media
    media.sync_sources('acme'); media.process_one('acme')
    mid = media.list_assets('acme')[0]['id']
    (folder / 'image.png').write_bytes(image_bytes('blue'))
    def fail(*a, **k):
        raise provider.MediaError('fixture failure')
    monkeypatch.setattr(provider, 'extract', fail)
    media.action('acme', mid, 'retry'); media.process_one('acme')
    assert media.list_assets('acme')[0]['status'] == 'failed'
    assert media.search_rows('acme')
    media.action('acme', mid, 'exclude'); media.sync_sources('acme')
    assert not media.search_rows('acme')


def test_expired_lease_is_recovered(setup_media):
    media.sync_sources('acme')
    claimed = media._claim('acme')
    assert claimed
    with media.database('acme') as db:
        db.execute('UPDATE assets SET lease=0')
    assert media.process_one('acme')
    assert media.list_assets('acme')[0]['status'] == 'ready'


def test_video_timestamps_must_be_real_and_bounded():
    value = {'duration_seconds': 50, 'segments': [{**extracted()['segments'][0], 'start_seconds': 12, 'end_seconds': 20}]}
    result = provider.validate_result(value, 'video', 50)
    assert result['segments'][0]['method'] == 'audio_visual'
    value['segments'][0]['end_seconds'] = 70
    with pytest.raises(provider.MediaError):
        provider.validate_result(value, 'video', 50)
    value['segments'][0]['end_seconds'] = float('nan')
    with pytest.raises(provider.MediaError):
        provider.validate_result(value, 'video', 50)


def test_signed_credentials_never_become_citations():
    for url in ['https://x.invalid/a.png?token=secret', 'https://user:secret@x.invalid/a',
                'https://x.invalid/a?X-Amz-Signature=private', 'https://x.invalid/a?unrecognized=secret']:
        assert media.safe_url(url) == ''
    assert media.safe_url('https://youtu.be/abcdefghijk') == 'https://www.youtube.com/watch?v=abcdefghijk'


def test_pdf_render_and_word_image_position(tmp_path):
    from pypdf import PdfWriter
    pdf = tmp_path / 'source.pdf'
    writer = PdfWriter(); writer.add_blank_page(width=200, height=300)
    with pdf.open('wb') as f:
        writer.write(f)
    row = document_media(pdf, 'https://fixture.invalid/source.pdf')[0]
    assert row['page'] == 1
    target = tmp_path / 'render.png'
    assert provider.prepare_local(row, target)['mime'] == 'image/png'
    docx = tmp_path / 'source.docx'
    with zipfile.ZipFile(docx, 'w') as archive:
        archive.writestr('word/_rels/document.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Target="media/image1.png"/></Relationships>')
        archive.writestr('word/document.xml', '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><w:body><w:p><a:blip r:embed="r1"/></w:p></w:body></w:document>')
        archive.writestr('word/media/image1.png', image_bytes())
    row = document_media(docx, 'upload://fixture/doc.docx')[0]
    assert row['paragraph'] == 1
    assert provider.prepare_local(row, target)['mime'] == 'image/png'


def test_uploaded_media_stays_out_of_product_count(setup_media):
    from backend.services.upload_service import save_media_upload
    folder, _ = setup_media
    temp = folder / 'new.png'; temp.write_bytes(image_bytes())
    meta = save_media_upload('acme', 'Help', 'manual.png', temp)
    assert meta['rows'] == 0 and meta['media_kind'] == 'image'
    media.sync_sources('acme')
    assert len(media.list_assets('acme')) == 2


def test_mcp_and_pg_rows_preserve_citations(setup_media):
    from backend.services.search_service import _to_product_item, _ingest_doc_id
    from backend.mcp.tools import _page_answers
    media.sync_sources('acme'); media.process_one('acme')
    row = media.search_rows('acme')[0]
    item = _to_product_item({**row, 'raw_data': row}, 90)
    assert item.doc_type == 'media' and item.citations
    assert _ingest_doc_id(row).startswith('media:acme:')
    assert _page_answers([item])[0]['citations'] == item.citations


def test_reused_asset_never_returns_a_removed_slide_citation(setup_media, monkeypatch):
    index = {'name': 'Help', 'kind': 'content', 'media_enabled': True}
    asset = {**setup_media[1], 'local_path': str(setup_media[0] / 'image.png'), 'presentation_id': 'deck', 'slide_id': 'one', 'slide_number': 1}
    second = {**asset, 'slide_id': 'two', 'slide_number': 2}
    snapshot = [(index, asset), (index, second)]
    monkeypatch.setattr(media, 'source_snapshot', lambda *args: snapshot)
    media.sync_sources('acme'); media.process_one('acme')
    assert len(media.search_rows('acme')) == 2
    snapshot.pop(0)  # An exclusion is effective even before sync/publication catches up.
    assert [r['citations'][0]['slide_id'] for r in media.search_rows('acme')] == ['two']
    assert [r['slide_id'] for r in media.list_assets('acme')[0]['refs']] == ['two']


def test_glassix_payload_keeps_media_hyperlinks(setup_media):
    from backend.services.glassix_kb import published_documents, plain_text
    media.sync_sources('acme'); media.process_one('acme')
    products, pages = published_documents('acme', True)
    assert not products
    assert 'https://fixture.invalid/help' in plain_text('\n'.join(pages[0]['parts']))


def test_private_network_media_is_rejected():
    from backend.core.http_safety import public_http_get, UnsafeURL
    with pytest.raises(UnsafeURL):
        public_http_get('http://127.0.0.1/secret', output=BytesIO())


def test_backups_are_tenant_only_and_exclude_temporary_bytes(setup_media):
    media.sync_sources('acme'); media.process_one('acme')
    snapshot = media.export_tenant('acme')
    assert len(snapshot['assets']) == 1 and snapshot['cache']
    assert media.export_tenant('other')['assets'] == []
    assert 'sessions' not in snapshot
    target = setup_media[0] / 'restore-staging' / 'media.sqlite3'
    media.restore_export(snapshot, target)
    import sqlite3
    with sqlite3.connect(target) as db:
        assert db.execute('SELECT count(*) FROM assets WHERE result IS NOT NULL').fetchone()[0] == 1
        assert db.execute('SELECT images FROM usage').fetchone()[0] == 1
    with pytest.raises(ValueError, match='staging'):
        media.restore_export(snapshot, target)


def test_real_api_auth_scope_and_streamed_upload(setup_media, monkeypatch):
    from fastapi.testclient import TestClient
    from backend.app import app
    from backend.core.security import global_rate_limiter
    from backend.services.company_service import company_service
    monkeypatch.setattr(settings, 'SUPER_ADMIN_KEYS', {'fixture-operator'})
    monkeypatch.setattr(settings, 'REQUIRE_API_KEY', True)
    monkeypatch.setattr(settings, 'IP_ALLOWLIST_ENABLED', False)
    monkeypatch.setattr(global_rate_limiter, 'enabled', False)
    monkeypatch.setattr(company_service, 'company_id_for_key', lambda key: 'acme' if key == 'fixture-company' else '')
    monkeypatch.setattr(company_service, 'get_company_raw', lambda cid: {'company_id': cid, 'active': True, 'admin_keys': ['fixture-company']})
    client = TestClient(app)
    headers = {'x-company-admin-key': 'fixture-company', 'x-company-id': 'acme', 'content-type': 'application/octet-stream'}
    assert client.get('/v1/media/companies/acme').status_code == 401
    assert client.get('/v1/media/companies/other', headers=headers).status_code == 403
    response = client.post('/v1/admin/uploads?index=Help&filename=manual.png&product_id=SKU-1', headers=headers, content=image_bytes())
    assert response.status_code == 200, response.text
    assert response.json()['upload']['product_id'] == 'SKU-1'
    items = client.get('/v1/media/companies/acme?index=Help', headers=headers).json()['items']
    uploaded = next(i for i in items if i['refs'][0]['title'] == 'manual.png')
    url = uploaded['refs'][0]['url']
    assert client.get(url).status_code == 401
    assert client.get(url, headers=headers).content == image_bytes()
    assert client.get(url.replace('/acme/', '/other/'), headers=headers).status_code == 403
    bad = client.post('/v1/admin/uploads?index=Help&filename=bad.png', headers=headers, content=b'not an image')
    assert bad.status_code == 400
    from backend.services import upload_service
    native_path = setup_media[0] / 'native.jpg'
    native_path.write_bytes(image_bytes())
    original = upload_service.save_original_upload('acme', 'Help', 'native.jpg', native_path)
    original_url = f"/v1/media/companies/acme/originals/{original['file_id']}/file"
    assert client.get(original_url).status_code == 401
    assert client.get(original_url, headers=headers).content == image_bytes()
    assert client.get(original_url.replace('/acme/', '/other/'), headers=headers).status_code == 403
    native_inventory = client.get('/v1/media/companies/acme', headers=headers).json()['originals']
    assert native_inventory[0]['filename'] == 'native.jpg'


def test_excluded_media_is_hidden_even_if_database_publication_failed(setup_media):
    from backend.services.search_service import _to_product_item
    from backend.schemas.search import SearchResponse
    media.sync_sources('acme'); media.process_one('acme')
    item = _to_product_item(media.search_rows('acme')[0], 90)
    media.action('acme', item.media[0]['media_id'], 'exclude')
    response = media.filter_response(SearchResponse(results=[item], count=1), 'acme')
    assert response.results == []


def test_media_does_not_restore_other_source_access(setup_media):
    from backend.services.search_service import _to_product_item
    from backend.schemas.search import SearchResponse
    media.sync_sources('acme'); media.process_one('acme')
    item = _to_product_item(media.search_rows('acme')[0], 90)
    token = media.reader_sources.set(('Other',))
    try:
        assert not media.filter_response(SearchResponse(results=[item]), 'acme').results
    finally:
        media.reader_sources.reset(token)


def test_media_discovery_survives_real_crawler_and_conditional_cache(tmp_path, monkeypatch):
    from tests.test_content_crawl import _no_network
    from pipeline.config import SiteConfig
    from pipeline.crawler import crawl_site
    url = 'https://example.com/help/guide'
    _no_network(monkeypatch, {url: '<title>Guide</title><iframe src="https://youtu.be/abcdefghijk"></iframe><img src="/filter.png">'})
    cfg = SiteConfig(name='Help', start_urls=[url], allowed_hosts=['example.com'], kind='content', scope='single')
    crawl_site(cfg, str(tmp_path), run_id='media-fixture')
    rows = [json.loads(line) for line in (tmp_path / 'Help' / 'media.jsonl').read_text(encoding='utf-8').splitlines()]
    assert {row['kind'] for row in rows} == {'image', 'video'}
    assert (tmp_path / 'Help' / 'pages.jsonl').is_file()


@pytest.mark.parametrize('suffix', ['png', 'pdf'])
def test_direct_media_and_scanned_pdf_survive_crawl_publication(tmp_path, monkeypatch, suffix):
    from tests.test_content_crawl import _no_network
    from pipeline.config import SiteConfig
    from pipeline.crawler import crawl_site, engine
    from pypdf import PdfWriter
    url = f'https://example.com/manual.{suffix}'
    _no_network(monkeypatch, {})
    def download(session, url, downloads_dir):
        path = Path(downloads_dir) / 'manual.pdf'
        path.parent.mkdir(parents=True, exist_ok=True)
        writer = PdfWriter(); writer.add_blank_page(width=200, height=300)
        with path.open('wb') as handle:
            writer.write(handle)
        return str(path)
    monkeypatch.setattr(engine, 'download_file', download)
    cfg = SiteConfig(name='Help', start_urls=[url], allowed_hosts=['example.com'], kind='content', scope='single')
    crawl_site(cfg, str(tmp_path), run_id='direct-media-fixture')
    assert (tmp_path / 'Help' / 'media.jsonl').stat().st_size > 0
    assert (tmp_path / 'Help' / 'pages.jsonl').stat().st_size > 0


def test_video_decoder_and_silent_video(tmp_path):
    import subprocess
    import imageio_ffmpeg
    path = tmp_path / 'silent.mp4'
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), '-v', 'error', '-nostdin', '-f', 'lavfi', '-i',
                    'color=c=blue:s=64x64:d=1', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(path)],
                   capture_output=True, check=True, timeout=30)
    info = provider.inspect_file(path, 'video')
    assert info['mime'] == 'video/mp4' and 0.5 < info['seconds'] < 2


def test_scanned_upload_is_kept_for_visual_processing(setup_media):
    from pypdf import PdfWriter
    from backend.services.upload_service import save_upload
    output = BytesIO()
    writer = PdfWriter(); writer.add_blank_page(width=200, height=300); writer.write(output)
    meta = save_upload('acme', 'Help', 'scanned.pdf', output.getvalue())
    assert meta['status'] == 'ready' and meta['media_only'] and meta['rows'] == 0
    media.sync_sources('acme')
    assert any(row['refs'][0]['page'] == 1 for row in media.list_assets('acme'))


def test_glassix_disables_only_its_removed_media_snippet(setup_media):
    from tests.test_glassix_kb import FakeGlassix, FULL
    from backend.services.glassix_kb import GlassixKnowledgeBase
    media.sync_sources('acme'); media.process_one('acme')
    service = GlassixKnowledgeBase()
    fake = FakeGlassix(categories=('Help',))
    service.client_factory = fake
    service.sleep = lambda _: None
    service.save_config('acme', {**FULL, 'category_map': {'Help': 'Help'}})
    pushed = service.push('acme')
    assert pushed['state'] == 'done', pushed
    assert len(fake.created) == 1
    media.action('acme', media.list_assets('acme')[0]['id'], 'exclude')
    assert service.push('acme')['state'] == 'done'
    assert fake.updated[-1][1]['isAvailableToAiBot'] is False


def test_config_history_redacts_media_key(setup_media):
    from backend.services.configuration_history import history, detail
    media.save_config('acme', {'api_key': 'fixture-secret-never-display', 'daily_images': 300})
    revision = next(r for r in history('acme') if r['domain'] == 'media')
    assert 'fixture-secret-never-display' not in json.dumps(detail('acme', revision['id']))


def test_the_media_snapshot_is_reused_until_an_input_that_decides_visibility_changes(setup_media, monkeypatch):
    from backend.services import curation_service
    from backend.services.index_service import index_service
    folder, item = setup_media
    builds = []
    original = media._media_snapshot
    monkeypatch.setattr(media, '_media_snapshot', lambda *a, **k: builds.append(1) or original(*a, **k))
    urls = lambda: [i['url'] for _, i in media.source_snapshot('acme')]  # noqa: E731

    assert urls() == [item['url']] and urls() == [item['url']]
    assert len(builds) == 1
    returned = media.source_snapshot('acme')
    returned.clear()  # a caller changing its list never changes the cached one
    assert urls() == [item['url']] and len(builds) == 1

    # A new item a crawl lists is visible on the next call.
    second = {**item, 'url': 'https://fixture.invalid/second.png', 'source_url': 'https://fixture.invalid/other'}
    with (folder / 'media.jsonl').open('a', encoding='utf-8') as handle:
        handle.write(json.dumps(second) + '\n')
    assert urls() == [item['url'], second['url']] and len(builds) == 2

    # Hiding the page it came from hides it at once.
    curation_service.apply_action('acme', 'page', second['source_url'], 'remove')
    assert urls() == [item['url']] and len(builds) == 3

    # So does switching the index to another kind of source, or any other index change.
    monkeypatch.setattr(index_service, 'get_indexes', lambda cid: [{'name': 'Help', 'kind': 'catalog', 'media_enabled': False, 'enabled': True}])
    assert urls() == [] and len(builds) == 4

    # And after the time limit, whatever happened.
    monkeypatch.setattr(media, 'SNAPSHOT_TTL_SEC', 0.0)
    urls()
    assert len(builds) == 5
