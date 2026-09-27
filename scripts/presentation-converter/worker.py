"""Offline, unprivileged LibreOffice worker. It has no application credentials."""
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile


def convert(folder):
    import uno
    from com.sun.star.beans import PropertyValue
    from com.sun.star.document.MacroExecMode import NEVER_EXECUTE
    from com.sun.star.document.UpdateDocMode import NO_UPDATE
    def props(**values):
        return tuple(PropertyValue(Name=k, Value=v) for k, v in values.items())
    request = json.loads((folder / 'request.json').read_text())
    name = request.get('input', '')
    if not re.fullmatch(r'input\.(pptx|ppsx|ppt|odp)', name):
        raise ValueError('Unsupported file')
    source = folder / name
    if source.is_symlink() or not 0 < source.stat().st_size <= 50_000_000:
        raise ValueError('Invalid source size')
    if name != 'input.ppt':
        with zipfile.ZipFile(source) as archive:
            if sum(i.file_size for i in archive.infolist()) > 300_000_000:
                raise ValueError('Expanded source too large')
    with tempfile.TemporaryDirectory(prefix='impress-') as profile:
        pipe = 'indexify_' + uuid.uuid4().hex
        process = subprocess.Popen(['soffice', '--headless', '--nologo', '--nodefault', '--nofirststartwizard', '--norestore',
            '-env:UserInstallation=' + Path(profile).as_uri(), f'--accept=pipe,name={pipe};urp;StarOffice.ComponentContext'],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        document = None
        try:
            context = uno.getComponentContext()
            resolver = context.ServiceManager.createInstanceWithContext('com.sun.star.bridge.UnoUrlResolver', context)
            remote = None
            for _ in range(100):
                try:
                    remote = resolver.resolve(f'uno:pipe,name={pipe};urp;StarOffice.ComponentContext')
                    break
                except Exception:
                    time.sleep(.1)
            if remote is None:
                raise RuntimeError('Renderer unavailable')
            desktop = remote.ServiceManager.createInstanceWithContext('com.sun.star.frame.Desktop', remote)
            document = desktop.loadComponentFromURL(source.as_uri(), '_blank', 0,
                props(Hidden=True, ReadOnly=True, MacroExecutionMode=NEVER_EXECUTE, UpdateDocMode=NO_UPDATE))
            if document is None or not document.supportsService('com.sun.star.presentation.PresentationDocument'):
                raise ValueError('Not a readable presentation')
            count = document.getDrawPages().getCount()
            if not 0 < count <= 500:
                raise ValueError('Slide limit exceeded')
            if name == 'input.ppt':
                document.storeToURL((folder / 'normalized.pptx').as_uri(), props(FilterName='Impress MS PowerPoint 2007 XML', Overwrite=True))
            document.storeToURL((folder / 'render.pdf').as_uri(), props(FilterName='impress_pdf_Export', Overwrite=True,
                FilterData=props(ExportHiddenSlides=False, ExportNotesPages=False, ExportNotes=False)))
            if (folder / 'render.pdf').stat().st_size > 300_000_000:
                raise ValueError('Rendered output too large')
        finally:
            if document is not None:
                document.close(True)
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()


def serve():
    import fcntl
    base = Path('/jobs')
    # One worker per queue, released automatically on container restart.
    with (base / '.worker.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            for folder in sorted(base.iterdir()):
                if not re.fullmatch(r'[a-f0-9]{64}', folder.name) or folder.is_symlink() or not folder.is_dir():
                    continue
                if not (folder / 'request.json').is_file() or (folder / 'result.json').exists():
                    continue
                child = subprocess.Popen([sys.executable, __file__, '--one', str(folder)], start_new_session=True,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                try:
                    code = child.wait(timeout=180)
                    result = {'ok': code == 0}
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL); child.wait()
                    result = {'ok': False}
                if not result['ok']:
                    result['error'] = 'המרת המצגת נכשלה: קובץ פגום, נעול, חורג מהמגבלה או מזמן העיבוד'
                temporary = folder / 'result.tmp'
                temporary.write_text(json.dumps(result), encoding='utf-8')
                temporary.replace(folder / 'result.json')
            time.sleep(2)


if __name__ == '__main__':
    if len(sys.argv) == 3 and sys.argv[1] == '--one':
        convert(Path(sys.argv[2]).resolve())
    else:
        serve()
