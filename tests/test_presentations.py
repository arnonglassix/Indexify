"""Presentation ingestion with isolated tenant files and an offline renderer fixture."""
from io import BytesIO
import json
from pathlib import Path
import shutil
import zipfile

import pytest
from pypdf import PdfWriter
from backend.core.config import settings
from backend.services import presentation_service as decks, media_service as media
from backend.services.catalog_storage import atomic_json
from pipeline.crawler import presentations as parser
from pipeline.crawler.documents import DocumentError

P = parser.NS['p']; A = parser.NS['a']; R = parser.NS['r']


def pptx_bytes(note='החלף את המסנן אחת לשלושה חודשים', second='תמונה בלבד'):
    data = BytesIO()
    with zipfile.ZipFile(data, 'w') as z:
        z.writestr('ppt/presentation.xml', f'<p:presentation xmlns:p="{P}" xmlns:r="{R}"><p:sldIdLst><p:sldId id="256" r:id="r1"/><p:sldId id="257" r:id="r2"/><p:sldId id="258" r:id="r3"/></p:sldIdLst></p:presentation>')
        z.writestr('ppt/_rels/presentation.xml.rels', '<Relationships>' + ''.join(f'<Relationship Id="r{i}" Target="slides/slide{i}.xml"/>' for i in range(1, 4)) + '</Relationships>')
        for n, text in [(1, 'החלפת המסנן'), (2, 'סוד מוסתר'), (3, second)]:
            z.writestr(f'ppt/slides/slide{n}.xml', f'<p:sld xmlns:p="{P}" xmlns:a="{A}" xmlns:r="{R}" show="{0 if n==2 else 1}"><p:cSld><p:spTree><p:sp><p:nvSpPr><p:nvPr><p:ph type="title"/></p:nvPr></p:nvSpPr><p:txBody><a:p><a:r><a:rPr><a:hlinkClick r:id="link"/></a:rPr><a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp><p:pic><a:videoFile r:link="movie"/></p:pic></p:spTree></p:cSld></p:sld>')
        z.writestr('ppt/slides/_rels/slide1.xml.rels', '<Relationships><Relationship Id="note" Type="notesSlide" Target="../notesSlides/notesSlide1.xml"/><Relationship Id="link" Type="hyperlink" TargetMode="External" Target="https://example.com/manual"/><Relationship Id="movie" Type="video" Target="../media/movie.mp4"/></Relationships>')
        z.writestr('ppt/notesSlides/notesSlide1.xml', f'<p:notes xmlns:p="{P}" xmlns:a="{A}"><p:sp><p:nvSpPr><p:nvPr><p:ph type="body"/></p:nvPr></p:nvSpPr><p:txBody><a:p><a:r><a:t>{note}</a:t></a:r></a:p></p:txBody></p:sp></p:notes>')
        z.writestr('ppt/media/movie.mp4', b'fixture-video-bytes')
    return data.getvalue()


@pytest.fixture
def tenant(tmp_path, monkeypatch):
    from backend.services.index_service import index_service
    from backend.services.company_service import company_service
    monkeypatch.setattr(settings, 'STATE_ROOT', tmp_path / 'state')
    monkeypatch.setattr(settings, 'OUT_ROOT', tmp_path / 'out')
    monkeypatch.setenv('PRESENTATION_JOBS_ROOT', str(tmp_path / 'jobs'))
    index = {'name': 'Manuals', 'kind': 'catalog', 'enabled': True, 'media_enabled': True}
    monkeypatch.setattr(index_service, 'get_indexes', lambda cid: [index])
    monkeypatch.setattr(company_service, 'company_data_types', lambda cid: ['catalog'])
    return tmp_path, index


def upload():
    from backend.services.upload_service import save_upload
    return save_upload('acme', 'Manuals', 'guide.pptx', pptx_bytes())


def render_fixture():
    job = next(p for p in decks.jobs_root().iterdir() if p.is_dir())
    pdf = PdfWriter()
    pdf.add_blank_page(width=640, height=360); pdf.add_blank_page(width=640, height=360)
    with (job / 'render.pdf').open('wb') as handle:
        pdf.write(handle)
    atomic_json(job / 'result.json', {'ok': True})


def test_native_structure_notes_hidden_links_and_video(tmp_path):
    source = tmp_path / 'guide.ppsx'; source.write_bytes(pptx_bytes())
    slides = parser.parse(source)
    assert [(s['slide_number'], s['slide_id'], s['render_page']) for s in slides] == [(1, '256', 1), (3, '258', 2)]
    assert 'שלושה חודשים' in slides[0]['notes']
    assert slides[0]['links'] == ['https://example.com/manual']
    assert slides[0]['videos'] == [{'part': 'ppt/media/movie.mp4'}]
    assert 'סוד מוסתר' not in json.dumps(slides, ensure_ascii=False)


