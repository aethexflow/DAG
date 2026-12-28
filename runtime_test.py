"""Lifecycle test uses a mock executable, not model inference."""
import os,sys,tempfile,time,json
from pathlib import Path
def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["AFX_FORGE_HOME"]=str(Path(tmp)/"state")
        from runtime import Runtime,save_config,DEFAULT
        if os.name=="nt":
            print("SKIP: executable mock requires POSIX shebang; actual runtime lifecycle must be checked on Windows")
            return
        fake=Path(tmp)/"llama-server";model=Path(tmp)/"test.gguf";model.write_bytes(b"mock fixture")
        fake.write_text("#!"+sys.executable+"\n"+'''import sys,json
from http.server import HTTPServer,BaseHTTPRequestHandler
p=int(sys.argv[sys.argv.index("--port")+1])
class H(BaseHTTPRequestHandler):
 def log_message(self,*a):pass
 def do_GET(self):
  self.send_response(200);self.end_headers();self.wfile.write(b'{"status":"ok"}')
 def do_POST(self):
  body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
  self.send_response(200);self.end_headers()
  if body.get("stream"):
   self.wfile.write(b'data: {"choices":[{"delta":{"content":"hello"}}]}\\n\\ndata: [DONE]\\n\\n')
  else:self.wfile.write(b'{"choices":[{"message":{"content":"hello"}}]}')
HTTPServer(("127.0.0.1",p),H).serve_forever()
''')
        fake.chmod(0o755);save_config({**DEFAULT,"llama":str(fake),"model":str(model),"auto_start":True})
        r=Runtime()
        try:
            end=time.time()+8
            while time.time()<end and r.status()["state"]!="ready":time.sleep(.1)
            assert r.status()["state"]=="ready",r.status()
            assert r.chat([{"role":"user","content":"test"}])=="hello"
            chunks=[];assert r.chat([{"role":"user","content":"test"}],chunks.append)=="hello" and chunks==["hello"]
            old=r.proc.pid;r.proc.kill();r.proc.wait()
            end=time.time()+12
            while time.time()<end and (r.status()["state"]!="ready" or r.status()["pid"]==old):time.sleep(.1)
            assert r.status()["state"]=="ready" and r.status()["pid"]!=old,r.status()
            print("PASS: persisted first-time runtime selection, automatic process startup, health check, streaming transport, crash recovery (mock executable only)")
        finally:r.close()
if __name__=="__main__":main()
