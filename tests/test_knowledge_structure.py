import json
from types import SimpleNamespace
import zipfile

import pytest

from backend.services import knowledge_structure as tree, knowledge_migration as migration, browser_capture

ROOT = 'https://sendix.wyze1.info/#/'


def url(identifier):
    return ROOT + 'object/view/' + identifier


@pytest.fixture
def source(tmp_path, monkeypatch):
    from backend.core.config import settings
    from backend.services.index_service import index_service
    monkeypatch.setattr(settings, 'STATE_ROOT', tmp_path)
    monkeypatch.setattr(index_service, 'get_indexes', lambda company: [
        {'name': 'Mine', 'kind': 'content', 'start_urls': [ROOT]}] if company == 'alpha' else [])
    nodes = [{'url': ROOT, 'title': 'Source', 'kind': 'folder'},
             {'url': url('db'), 'title': 'Sendix DB', 'kind': 'folder'},
             {'url': url('folder'), 'title': 'Support', 'kind': 'folder'},
             {'url': url('empty'), 'title': 'Empty', 'kind': 'folder'},
             {'url': url('article'), 'title': 'Article', 'kind': 'article'}]
    edges = [{'parent': parent, 'child': child} for parent, child in [
        (ROOT, url('db')), (ROOT, url('folder')), (url('db'), url('folder')),
        (url('db'), url('empty')), (ROOT, url('article')), (url('folder'), url('article'))]]
    return {'root_url': ROOT, 'completed': True, 'nodes': nodes, 'edges': edges}


def test_folder_ids_empty_folders_and_shortcut_removal_survive_export(source, tmp_path, monkeypatch):
    tree.save('alpha', 'Mine', source)
    folder = tmp_path / 'capture'
    folder.mkdir()
    payload = SimpleNamespace(url=url('article'), title='Article', text='body', resources=[])
    (folder / 'original.docx').write_bytes(migration.enrich(browser_capture.document(payload.url, payload.title, payload.text), payload))
    monkeypatch.setattr(migration.upload_service, 'list_uploads', lambda *args: [{'file_id': 'one', 'filename': 'browser-one.docx', 'status': 'ready'}])
    monkeypatch.setattr(migration.upload_service, '_folder', lambda *args: folder)
    with zipfile.ZipFile(migration.export_source('alpha', 'Mine')) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        article = manifest['articles'][0]
        assert article['hierarchy_paths'] == [['Sendix DB', 'Support']]
        assert article['hierarchy'] == ['Sendix DB', 'Support']
        folders = {f['title']: f for f in manifest['folders']}
        assert folders['Support']['parent_ids'] == [folders['Sendix DB']['id']]
        assert folders['Empty']['parent_ids'] == [folders['Sendix DB']['id']]
        assert article['folder_ids'] == [folders['Support']['id']]
        assert json.loads(archive.read('structure.json'))['articles'][0]['folder_ids'] == article['folder_ids']
        assert manifest['report']['scope']['hierarchy']['captured_articles_mapped'] is True
        assert manifest['report']['complete_migration'] is False
        assert '<nav>Sendix DB / Support</nav>' in archive.read(article['html']).decode()
        assert 'Empty' in archive.read('index.html').decode()


def test_same_names_and_multiple_memberships_remain_distinct(source):
    source['nodes'].append({'url': url('second'), 'title': 'Support', 'kind': 'folder'})
    source['edges'] += [{'parent': ROOT, 'child': url('second')}, {'parent': url('second'), 'child': url('article')}]
    tree.save('alpha', 'Mine', source)
    articles = [{'url': url('article')}, {'url': url('missing')}]
    folders, report = tree.apply('alpha', 'Mine', articles)
    assert len([f for f in folders if f['title'] == 'Support']) == 2
    assert len(articles[0]['folder_ids']) == 2
    assert articles[0]['hierarchy'] == []
    assert report['articles_unassigned'] == 1
    assert report['captured_articles_mapped'] is False


def test_partial_run_does_not_replace_completed_tree_and_origins_are_fenced(source):
    tree.save('alpha', 'Mine', source)
    partial = {**source, 'completed': False, 'nodes': source['nodes'][:1], 'edges': []}
    tree.save('alpha', 'Mine', partial)
    assert tree.load('alpha', 'Mine')['completed'] is True
    assert tree.load('beta', 'Mine') is None
    assert tree.load('alpha', 'Other') is None
    source['nodes'][1]['url'] = 'https://consist.wyze1.info/#/object/view/db'
    with pytest.raises(ValueError):
        tree.save('alpha', 'Mine', source)


def test_cycles_and_excessive_depth_are_rejected(source):
    source['edges'].append({'parent': url('folder'), 'child': url('db')})
    with pytest.raises(ValueError):
        tree.save('alpha', 'Mine', source)
    nodes = [{'url': ROOT, 'title': 'Root', 'kind': 'folder'}]
    edges = []
    for i in range(32):
        nodes.append({'url': url(str(i)), 'title': str(i), 'kind': 'folder'})
        edges.append({'parent': nodes[-2]['url'], 'child': nodes[-1]['url']})
    with pytest.raises(ValueError):
        tree.save('alpha', 'Mine', {'root_url': ROOT, 'completed': True, 'nodes': nodes, 'edges': edges})