def test_odp_notes_and_hidden_style(tmp_path):
    path = tmp_path / 'guide.odp'
    ns = ' '.join(f'xmlns:{k}="{v}"' for k, v in parser.ODF.items())
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('mimetype', 'application/vnd.oasis.opendocument.presentation')
        z.writestr('content.xml', f'<root {ns}><style:style style:name="hidden"><style:drawing-page-properties presentation:visibility="hidden"/></style:style><draw:page draw:name="s1"><text:p>Visible</text:p><presentation:notes><text:p>Speaker only</text:p></presentation:notes></draw:page><draw:page draw:style-name="hidden"><text:p>Secret</text:p></draw:page></root>')
    slides = parser.parse(path)
    assert len(slides) == 1 and slides[0]['text'] == 'Visible' and slides[0]['notes'] == 'Speaker only'


def test_text_is_ready_before_renderer_without_gemini(tenant):
    meta = upload(); decks.tick('acme')
    assert meta['presentation'] and meta['rows'] == 0
    assert decks.inventory('acme')[0]['status'] == 'waiting_renderer'
    pages = decks.pages('acme')
    assert len(pages) == 3 and any(p['citations'][0]['content_part'] == 'speaker_notes' for _, p in pages)
    from backend.services.content_documents import collect_page_rows
    rows, errors = collect_page_rows(settings.OUT_ROOT, 'acme')
    assert not errors and len(rows) == 3
    assert all(r['doc_type'] == 'page' and r['citations'][0]['slide_number'] in {1, 3} for r in rows)


def test_visual_render_and_protected_slide_preview(tenant):
    upload(); decks.tick('acme'); render_fixture(); decks.tick('acme')
    item = decks.inventory('acme')[0]
    assert item['status'] == 'ready'
    image = decks.slide_preview('acme', item['id'], '258')
    assert image.read_bytes().startswith(b'\x89PNG')
    sources = decks.media_sources('acme')
    assert len([s for _, s in sources if s['provider'] == 'presentation']) == 2
    assert any(s['provider'] == 'presentation_video' and s['part'].endswith('.mp4') for _, s in sources)
    with pytest.raises(KeyError):
        decks.slide_preview('acme', item['id'], '257')
    with pytest.raises(KeyError):
        decks.slide_preview('other', item['id'], '256')
    assert not decks.inventory('acme', allowed_sources=['Other'])


def test_presentation_notes_search_in_catalog_company_and_stale_delete(tenant):
    from backend.services.search_service import _to_product_item
    from backend.services.content_documents import collect_page_rows
    from backend.schemas.search import SearchResponse
    from backend.services.upload_service import delete_upload
    meta = upload(); decks.tick('acme')
    rows, _ = collect_page_rows(settings.OUT_ROOT, 'acme')
    note = next(r for r in rows if r['citations'][0]['content_part'] == 'speaker_notes')
    item = _to_product_item(note, 90)
    assert media.filter_response(SearchResponse(results=[item]), 'acme').results
    delete_upload('acme', meta['file_id'])
    assert not media.filter_response(SearchResponse(results=[item]), 'acme').results


def test_invalid_replacement_preserves_original_and_last_good(tenant):
    from backend.services.upload_service import save_upload, UploadError
    meta = upload(); decks.tick('acme')
    with pytest.raises(UploadError):
        save_upload('acme', 'Manuals', 'guide.pptx', b'corrupt')
    assert decks.sources('acme')[0]['upload_id'] == meta['file_id']
    assert decks.pages('acme')


def test_public_google_export_and_blocked_no_credentials(tmp_path, monkeypatch):
    from backend.core import http_safety
    from requests import Response
    called = []
    def get(url, **kwargs):
        called.append((url, kwargs))
        kwargs['output'].write(pptx_bytes())
        r = Response(); r.status_code = 200; return r
    monkeypatch.setattr(http_safety, 'public_http_get', get)
    url = 'https://docs.google.com/presentation/d/abcde123456789/edit?usp=sharing'
    assert parser.parse(parser.fetch(url, tmp_path))
    assert called[0][0].endswith('/export/pptx') and 'headers' not in called[0][1]
    assert parser.google_slides('https://docs.google.com.evil.invalid/presentation/d/abcde123456789/edit') is None
    def blocked(url, **kwargs):
        kwargs['output'].write(b'<html>Sign in</html>'); r = Response(); r.status_code = 200; return r
    monkeypatch.setattr(http_safety, 'public_http_get', blocked)
    with pytest.raises(DocumentError, match='ציבורי'):
        parser.fetch(url, tmp_path)


