"""NB-34: +3% no-vig edge-only filter on /daily and /record."""
import re

from qiso import edge_filter as EF
from qiso import record as R


def test_settled_edges_use_no_vig_and_stats_are_real():
    rows = R.settled_records()
    EF.add_record_edges(rows)
    st = EF.filtered_stats(rows)
    assert st['total'] == len(rows)
    # totals have no stored no-vig probability -> never pass
    assert all(r['edge'] is None for r in rows if r['type'] == 'total')
    sel = [r for r in rows if EF.edge_passes(r['edge'])]
    assert st['n'] == len(sel) and st['w'] + st['l'] + st['p'] == st['n']
    assert st['w'] == sum(1 for r in sel if r['result'] == 'win')
    assert all(r['edge'] >= 3.0 for r in sel)
    # ledger edge = committed model probability for the picked side - no-vig pick-time probability
    led = [r for r in rows if r['src'] == 'ledger']
    assert led
    # NB-42: /record rows are graded ledger picks. Those with a stored no-vig market probability
    # have an edge; picks with no stored market probability legitimately have none.
    with_close = [r for r in led if r['clv'] is not None]
    assert with_close and all(r['edge'] is not None for r in with_close)


def test_record_page_has_edge_toggle_and_filtered_stats():
    doc = R.render_record_page()
    assert 'id="edge3-toggle"' in doc
    rows = R.settled_records()
    EF.add_record_edges(rows)
    st = EF.filtered_stats(rows)
    assert f"n = {st['n']:,}" in doc
    assert f"{st['w']}\u2013{st['l']}" in doc
    assert 'no-vig' in doc
    assert 'rcrRecordSetEdge3' in doc


def test_daily_injection_marks_rows_and_adds_toggle():
    doc = ('<html><head></head><body><div id="qiso-tabs" data-slate="2026-12-19"></div>'
           '<div class="top-card"><div class="matchup">Chicago Bears @ Buffalo Bills</div>'
           '<div class="pick-call">Pick: <strong>Buffalo Bills</strong> (68%)</div></div></div></div><h2>Upcoming</h2>'
           '<div class="controls"><button class="pill" id="top-toggle">Top Picks Only</button></div>'
           '<div class="table-wrap"><table id="upcoming-table"><tbody>'
           '<tr data-league="NFL" data-date="2026-12-19" data-top="0"><td><strong>NFL</strong></td><td>Chicago Bears @ Buffalo Bills</td>'
           '<td><strong>Buffalo Bills</strong></td><td>x</td></tr>'
           '<tr data-league="CBB" data-date="2026-12-19" data-top="0"><td><strong>CBB</strong></td><td>Nobody @ Nowhere</td>'
           '<td><strong>Nobody</strong></td><td>x</td></tr>'
           '</tbody></table></div></body></html>')
    out = EF.inject_daily_edge_filter(doc)
    assert 'id="qiso-edge3-toggle"' in out
    assert re.search(r'<tr data-league="NFL"[^>]*data-edge3="1"', out)
    assert 'edge +9.2%' in out
    assert '<div class="top-card" data-edge3="1">' in out
    assert re.search(r'<tr data-league="CBB"[^>]*data-edge3="0"', out)
    assert 'edge n/a' in out
    assert EF.inject_daily_edge_filter(out) == out  # idempotent
