from deployment_preflight import run

def test_preflight():
    result=run()
    assert result['local_health']=='passed'
    assert result['public_deployment']=='not_verified'
    assert len(result['sports'])==6