def test_download_endpoint_detects_content_without_extension(tmp_path, monkeypatch):
    from requests import Response
    from backend.core import http_safety
    response = Response(); response.status_code = 200; response._content = pptx_bytes()
    response.headers['Content-Type'] = 'application/octet-stream'
    assert parser.is_presentation_response(response)
    def get(url, **kwargs):
        kwargs['output'].write(response.content)
        return response
    monkeypatch.setattr(http_safety, 'public_http_get', get)
    path = parser.fetch('https://example.com/download?id=42', tmp_path)
    assert path.suffix == '.pptx' and len(parser.parse(path)) == 2


def test_retry_previously_blocked_public_presentation(tenant, monkeypatch):
    folder = settings.OUT_ROOT / 'companies/acme/Manuals'
    folder.mkdir(parents=True)
    (folder / 'presentations.jsonl').write_text(json.dumps({'url': 'https://example.com/public.pptx', 'title': 'Public guide', 'error': 'blocked'}) + '\n')
    decks.tick('acme')
    item = decks.inventory('acme')[0]
    assert item['status'] == 'failed'
    def fetch(url, directory):
        path = Path(directory) / 'source.pptx'; path.write_bytes(pptx_bytes()); return path
    monkeypatch.setattr(parser, 'fetch', fetch)
    decks.retry('acme', item['id']); decks.tick('acme')
    assert decks.pages('acme') and decks.inventory('acme')[0]['status'] == 'waiting_renderer'


def test_crawler_keeps_public_presentation_manifest_and_link(tmp_path, monkeypatch):
    from tests.test_content_crawl import _no_network
    from pipeline.config import SiteConfig
    from pipeline.crawler import crawl_site
    url = 'https://example.com/help'
    deck_url = 'https://docs.google.com/presentation/d/abcde123456789/edit'
    _no_network(monkeypatch, {url: f'<h1>Product guide</h1><a href="{deck_url}">Presentation</a>'})
    def fetch(url, directory):
        path = Path(directory) / 'public.pptx'; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(pptx_bytes()); return path
    monkeypatch.setattr(parser, 'fetch', fetch)
    crawl_site(SiteConfig(name='Manuals', start_urls=[url], allowed_hosts=['example.com'], kind='content'), str(tmp_path), run_id='presentation-fixture')
    entries = [json.loads(line) for line in (tmp_path / 'Manuals/presentations.jsonl').read_text().splitlines()]
    assert entries[0]['url'] == deck_url


def test_glassix_notes_keep_slide_and_public_hyperlinks(tenant):
    from backend.services.glassix_kb import published_documents, plain_text
    upload(); decks.tick('acme')
    products, pages = published_documents('acme', True)
    assert not products
    payload = plain_text('\n'.join(part for page in pages for part in page['parts']))
    assert 'הערות מרצה' in payload and 'https://example.com/manual' in payload
    assert 'סוד מוסתר' not in payload


def test_limit_500_slides_is_not_silent_truncation(tmp_path):
    path = tmp_path / 'long.pptx'
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('ppt/presentation.xml', f'<p:presentation xmlns:p="{P}"><p:sldIdLst>' + '<p:sldId/>' * 501 + '</p:sldIdLst></p:presentation>')
    with pytest.raises(DocumentError, match='500'):
        parser.parse(path)


def test_failed_refresh_keeps_preview_and_ready_tick_does_not_rewrite(tenant):
    from backend.services.upload_service import save_upload
    upload(); decks.tick('acme'); render_fixture(); decks.tick('acme')
    item = decks.inventory('acme')[0]
    state = decks.root('acme') / item['id'] / 'state.json'
    original_stamp = state.stat().st_mtime_ns
    decks.tick('acme')
    assert state.stat().st_mtime_ns == original_stamp
    preview = decks.slide_preview('acme', item['id'], '256').read_bytes()
    save_upload('acme', 'Manuals', 'guide.pptx', pptx_bytes(note='Updated speaker instruction'))
    decks.tick('acme')
    job = next(p for p in decks.jobs_root().iterdir() if p.is_dir())
    atomic_json(job / 'result.json', {'ok': False, 'error': 'fixture unavailable'})
    decks.tick('acme')
    assert decks.inventory('acme')[0]['status'] == 'failed'
    assert decks.inventory('acme')[0]['slides'][0]['preview_ready']
    assert decks.slide_preview('acme', item['id'], '256').read_bytes() == preview
    assert any(p['markdown'] == 'Updated speaker instruction' for _, p in decks.pages('acme'))


def test_deleted_source_is_not_restored_by_late_conversion(tenant):
    from backend.services.upload_service import delete_upload
    meta = upload(); decks.tick('acme'); render_fixture()
    delete_upload('acme', meta['file_id']); decks.tick('acme')
    assert decks.pages('acme') == [] and decks.media_sources('acme') == []


