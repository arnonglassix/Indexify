import json
import pytest
from pipeline.config import SiteConfig, normalize_vendor_definitions, build_vendor_configs
from pipeline.crawler import crawl_site
from pipeline.crawler.collection import CONTENT_TYPES, normalize
from tests.test_content_crawl import _no_network, LONG_BODY, read_pages


@pytest.mark.parametrize('kind', ['content', 'catalog'])
def test_scope_survives_index_mirror_and_crawler_config(tmp_path, monkeypatch, kind):
    from backend.services.index_service import IndexService
    svc = IndexService(str(tmp_path / 'indexes'))
    monkeypatch.setattr(svc, '_enabled_kinds', lambda cid: ['catalog', 'content'])
    row = {'name': 'Guide', 'kind': kind, 'start_urls': ['https://example.com/help'], 'crawl_content_types': ['pdf', 'presentations']}
    svc.save_indexes('fixture', [row], sync_company=False)
    stored = json.loads(svc.indexes_file('fixture').read_text())
    assert stored['vendors'][0]['crawl_content_types'] == ['pdf', 'presentations']
    definitions = normalize_vendor_definitions(stored['vendors'])
    monkeypatch.setattr('pipeline.config.load_vendor_definitions', lambda: definitions)
    assert build_vendor_configs()[0].crawl_content_types == ['pdf', 'presentations']
    row['crawl_content_types'] = []
    svc.save_indexes('fixture', [row], sync_company=False)
    assert svc.get_indexes('fixture')[0]['needs_recrawl']


def test_defaults_preserved_and_unknown_types_rejected():
    assert normalize(None) == list(CONTENT_TYPES)
    assert normalize([]) == []
    with pytest.raises(ValueError):
        normalize(['unknown'])


@pytest.mark.parametrize('chosen, expected', [(['pages'], []), (['images'], ['image']), (['videos'], ['video'])])
def test_crawl_collects_only_selected_kinds_and_does_not_download_excluded_files(tmp_path, monkeypatch, chosen, expected):
    url = 'https://example.com/help'
    _no_network(monkeypatch, {url: '<title>Guide</title><main>' + LONG_BODY + '<img src="/image.png"><video src="/video.mp4"></video><a href="/deck.pptx">Deck</a><a href="/manual.pdf">PDF</a></main>'})
    def refused(*args, **kwargs):
        raise AssertionError('Excluded document must not be downloaded')
    monkeypatch.setattr('pipeline.crawler.engine.download_file', refused)
    monkeypatch.setattr('pipeline.crawler.presentations.fetch', refused)
    cfg = SiteConfig(name='Help', start_urls=[url], allowed_hosts=['example.com'], kind='content', scope='single', crawl_content_types=chosen)
    crawl_site(cfg, str(tmp_path), run_id='collection-fixture')
    rows = [json.loads(line) for line in (tmp_path / 'Help/media.jsonl').read_text().splitlines() if line.strip()]
    assert [row['kind'] for row in rows] == expected
    text = '\n'.join(r['markdown'] for r in read_pages(tmp_path))
    assert ('bracket' in text) == ('pages' in chosen)
    assert not (tmp_path / 'Help/presentations.jsonl').read_text().strip()


def test_scope_uses_source_management_permission():
    from backend.services.permissions import action_for, sources_touched
    from starlette.requests import Request
    import asyncio
    from concurrent.futures import ThreadPoolExecutor
    path = '/v1/admin/media/crawl-scope'
    assert action_for('PUT', path) == 'sources'
    request = Request({'type': 'http', 'method': 'PUT', 'path': path, 'query_string': b'index=Guide', 'headers': []})
    with ThreadPoolExecutor(max_workers=1) as executor:
        assert executor.submit(asyncio.run, sources_touched(request, 'sources', 'fixture')).result() == ['Guide']


def test_new_content_choices_do_not_reuse_a_partial_page_cache(tmp_path):
    from pipeline.crawler.page_cache import PageCache
    cfg = SiteConfig(name='Help', start_urls=['https://example.com/help'], crawl_content_types=['images'])
    cache = PageCache(str(tmp_path), cfg)
    cache.save(cfg.start_urls[0], '<main>Full text</main>', {'source': 'media', 'markdown': 'Title'}, [], {'ETag': 'old'}, rendered=False)
    assert cache.get(cfg.start_urls[0])
    cfg.crawl_content_types = ['pages', 'images', 'videos']
    assert not PageCache(str(tmp_path), cfg).get(cfg.start_urls[0])


