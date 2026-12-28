import io
import json
from datetime import datetime
from urllib.error import HTTPError, URLError

import pytest

from qiso import command_center as cc


@pytest.mark.parametrize("value,expected", [
    ("KXNCAAFGAME-26DEC28DUKEARIZ-ARIZ", "KXNCAAFGAME-26DEC28DUKEARIZ-ARIZ"),
    ("https://kalshi.com/markets/kxmvecrosscategory/combo/KXMVECROSSCATEGORY-S2026DE36AXP4YLBPZXEK-WFW6OS2ZW",
     "KXMVECROSSCATEGORY-S2026DE36AXP4YLBPZXEK-WFW6OS2ZW"),
    ("https://kalshi.com/markets/kxfoo?marketTicker=KXFOO-ABC", "KXFOO-ABC"),
])
def test_parse_kalshi_ticker(value, expected):
    assert cc.parse_kalshi_ticker(value) == expected


@pytest.mark.parametrize("value", ["", "../../etc/passwd", "https://example.com/KXFOO-ABC",
                                   "https://kalshi.com.example.com/KXFOO-ABC"])
def test_reject_invalid_ticker(value):
    data, code = cc.kalshi_quote({"ticker": [value]})
    assert code == 400 and not data["ok"]


def test_quote_calculation_and_timeout(monkeypatch):
    seen = {}

    class Opener:
        def open(self, req, timeout):
            seen["url"] = req.full_url
            seen["timeout"] = timeout
            seen["method"] = req.get_method()
            return io.BytesIO(json.dumps({"market": {
                "ticker": "KXTEST-A", "status": "active",
                "yes_bid_dollars": "0.4000", "yes_ask_dollars": "0.4200"
            }}).encode())

    monkeypatch.setattr(cc, "build_opener", lambda *a: Opener())
    data, code = cc.kalshi_quote({"ticker": ["KXTEST-A"], "cost": ["10"], "max_payout": ["100"]})
    assert code == 200
    assert seen == {"url": cc.KALSHI_API + "KXTEST-A", "timeout": 5, "method": "GET"}
    assert data["bid_cents"] == 40
    assert data["position"]["gross_value"] == 40
    assert data["position"]["estimated_net_cashout"] == 38.32
    assert data["position"]["expected_value"] == 41

    class TimeoutOpener:
        def open(self, req, timeout):
            raise URLError(TimeoutError())

    monkeypatch.setattr(cc, "build_opener", lambda *a: TimeoutOpener())
    data, code = cc.kalshi_quote({"ticker": ["KXTEST-A"]})
    assert code == 504 and not data["ok"]


def test_command_center_renders_real_record_and_missing_data(tmp_path):
    doc = cc.render()
    ledger = json.loads((cc.ROOT / "data/record_ledger.json").read_text())
    assert f'{ledger["overall"]["w"]:,}–{ledger["overall"]["l"]:,}' in doc
    for path in ("/daily", "/pros-picks", "/injuries", "/intuition", "/kalshi-benchmark",
                 "/record", "/opening-lines", "/classic"):
        assert f'href="{path}"' in doc
    empty = cc.render(daily=tmp_path / "daily", live=tmp_path / "live", root=tmp_path,
                      now=datetime(2026, 12, 28, tzinfo=cc.PT))
    assert "Record data unavailable" in empty
    assert "Daily board unavailable" in empty
