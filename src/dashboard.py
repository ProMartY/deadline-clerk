"""Offline-only judge dashboard; bind to loopback. No live third-party tools."""
import argparse, hmac, json, secrets, threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from clerk import Clerk, init, snapshot, RUN_AT
ROOT=Path(__file__).resolve().parents[1]
class Runtime:
    def __init__(self,root):
        self.root=root; root.mkdir(parents=True,exist_ok=True)
        self.lock=threading.Lock(); self.token=secrets.token_urlsafe(24)
        self.scenario='extension'; self.db=None; self.worker=None; self.stop=None; self.outcome='ready'; self.new_db()
    def new_db(self):
        self.db=self.root/(secrets.token_hex(12)+'.db');init(self.db)
    def state(self):
        with self.lock:
            s=snapshot(self.db)
            return dict(s,scenario=self.scenario,status=self.outcome)
    def action(self,action):
        with self.lock:
            busy=self.worker is not None and self.worker.is_alive()
            if action=='stop':
                if busy: self.stop.set(); self.outcome='stopping'
                return
            if busy: raise ValueError('A run is already active')
            if action=='reset':
                self.new_db(); self.outcome='ready'; self.worker=None;return
            if action not in ('extension','conflict','kill','replay'): raise ValueError('unknown command')
            self.stop=threading.Event();self.scenario=action; self.outcome='running'
            scenario='conflict' if action=='conflict' else 'extension'
            clerk=Clerk(self.db, self.stop, now=RUN_AT,delay=(8 if action=='kill' else 1.1))
            def work():
                state=clerk.run(ROOT/'fixtures'/(scenario+'.json'),fail_once=(action=='extension'))
                with self.lock: self.outcome=state
            self.worker=threading.Thread(target=work,daemon=True);self.worker.start()

def serve(port,root):
    rt=Runtime(root)
    class Handler(BaseHTTPRequestHandler):
        def respond(self,status,body,mime='application/json; charset=utf-8'):
            if not isinstance(body,bytes):body=json.dumps(body).encode()
            self.send_response(status); self.send_header('Content-Type',mime)
            self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.end_headers(); self.wfile.write(body)
        def allowed(self):
            return self.headers.get('Host') in {f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'}
        def do_GET(self):
            if not self.allowed(): return self.respond(403,{'error':'invalid host'})
            if self.path=='/api/state': return self.respond(200,rt.state())
            if self.path=='/api/session': return self.respond(200,{'token':rt.token})
            if self.path in ('/','/style.css','/app.js'):
                file,mime={'/':('index.html','text/html'),'/style.css':('style.css','text/css'),'/app.js':('app.js','text/javascript')}[self.path]
                return self.respond(200,(ROOT/'src'/file).read_bytes(),mime+'; charset=utf-8')
            return self.respond(404,{'error':'not found'})
        def do_POST(self):
            if not self.allowed() or self.headers.get('Origin')!='http://'+str(self.headers.get('Host')) or not hmac.compare_digest(self.headers.get('X-Clerk-Token',''),rt.token):
                return self.respond(403,{'error':'origin or session rejected'})
            if self.path!='/api/action': return self.respond(404,{'error':'not found'})
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=128: raise ValueError('invalid size')
                req=json.loads(self.rfile.read(n))
                if not isinstance(req,dict) or set(req)!={'action'}: raise ValueError('invalid action envelope')
                rt.action(req['action']);return self.respond(202,{'accepted':True})
            except (ValueError,TypeError):return self.respond(400,{'error':'invalid or competing action'})
        def log_message(self,*args): pass
    with ThreadingHTTPServer(('127.0.0.1',port),Handler) as server:
        print(f'Deadline Clerk: http://127.0.0.1:{server.server_port}',flush=True)
        try: server.serve_forever()
        except KeyboardInterrupt:
            with rt.lock:
                if rt.stop: rt.stop.set()
            if rt.worker:rt.worker.join(2)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--port',type=int,default=8079);p.add_argument('--runtime',type=Path,default=Path('runtime/dashboard'))
    a=p.parse_args();serve(a.port,a.runtime)
