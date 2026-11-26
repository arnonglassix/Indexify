import asyncio
import time

from pipeline.crawler.browser_jobs import execute
from pipeline.crawler.local_browser import atomic


def test_expired_job_never_navigates(tmp_path):
    async def operation(_):
        raise AssertionError('Must not navigate')
    result = asyncio.run(execute(tmp_path, {'id': 'a' * 32, 'created': time.time() - 100}, operation))
    assert result['reason'] == 'request_expired'


def test_cancel_acknowledged_job(tmp_path):
    job = 'b' * 32
    cancelled = []
    async def operation(_):
        assert (tmp_path / 'acknowledged' / (job + '.json')).exists()
        atomic(tmp_path / 'cancelled' / (job + '.json'), {'at': time.time()})
        try:
            await asyncio.sleep(10)
        finally:
            cancelled.append(True)
    result = asyncio.run(execute(tmp_path, {'id': job, 'created': time.time(), 'spec': {'urls': ['https://fixture.invalid/']}}, operation))
    assert result['reason'] == 'request_expired'
    assert cancelled == [True]
    assert not list((tmp_path / 'acknowledged').glob('*.json'))
