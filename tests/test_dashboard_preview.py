from qiso.dashboard_preview import render_dashboard_preview


def test_dashboard_preview_has_all_primary_departments():
    doc = render_dashboard_preview({
        "overall": {"w": 12, "l": 8, "pct": 60.0},
        "games": [{}, {}, {}],
        "board_available": True,
        "intuition": {"record": {"win": 4, "loss": 2}},
    })
    for label in (
        "MARKET INTELLIGENCE", "PREDICTIONS", "QISO SIMULATOR",
        "CRYPTO DEPARTMENT", "HUMAN VS AI", "PERFORMANCE", "RESEARCH LAB",
    ):
        assert label in doc
    assert "12–8 (60.0%)" in doc
    assert ">3<" in doc
    assert "4–2" in doc


def test_dashboard_preview_does_not_invent_unavailable_metrics():
    doc = render_dashboard_preview({
        "overall": None, "games": [], "board_available": False, "intuition": None,
    })
    assert "Unavailable" in doc
    assert "Official QISO Record" in doc
    assert "Human vs AI" in doc
    assert "62.8%" not in doc
    assert "93,420" not in doc
    assert "DESIGN PREVIEW · NOT LIVE" in doc
