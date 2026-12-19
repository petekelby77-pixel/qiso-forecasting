import numpy as np
from challenger.distributions import probabilities

def test_distribution_coherence():
    for overtime in [False,True]:
        p=probabilities(np.array([-1,2,4]),np.array([2,2,1]),overtime)
        assert np.allclose(p.sum(axis=1),1)
        assert (p>=0).all()
        assert np.isclose(p[1,0],p[1,2])
        assert p[2,0]>p[2,2]
        if overtime: assert (p[:,1]==0).all()

def test_overtime_preserves_mass():
    p=probabilities(3,2); q=probabilities(3,2,True)
    assert np.isclose(q[0],p[0]+p[1]/2)
