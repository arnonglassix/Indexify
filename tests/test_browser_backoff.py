from pipeline.crawler import browser_backoff as backoff


def test_cooldown_survives_callers_and_is_shared_per_origin(tmp_path, monkeypatch):
    clock = [100000.0]
    monkeypatch.setattr(backoff.time, 'time', lambda: clock[0])
    first = {'urls': ['https://source.invalid/a'], 'company': 'alpha'}
    second = {'urls': ['https://source.invalid/b'], 'company': 'beta'}
    assert backoff.failed(tmp_path, first) == 900
    assert backoff.remaining(tmp_path, second) == 900
    assert backoff.remaining(tmp_path, {'urls': ['https://other.invalid/']}) == 0
    clock[0] += 901
    assert backoff.remaining(tmp_path, first) == 0
    assert backoff.failed(tmp_path, first) == 1800
    for _ in range(8):
        backoff.failed(tmp_path, first)
    assert backoff.remaining(tmp_path, second) == 21600
    backoff.succeeded(tmp_path, first)
    assert backoff.remaining(tmp_path, second) == 0


def test_backend_and_frontend_share_retry_after(tmp_path, monkeypatch):
    monkeypatch.setattr(backoff.time, 'time', lambda: 100000.0)
    frontend = {'urls': ['https://sendix.wyze1.info/#/']}
    backend = {'urls': ['https://sendix.backend.wyze1.info/Services/']}
    assert backoff.failed(tmp_path, backend, '7200') == 7200
    assert backoff.remaining(tmp_path, frontend) == 7200
    assert backoff.failed(tmp_path, frontend, 'bad') >= 7200
    assert backoff.retry_seconds('Fri, 02 Jan 1970 05:46:50 GMT') == 7210


def test_cooldown_blocks_commands_but_allows_close(tmp_path, monkeypatch):
    import pytest
    from pipeline.crawler import local_browser as bridge
    monkeypatch.setattr(bridge, 'root', lambda: tmp_path)
    monkeypatch.setattr(bridge, 'status', lambda _: {'available': True})
    spec = {'urls': ['https://source.invalid/']}
    backoff.failed(tmp_path, spec)
    with pytest.raises(RuntimeError):
        bridge.enqueue(spec, 'open')
    assert bridge.enqueue(spec, 'close')
