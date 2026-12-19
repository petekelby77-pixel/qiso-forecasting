from challenger.freeze import eligible,build

def test_freeze():
    m=build(); assert len(m['sports'])==6; assert all(len(v['sha256'])==64 for v in m['sports'].values())
def test_eligibility():
    c='2026-11-28T00:00:00Z'; g='2026-11-28T01:00:00Z'; s='2026-11-28T02:00:00Z'; e='2026-11-28T04:00:00Z'
    assert eligible(g,s,e,c)
    assert not eligible(s,s,e,c)
    assert not eligible('2026-11-27T23:00:00Z',s,e,c)
    assert not eligible(g,s,'2026-11-28T01:30:00Z',c)
    assert not eligible('2026-11-28T01:00:00',s,e,c)
