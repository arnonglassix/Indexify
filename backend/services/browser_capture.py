"""Save an explicitly collected browser excerpt through the normal upload flow."""
import hashlib
import io
from xml.sax.saxutils import escape
import zipfile


def document(url, title, text):
    output = io.BytesIO()
    paragraphs = ''.join('<w:p><w:r><w:t xml:space="preserve">' + escape(line) + '</w:t></w:r></w:p>'
                         for line in (title + '\n' + url + '\n' + text).splitlines())
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('[Content_Types].xml', '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        archive.writestr('_rels/.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        archive.writestr('word/document.xml', '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' + paragraphs + '</w:body></w:document>')
    return output.getvalue()


def save(company, source, payload):
    from . import upload_service
    from .index_service import index_service
    row = next((r for r in index_service.get_indexes(company) if r['name'] == source), None)
    from .chrome_sources import article_in_source
    if not row or row.get('kind') != 'content' or not article_in_source(payload.url, row.get('start_urls', [])):
        raise ValueError('Source browser source not found')
    name = 'browser-' + hashlib.sha256(payload.url.encode()).hexdigest()[:20] + '.docx'
    from .knowledge_migration import enrich
    return upload_service.upload_history.save_upload(company, source, name,
                enrich(document(payload.url, payload.title, payload.text), payload))
