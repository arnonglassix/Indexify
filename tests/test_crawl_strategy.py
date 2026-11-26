from backend.services.crawl_strategy import select_strategy


def candidate(method, accepted=10, seconds=10, **extra):
    return {'method': method, 'accepted': accepted, 'attempted': 10, 'expected': 10,
            'inventory_complete': True, 'verified_types': ['pages'], 'elapsed_seconds': seconds,
            'benchmark': 'same_pages', **extra}


def test_complete_slow_capture_beats_fast_incomplete():
    result = select_strategy([candidate('fast', accepted=8, seconds=1), candidate('complete', seconds=100)], ['pages'])
    assert result['selected'] == 'complete' and result['status'] == 'verified'


def test_speed_breaks_tie_only_for_identical_benchmark():
    assert select_strategy([candidate('slow'), candidate('fast', seconds=1)], ['pages'])['selected'] == 'fast'
    result = select_strategy([candidate('slow'), candidate('fast', seconds=1, benchmark='different_pages')], ['pages'])
    assert result['selected'] == 'slow' and not result['speed_comparable']


def test_unknown_coverage_and_missing_files_are_never_complete():
    result = select_strategy([candidate('sample', expected=None)], ['pages', 'pdf'])
    assert result['status'] == 'provisional'
    assert result['candidates'][0]['coverage'] is None
    assert result['candidates'][0]['missing_types'] == ['pdf']
    overcount = select_strategy([candidate('duplicates', accepted=12, attempted=12)], ['pages'])
    assert overcount['status'] == 'provisional'


def test_blocked_candidate_cannot_win_and_untried_has_no_speed():
    result = select_strategy([candidate('blocked', blocked=True), candidate('untried', accepted=0, attempted=0, elapsed_seconds=0)], ['pages'])
    assert result['selected'] is None and result['status'] == 'unverified'
    assert result['candidates'][1]['items_per_minute'] is None


def test_only_fully_verified_choice_is_applied_to_next_crawl():
    from backend.services.content_calibration import apply_content_plan
    verified = select_strategy([candidate('http')], ['pages'])
    updated = apply_content_plan({'name': 'fixture'}, {'strategy_evaluation': verified})
    assert updated['preferred_collection_method'] == 'http'
    provisional = select_strategy([candidate('http', expected=None)], ['pages'])
    assert apply_content_plan(updated, {'strategy_evaluation': provisional})['preferred_collection_method'] == ''


def test_verified_http_choice_skips_api_seed():
    from types import SimpleNamespace
    from pipeline.crawler.engine import _SiteCrawl
    # Without the preference guard this object cannot access discovery/session;
    # the selected HTTP path must not make an extra API request.
    crawl = SimpleNamespace(cfg=SimpleNamespace(preferred_collection_method='http'))
    assert _SiteCrawl._seed_from_help_center_articles(crawl) is None
