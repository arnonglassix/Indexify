"""Import only the crawler's leaf helpers in standalone browser workers.

pipeline.__init__ eagerly loads the entire catalog CLI (PDF, media, AI and other
optional providers). The isolated browser service needs none of those extras.
Its private process exposes package paths for the four shared leaf modules only.
Already-imported packages, such as in host regression tests, remain untouched.
"""
import sys
from types import ModuleType


def leaf_packages(project):
    for name, folder in (('pipeline', project / 'pipeline'), ('pipeline.crawler', project / 'pipeline' / 'crawler')):
        if name not in sys.modules:
            package = ModuleType(name)
            package.__path__ = [str(folder)]
            package.__package__ = name
            sys.modules[name] = package