@pytest.mark.parametrize('kind', ['catalog', 'content'])
def test_pdf_only_follows_navigation_and_keeps_all_linked_pdfs_as_documents(tmp_path, monkeypatch, kind):
    from pipeline.crawler.readable import ReadablePage
    url = 'https://example.com/manuals/'
    other = url + 'device/'
    landing = 'https://manuals.example.net/manuals/device/HE-IL/device-homepage.html'
    pdfs = {'https://example.com/one.pdf', 'https://docs.example.net/two.pdf', 'https://manuals.example.net/device.pdf'}
    _no_network(monkeypatch, {url: f'<a href="device/">Device</a><a href="/one.pdf">PDF</a><a href="{landing}">Manual</a>',
                              other: '<a href="https://docs.example.net/two.pdf">PDF</a><a href="https://docs.example.net/">External page</a>',
                              landing: '<a href="/device.pdf">Download PDF</a><a href="chapter.html">Chapter</a>'})
    for name in ['sleep_polite', '_auto_heal_vendor_if_needed']:
        monkeypatch.setattr(f'pipeline.crawler.engine.{name}', lambda *args: None)
    monkeypatch.setattr('pipeline.crawler.engine.PLAYWRIGHT_AVAILABLE', False)
    monkeypatch.setattr('pipeline.crawler.engine.discover_urls', lambda *args, **kwargs: [])
    monkeypatch.setattr('pipeline.crawler.engine.discover_links_via_zendesk_api', lambda *args: [])
    monkeypatch.setattr('pipeline.crawler.media.document_media', lambda *args: [])
    fetched = []
    def download(session, link, out_dir):
        fetched.append(link)
        path = tmp_path / link.rsplit('/', 1)[-1]
        path.write_bytes(b'%PDF-fixture')
        return str(path)
    monkeypatch.setattr('pipeline.crawler.engine.download_file', download)
    monkeypatch.setattr('pipeline.crawler.engine.pdf_document_pages', lambda link, path, **kw: [
        ReadablePage(url=link + '#page=2', title=link.rsplit('/', 1)[-1], markdown='A PDF instruction for replacing the filter.', word_count=8, lang='en', source='pdf')])
    cfg = SiteConfig(name='Help', start_urls=[url], allowed_hosts=['example.com'], kind=kind,
                     scope='site', max_pages=10, max_depth=3, crawl_content_types=['pdf'], js_fallback=False)
    result = crawl_site(cfg, str(tmp_path), run_id='pdf-only-fixture')
    assert set(fetched) == pdfs and len(fetched) == 3
    rows = read_pages(tmp_path)
    assert {r['url'] for r in rows} == {p + '#page=2' for p in pdfs}
    assert all(r['source'] == 'pdf' for r in rows)
    assert result.products_total == 0 and result.pages_captured == 3
    assert result.downloads_completed == 3 and result.downloads_failed == 0


def test_pdf_only_automatically_follows_external_manual_landing_but_not_its_chapters():
    from pipeline.crawler.engine import _enqueue_discovered_links
    from pipeline.crawler.document_links import document_landing
    from collections import deque
    cfg = SiteConfig(name='Manuals', start_urls=['https://example.com/manual/'], allowed_hosts=['example.com'],
                     kind='content', scope='site', crawl_content_types=['pdf'])
    landing = 'https://docs.example.net/manuals/webhelp/device/HE-IL/device-homepage.html'
    queue, downloads, enqueued = deque(), set(), set()
    def enqueue(links, depth):
        _enqueue_discovered_links(links, cfg, depth=depth, queue=queue, seen=set(), enqueued=enqueued,
                                  catalog_links=set(), download_links=downloads)
    enqueue([landing, 'https://other.example.net/shop/', 'http://user:secret@other.example.net/manuals/'], 0)
    assert list(queue) == [(landing, 1)]
    enqueue(['https://docs.example.net/manuals/webhelp/device/HE-IL/chapter.html',
             'https://docs.example.net/manuals/other/', 'https://docs.example.net/manuals/device.pdf'], 1)
    assert list(queue) == [(landing, 1)] and downloads == {'https://docs.example.net/manuals/device.pdf'}
    assert not document_landing('file:///manuals/')
