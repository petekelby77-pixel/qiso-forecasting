"""NB-32: official Rock City Read Open Graph + Twitter link-preview meta tags on every HTML page.

Applied centrally in web_service.Handler._send so every route (/, /daily, /daily/report, /versus,
/history, /record, /bankroll, /lab, /simulator) gets the same tags. Idempotent.
"""
from __future__ import annotations

import html
import re

BASE = 'https://qiso-forecasting.onrender.com'
IMAGE = BASE + '/static/rcr-bronze-logo.jpg'
DESCRIPTION = ('Live sports forecasting, closing-line value, sharp signals, and model vs. human tracking '
               '\u2014 powered by QISO.')
MARKER = '<!-- NB-32 link preview -->'

PAGE_NAMES = {
    '/': None,
    '/daily': 'Daily Picks',
    '/daily/report': 'Full Model Report',
    '/versus': 'Human vs Model',
    '/history': 'Pick History & Journal',
    '/record': 'Live Win-Loss Tracker',
    '/bankroll': 'Bankroll',
    '/lab': 'Model Lab',
    '/simulator': 'QISO Simulator',
    '/pros-picks': 'Pros Picks',
    '/opening-lines': 'Opening Line Report',
}

_TITLE_RE = re.compile(r'<title>.*?</title>', re.S | re.I)
_HEAD_RE = re.compile(r'<head[^>]*>', re.I)


def page_title(path: str) -> str:
    name = PAGE_NAMES.get(path)
    return 'Rock City Read \u00b7 Powered by QISO' if not name else f'Rock City Read \u00b7 {name}'


def meta_tags(path: str) -> str:
    e = html.escape
    title = e(page_title(path), quote=True)
    url = e(BASE + (path if path in PAGE_NAMES else '/'), quote=True)
    desc = e(DESCRIPTION, quote=True)
    return (
        MARKER +
        f'<meta property="og:site_name" content="Rock City Read">'
        f'<meta property="og:title" content="{title}">'
        f'<meta property="og:description" content="{desc}">'
        f'<meta property="og:type" content="website">'
        f'<meta property="og:url" content="{url}">'
        f'<meta property="og:image" content="{IMAGE}">'
        f'<meta property="og:image:alt" content="Rock City Read logo">'
        f'<meta name="twitter:card" content="summary_large_image">'
        f'<meta name="twitter:title" content="{title}">'
        f'<meta name="twitter:description" content="{desc}">'
        f'<meta name="twitter:image" content="{IMAGE}">'
        f'<meta name="description" content="{desc}">'
    )


def apply_link_preview(doc: str, path: str = '/') -> str:
    if '<html' not in doc[:2000].lower() or MARKER in doc:
        return doc
    title = '<title>' + html.escape(page_title(path)) + '</title>'
    if _TITLE_RE.search(doc):
        doc = _TITLE_RE.sub(lambda _m: title, doc, count=1)
    tags = meta_tags(path)
    if _TITLE_RE.search(doc):
        doc = _TITLE_RE.sub(lambda m: m.group(0) + tags, doc, count=1)
    else:
        m = _HEAD_RE.search(doc)
        if m:
            doc = doc[:m.end()] + title + tags + doc[m.end():]
        else:
            doc = title + tags + doc
    # never ship the old name
    doc = doc.replace('Rock City Research', 'Rock City Read')
    return doc
