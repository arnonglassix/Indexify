"""Evidence-first ranking; unknown coverage never becomes a completeness claim."""
from typing import Any


def select_strategy(candidates: list[dict[str, Any]], required: list[str]) -> dict[str, Any]:
    required = set(required)
    evaluated = []
    for raw in candidates:
        row = dict(raw)
        accepted, attempted = max(0, row.get('accepted', 0)), max(0, row.get('attempted', 0))
        expected = row.get('expected')
        known = bool(row.get('inventory_complete') and isinstance(expected, int) and expected > 0)
        coverage = min(1.0, accepted / expected) if known else None
        types = set(row.get('verified_types') or [])
        complete = known and accepted == expected and required <= types
        eligible = bool(accepted and attempted >= accepted and not row.get('blocked'))
        seconds = row.get('elapsed_seconds', 0)
        speed = accepted * 60 / seconds if seconds and seconds > 0 else None
        row.update(eligible=eligible, complete=bool(eligible and complete), coverage=coverage,
                   missing_types=sorted(required - types), items_per_minute=round(speed, 2) if speed is not None else None)
        evaluated.append(row)
    eligible = [row for row in evaluated if row['eligible']]
    if not eligible:
        return {'status': 'unverified', 'selected': None, 'candidates': evaluated,
                'reason': 'לא אומתה שיטת סחיבה עם תוכן תקין; נשמרו ההגדרות הקיימות.'}
    # Speed only breaks ties on the same measured benchmark. A landing page
    # cannot fairly race an API that fetched an entire article inventory.
    benchmarks = {row.get('benchmark') for row in eligible}
    speed_comparable = len(benchmarks) == 1 and all(benchmarks) and all(row['items_per_minute'] is not None for row in eligible)
    def rank(row):
        return (row['complete'], len(required) - len(row['missing_types']),
                row['coverage'] if row['coverage'] is not None else -1,
                row['accepted'] / row['attempted'],
                row['items_per_minute'] if speed_comparable else 0)
    chosen = max(eligible, key=rank)
    return {'status': 'verified' if chosen['complete'] else 'provisional', 'selected': chosen['method'],
            'speed_comparable': speed_comparable, 'candidates': evaluated,
            'reason': ('נבחרה שיטה שכיסתה את כל הפריטים הידועים וסוגי התוכן שנדרשו.' if chosen['complete'] else
                       'בחירה זמנית: כיסוי מלא של המידע וסוגי התוכן טרם אומת.') +
                      (' המהירות שימשה להכרעה בין מדידות באותו היקף.' if speed_comparable and len(eligible) > 1 else
                       ' לא הוכרעה עדיפות במהירות ללא מדידות באותו היקף.')}
