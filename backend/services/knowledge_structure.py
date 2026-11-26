"""Observed source-folder graph, scoped like browser captures and included in backups."""
import hashlib
import json
from urllib.parse import urlsplit

from . import upload_service
from .catalog_storage import atomic_json
from .chrome_sources import article_in_source


def _source(company, source):
    from .index_service import index_service
    row = next((r for r in index_service.get_indexes(company) if r['name'] == source), None)
    if not row or row.get('kind') != 'content' or not row.get('start_urls'):
        raise ValueError('מקור הידע לא נמצא')
    probe = row['start_urls'][0].split('#')[0] + '#/object/view/scope'
    if not article_in_source(probe, row['start_urls']):
        raise ValueError('מקור הדפדפן אינו נתמך')
    return row['start_urls']


def _path(company, source, starts, complete):
    key = hashlib.sha256((source + '\n' + starts[0]).encode()).hexdigest()
    return upload_service.uploads_root(company) / ('.structure-' + key + ('.json' if complete else '.pending.json'))


def validate(graph, starts):
    root = graph['root_url']
    if (root != starts[0] or len(graph['nodes']) > 5000 or len(graph['edges']) > 20000
            or len(json.dumps(graph, ensure_ascii=False).encode('utf-8')) > 8_000_000):
        raise ValueError('מבנה עץ הידע אינו תקין')
    nodes = {}
    for node in graph['nodes']:
        url = node['url']
        if url in nodes or (url != root and not article_in_source(url, starts)):
            raise ValueError('פריט בעץ אינו שייך למקור שנבחר')
        if node['kind'] not in {'folder', 'article'} or len(node['title']) > 500:
            raise ValueError('פריט בעץ אינו תקין')
        nodes[url] = node
    if root not in nodes or nodes[root]['kind'] != 'folder':
        raise ValueError('שורש עץ הידע חסר')
    parents = {url: set() for url in nodes}
    for edge in graph['edges']:
        parent, child = edge['parent'], edge['child']
        if parent not in nodes or child not in nodes or nodes[parent]['kind'] != 'folder' or child == root:
            raise ValueError('קשר תיקיות אינו תקין')
        parents[child].add(parent)
    active, depths, counts = set(), {}, {}
    def visit(url, trail=0):
        if url in active or trail > 30:
            raise ValueError('מחזור או עומק חריג בעץ הידע')
        if url in depths:
            return depths[url]
        active.add(url)
        depth = 1 + max((visit(parent, trail + 1) for parent in parents[url]), default=0)
        counts[url] = sum(counts[parent] for parent in parents[url]) if parents[url] else 1
        if depth > 30 or counts[url] > 100:
            raise ValueError('עומק או מספר נתיבים חריג בעץ הידע')
        active.remove(url)
        depths[url] = depth
        return depth
    for url in nodes:
        visit(url)
    if sum(counts.values()) > 20000:
        raise ValueError('יותר מדי מופעי תיקיות בעץ הידע')
    return nodes, parents


def save(company, source, graph):
    starts = _source(company, source)
    validate(graph, starts)
    path = _path(company, source, starts, graph['completed'])
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(path, graph)
    return {'ok': True}


def load(company, source):
    try:
        starts = _source(company, source)
        # An interrupted refresh must not replace the last completed graph.
        for complete in (True, False):
            path = _path(company, source, starts, complete)
            if path.is_file() and path.stat().st_size <= 8_000_000:
                graph = json.loads(path.read_text(encoding='utf-8'))
                validate(graph, starts)
                return graph
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return None


def apply(company, source, articles):
    graph = load(company, source)
    if not graph:
        return [], {'status': 'not_collected', 'verified_complete': False}
    nodes, parents = validate(graph, [graph['root_url']])
    root = graph['root_url']
    def ancestors(url):
        found, todo = set(), list(parents[url])
        while todo:
            parent = todo.pop()
            if parent not in found:
                found.add(parent)
                todo.extend(parents[parent])
        return found
    # Root home-page shortcuts do not override a more specific folder observed
    # later. Retain genuinely separate memberships, including equal folder names.
    for url, values in parents.items():
        parents[url] = {p for p in values if not any(p in ancestors(other) for other in values if other != p)}
    ids = {url: hashlib.sha256(url.encode()).hexdigest()[:20] for url in nodes}
    cache = {root: [[]]}
    def paths(url):
        if url not in cache:
            result = []
            for parent in sorted(parents[url]):
                for path in paths(parent):
                    result.append(path + [nodes[url]['title']])
                    if len(result) > 100:
                        raise ValueError('יותר מדי נתיבי תיקיות; נדרשת בדיקת המבנה')
            cache[url] = result
        return cache[url]
    folders = [{'id': ids[url], 'source_id': urlsplit(url).fragment.rsplit('/', 1)[-1],
                'url': url, 'title': node['title'], 'parent_ids': sorted(ids[p] for p in parents[url]),
                'virtual_root': url == root}
               for url, node in sorted(nodes.items()) if node['kind'] == 'folder']
    mapped = 0
    for article in articles:
        url = article['url']
        article['source_id'] = urlsplit(url).fragment.rsplit('/', 1)[-1]
        folder_urls = sorted(parents.get(url, set()))
        article['folder_ids'] = [ids[p] for p in folder_urls]
        article['hierarchy_paths'] = [path for p in folder_urls for path in paths(p) if all(path)]
        article['hierarchy'] = article['hierarchy_paths'][0] if len(article['hierarchy_paths']) == 1 else []
        article['hierarchy_provenance'] = 'observed_navigation'
        article['hierarchy_status'] = 'mapped' if article['hierarchy_paths'] else 'unassigned'
        mapped += bool(article['hierarchy_paths'])
    return folders, {'status': 'observed_navigation', 'queue_completed': graph['completed'],
                     'articles_mapped': mapped, 'articles_unassigned': len(articles) - mapped,
                     'captured_articles_mapped': graph['completed'] and mapped == len(articles),
                     'folders': len(folders), 'verified_complete': False}
