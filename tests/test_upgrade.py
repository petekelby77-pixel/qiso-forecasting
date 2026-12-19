from qiso import quotes

def test_unverified_advanced_inputs_block_flag(monkeypatch):
    monkeypatch.setattr(quotes, 'get_offer', lambda c: (.2, 10))
    c=dict(reviewed=True,selection='home_win',settlement='full_game_home_win_draw_loses',fee_per_contract=.01)
    f=dict(p_home=.8,score_probability_conflict=False)
    v=dict(log_loss=.4,baseline_log_loss=.6)
    assert not quotes.evaluate(f,c,v)['research_flag']
    assert not quotes.evaluate(dict(f,advanced_inputs_verified=True,score_probability_conflict=True),c,v)['research_flag']
