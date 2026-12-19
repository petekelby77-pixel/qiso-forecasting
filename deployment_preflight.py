"""Check deployable archive locally without publishing or contacting markets."""
import json, threading, urllib.request
from http.server import ThreadingHTTPServer
from web_service import Handler

def run():
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    try:
        base=f'http://127.0.0.1:{server.server_port}'
        with urllib.request.urlopen(base+'/healthz',timeout=10) as r:
            if json.load(r)!={'ok':True}: raise RuntimeError('health check failed')
        with urllib.request.urlopen(base+'/api/status',timeout=10) as r: status=json.load(r)
        if set(status['sports'])!={'NFL','CFB','NBA','NCAAB','NHL','soccer'}: raise RuntimeError('missing sport')
        with urllib.request.urlopen(base+'/',timeout=10) as r:
            if b'Rock City Read' not in r.read(): raise RuntimeError('dashboard missing')
        return {'local_health':'passed','sports':sorted(status['sports']),'public_deployment':'not_verified','live_feed':status['live_feed']}
    finally:
        server.shutdown(); server.server_close(); thread.join()
if __name__=='__main__': print(json.dumps(run(),indent=2))
