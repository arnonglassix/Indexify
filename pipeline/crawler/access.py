"""Recognize security interstitials without treating them as knowledge content.

A blocked page is classified, never solved: the crawler stops, names the kind of
block and the Ray ID the site's administrator can look up, and keeps the last
published catalog. The way through is one the site's owner grants (see
pipeline/source_auth.normalize_access_header), not a disguised browser.
"""
import re

from bs4 import BeautifulSoup

from ..source_auth import SourceLoginError

# Cloudflare's numbered error pages. 1015 is a rate limit the crawler can avoid by
# slowing down; the others are rules only the site's owner can change.
_CLOUDFLARE_CODES = {
    '1015': 'rate_limited',
    '1020': 'waf_rule',
    '1010': 'browser_signature',
    '1005': 'ip_or_country', '1006': 'ip_or_country', '1007': 'ip_or_country',
    '1008': 'ip_or_country', '1009': 'ip_or_country', '1012': 'ip_or_country',
}
OWNER_ONLY_BLOCKS = frozenset({'challenge', 'waf_rule', 'browser_signature', 'ip_or_country'})
_ERROR_CODE =re.compile(r'error(?:\s+code)?\s*:?\s*(10\d\d)\b', re.I)
_RAY_ID = re.compile(r'ray\s*id\s*:?\s*(?:<[^>]*>\s*)*([0-9a-f]{16})\b', re.I)

MESSAGES = {
    'challenge': 'האתר מציג אימות אבטחה של Cloudflare. הכניסה למאגר הידע לא אומתה. נדרש אישור גישה לסורק מצד מנהל האתר או מקור ייבוא מורשה.',
    'waf_rule': 'חוק אבטחה של Cloudflare באתר חוסם את הסורק (שגיאה 1020). רק מנהל האתר יכול לאשר את הגישה.',
    'browser_signature': 'Cloudflare חוסם את הסורק לפי סוג הדפדפן (שגיאה 1010). רק מנהל האתר יכול לאשר את הגישה.',
    'ip_or_country': 'Cloudflare חוסם את כתובת השרת או את המדינה שלו. רק מנהל האתר יכול לאשר את הגישה.',
    'forbidden': 'האתר מסרב לגישה (HTTP 403). נדרש אישור גישה לסורק מצד מנהל האתר או מקור ייבוא מורשה.',
}


def _header(headers, name):
    try:
        for key, value in dict(headers or {}).items():
            if str(key).lower() == name:
                return str(value)
    except Exception:
        return ''
    return ''


def ray_id(html='', headers=None):
    """The Ray ID of a Cloudflare response: the header's id without the data-centre suffix, or the page's."""
    header = _header(headers, 'cf-ray').split('-')[0].strip().lower()
    if re.fullmatch(r'[0-9a-f]{16}', header):
        return header
    match = _RAY_ID.search(str(html or '')[:200000])
    return match.group(1).lower() if match else ''


class SourceAccessError(SourceLoginError):
    def __init__(self, kind='challenge', ray=''):
        self.kind = kind if kind in MESSAGES else 'challenge'
        self.ray_id = ray
        message = MESSAGES[self.kind]
        super().__init__(f'{message} (Ray ID: {ray})' if ray else message)


def is_security_verification(html):
    soup = BeautifulSoup(str(html or ''), 'lxml')
    for element in soup.select('script, style'):
        element.decompose()
    text = soup.get_text(' ', strip=True).lower()
    # Require the provider and its interstitial wording together. An ordinary
    # help article mentioning Cloudflare must remain collectable.
    if len(text) > 6000 or 'cloudflare' not in text:
        return False
    return ('performing security verification' in text
            or ('verification successful' in text and 'waiting for' in text and 'to respond' in text)
            or ('just a moment' in text and any(token in str(html).lower() for token in ('challenge-platform', 'cf-ray', 'browser integrity check'))))


def classify_block(status, html='', headers=None):
    """What kind of block a response is, or None when it is an ordinary page or error.

    Returns {'kind', 'ray_id', 'status'}; kind is one of rate_limited, challenge,
    waf_rule, browser_signature, ip_or_country or forbidden."""
    status = int(status or 0)
    body = str(html or '')[:200000]
    from_cloudflare = bool(_header(headers, 'cf-ray')) or 'cloudflare' in _header(headers, 'server').lower()
    if status == 429:
        return {'kind': 'rate_limited', 'ray_id': ray_id(body, headers), 'status': status}
    low = body.lower()
    # Cloudflare's numbered pages are errors; a 200 page naming them is an article about them.
    if status >= 400 and ('cloudflare' in low or from_cloudflare):
        match = _ERROR_CODE.search(low)
        if match and match.group(1) in _CLOUDFLARE_CODES:
            return {'kind': _CLOUDFLARE_CODES[match.group(1)], 'ray_id': ray_id(body, headers), 'status': status}
        if 'you are being rate limited' in low:
            return {'kind': 'rate_limited', 'ray_id': ray_id(body, headers), 'status': status}
    if is_security_verification(body) or (status in {403, 429, 503} and 'cloudflare' in low
                                          and any(token in low for token in ('just a moment', 'challenges.cloudflare.com', 'cf-turnstile'))):
        return {'kind': 'challenge', 'ray_id': ray_id(body, headers), 'status': status}
    if status == 403 and from_cloudflare:
        return {'kind': 'forbidden', 'ray_id': ray_id(body, headers), 'status': status}
    return None


def require_source_content(html):
    if is_security_verification(html):
        raise SourceAccessError('challenge', ray_id(html))