def test_deleted_presentation_media_is_unavailable_before_next_worker_tick(tenant):
    from backend.services.upload_service import delete_upload
    meta = upload(); decks.tick('acme'); render_fixture(); decks.tick('acme'); media.sync_sources('acme')
    assets = media.list_assets('acme')
    assert assets
    delete_upload('acme', meta['file_id'])
    assert not media.list_assets('acme')
    with pytest.raises(KeyError):
        media.get_asset('acme', assets[0]['id'])


def test_slide_api_enforces_company_authentication(tenant, monkeypatch):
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
    response = client.post('/v1/admin/uploads?index=Manuals&filename=guide.pptx', headers=headers, content=pptx_bytes())
    assert response.status_code == 200, response.text
    assert response.json()['upload']['presentation']
    decks.tick('acme'); render_fixture(); decks.tick('acme')
    url = decks.inventory('acme')[0]['slides'][0]['url']
    assert client.get(url).status_code == 401
    assert client.get(url.replace('/acme/', '/other/'), headers=headers).status_code == 403
    result = client.get(url, headers=headers)
    assert result.status_code == 200 and result.content.startswith(b'\x89PNG')
    assert result.headers['cache-control'] == 'private, no-store'
    assert client.get(url.replace('/256', '/257'), headers=headers).status_code == 404


def test_restored_paths_rebind_to_isolated_staging(tenant, tmp_path, monkeypatch):
    upload(); decks.tick('acme'); render_fixture(); decks.tick('acme')
    item = decks.inventory('acme')[0]
    staging = tmp_path / 'recovered'
    shutil.copytree(settings.STATE_ROOT, staging)
    monkeypatch.setattr(settings, 'STATE_ROOT', staging)
    preview = decks.slide_preview('acme', item['id'], '256')
    assert preview.is_relative_to(staging)
    assert decks.pages('acme')


@pytest.mark.parametrize('kind', ['catalog', 'content'])
def test_both_index_kinds_search_notes_and_visual_only_knowledge_with_mcp(tenant, monkeypatch, kind):
    from backend.services.company_service import company_service
    from backend.services.upload_service import save_upload, load_upload_products
    from backend.services.search_service import InMemoryCatalogIndex, _to_product_item
    from backend.schemas.search import SearchResponse
    from backend.mcp.tools import _page_answers
    from backend.services import media_provider as provider
    from backend.services.glassix_kb import published_documents, plain_text
    from tests.test_media_knowledge import extracted
    tenant[1]['kind'] = kind
    monkeypatch.setattr(company_service, 'company_data_types', lambda cid: [kind])
    monkeypatch.setattr(media, 'api_key', lambda *args: 'fixture-only')
    monkeypatch.setattr(provider, 'extract', lambda *args, **kwargs: extracted('הידית הכחולה מסתובבת ימינה'))
    atomic_json(media.root('acme') / 'config.json', {**media.DEFAULTS, 'verified': True})
    save_upload('acme', 'Manuals', 'guide.pptx', pptx_bytes(note='maintenance interval ninety days'), 'SKU-FIXTURE')
    decks.tick('acme'); render_fixture(); decks.tick('acme')
    media.sync_sources('acme')
    for _ in range(3):
        media.process_one('acme')
    rows = media.search_rows('acme')
    assert rows and all(r['citations'][0]['slide_number'] in {1, 3} for r in rows)
    assert all(r['citations'][0]['product_id'] == 'SKU-FIXTURE' for r in rows)
    assert load_upload_products('acme') == []
    settings.OUT_ROOT.mkdir(parents=True, exist_ok=True)
    index = InMemoryCatalogIndex(); index.build_from_root(str(settings.OUT_ROOT))
    found, _ = index.search('maintenance interval ninety days', company_id='acme', limit=3, include_related=False)
    note = next(_to_product_item(row, score) for row, score, _ in found
                if row['citations'][0]['content_part'] == 'speaker_notes')
    assert _page_answers([note])[0]['citations'][0]['slide_number'] == 1
    visual = _to_product_item(rows[0], 90)
    assert media.filter_response(SearchResponse(results=[note, visual]), 'acme').count == 2
    assert _page_answers([visual])[0]['citations'][0]['content_part'] == 'media'
    token = media.reader_sources.set(('Other',))
    try:
        assert not media.filter_response(SearchResponse(results=[note, visual]), 'acme').results
    finally:
        media.reader_sources.reset(token)
    products, pages = published_documents('acme', True)
    payload = plain_text('\n'.join(part for page in pages for part in page['parts']))
    assert not products and 'הידית הכחולה' in payload and 'הערות מרצה' in payload
    assert 'https://example.com/manual' in payload
