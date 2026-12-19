"""Focused tests for NB-33: Pros Picks (green glow), Opening Line Report, Public Side, Recap Cards, Streak Sync."""
from __future__ import annotations

import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from qiso import hud_tabs, link_preview, opening_lines, pros_picks, public_splits, record, tools_pages, versus
import web_service


@pytest.fixture(scope='module')
def live_base_url():
    srv = ThreadingHTTPServer(('127.0.0.1', 0), web_service.Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f'http://127.0.0.1:{port}'
    srv.shutdown()
    srv.server_close()


def _get(base: str, path: str) -> tuple[int, str]:
    with urllib.request.urlopen(base + path, timeout=10) as resp:
        return resp.status, resp.read().decode('utf-8', 'replace')


def test_pros_picks_csv_and_page_filters():
    rows = pros_picks.enriched_pros_picks()
    assert len(rows) == 76
    assert all(r['source_url'].startswith('http') for r in rows)

    doc = pros_picks.render_pros_picks_page()
    assert 'Pros Picks' in doc
    assert 'Kelly In Vegas' in doc
    assert 'Teddy Covers' in doc
    assert 'Oskeim Sports' in doc
    assert 'Gianni the Greek' in doc
    assert 'Bill Krackman' in doc
    assert "Marco D'Angelo" in doc
    assert 'Steve Merril' in doc
    assert 'Ralph Michaels' in doc
    assert 'id="pros-capper-select"' in doc
    assert 'data-pros-sport="NFL"' in doc
    assert 'data-pros-stance="AGREE"' in doc
    assert 'id="pros-search"' in doc
    assert 'window.RCR_PROS_PICKS =' in doc
    assert 'not betting advice' in doc.lower()


def test_pros_picks_neon_green_glow_nav_and_sidebar():
    home_tools = hud_tabs.home_sport_buttons_html()
    assert 'class="tool-tab pros-glow" href="/pros-picks"' in home_tools
    assert 'href="/opening-lines"' in home_tools
    assert '.tool-tab.pros-glow' in hud_tabs.TOOLS_CSS
    assert '#00ff88' in hud_tabs.TOOLS_CSS

    doc = pros_picks.render_pros_picks_page()
    assert 'nav-link pros-glow active" href="/pros-picks"' in doc
    assert 'href="/opening-lines"' in doc
    assert '.nav-link.pros-glow' in doc
    assert '#00ff88' in doc


def test_opening_lines_report_commentary_and_youtube_links():
    doc = opening_lines.render_opening_lines_page()
    assert 'id="opening-lines-table"' in doc
    assert 'Seattle Seahawks @ Philadelphia Eagles' in doc
    assert 'Seattle -8.5' in doc
    assert 'Buffalo -2.5' in doc
    assert 'id="teddy-commentary"' in doc
    assert 'id="sharp-youtube-channels"' in doc

    expected_urls = [
        'https://www.youtube.com/@Wagertalk',
        'https://www.youtube.com/playlist?list=PLhz4vN97EdvhP6DadLFdPuAr07niXAkEz',
        'https://www.youtube.com/watch?v=KFdpgPi5cdQ',
        'https://www.youtube.com/watch?v=nzLmRoYBDXE',
        'https://www.youtube.com/watch?v=Y5tNoR5VkKc',
        'https://www.youtube.com/watch?v=Vsg_LNLs_is',
        'https://www.youtube.com/@BettingPros',
        'https://www.youtube.com/@Sharpprosportsbetting',
        'https://www.youtube.com/@TheActionNetwork',
        'https://www.youtube.com/@SportsLine',
    ]
    for url in expected_urls:
        assert url in doc, f'Missing YouTube URL: {url}'


def test_public_side_fade_the_public_in_sharp_action():
    data = public_splits.load_public_splits()
    assert len(data.get('games') or []) == 6
    assert data.get('video_url') == 'https://www.youtube.com/watch?v=Y5tNoR5VkKc'

    panel = hud_tabs.sharp_panel_html()
    assert 'id="public-side-panel"' in panel
    assert 'Public Side &amp; Fade the Public (Week 15)' in panel
    assert 'Washington Commanders -5.5' in panel
    assert 'Detroit Lions +4.5' in panel
    assert 'FADE THE PUBLIC' in panel


def test_recap_cards_on_record_and_versus():
    rec_doc = record.render_record_page()
    assert 'id="rcr-recap-bar"' in rec_doc
    assert 'id="rcr-recap-png"' in rec_doc
    assert 'id="rcr-recap-copy"' in rec_doc
    assert 'window.RCR_RECAP_DATA =' in rec_doc

    vs_doc = versus.render_versus_page()
    assert 'id="rcr-recap-bar"' in vs_doc
    assert 'id="rcr-recap-png"' in vs_doc
    assert 'id="rcr-recap-copy"' in vs_doc
    assert 'window.RCR_RECAP_DATA =' in vs_doc


def test_homepage_streak_synced_with_record():
    home_stk = tools_pages.streak_stats()
    rec_st = record.record_stats()
    rec_stk = rec_st['streak']
    rec_all = rec_st['overall']

    assert home_stk['kind'] == rec_stk['kind']
    assert home_stk['n'] == rec_stk['n']
    assert home_stk['last10_w'] == rec_stk['l10_w']
    assert home_stk['last10_l'] == rec_stk['l10_l']
    assert home_stk['wins'] == rec_all['w']
    assert home_stk['losses'] == rec_all['l']


def test_open_graph_and_http_routes(live_base_url):
    routes = ['/', '/daily', '/pros-picks', '/opening-lines', '/record', '/versus', '/history']
    for path in routes:
        code, body = _get(live_base_url, path)
        assert code == 200, path
        assert 'property="og:site_name" content="Rock City Read"' in body, path
        assert 'href="/pros-picks"' in body, path
        assert 'href="/opening-lines"' in body, path

    code, health = _get(live_base_url, '/healthz')
    assert code == 200
    assert json.loads(health).get('ok') is True

    assert link_preview.page_title('/pros-picks') == 'Rock City Read · Pros Picks'
    assert link_preview.page_title('/opening-lines') == 'Rock City Read · Opening Line Report'
