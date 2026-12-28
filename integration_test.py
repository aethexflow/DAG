"""Deterministic integration checks. A scripted local-model substitute only tests orchestration."""
from pathlib import Path
import tempfile,os,sys,json,zipfile,subprocess,threading,urllib.request,urllib.error,re,time
def main():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ["AFX_FORGE_HOME"]=str(Path(tmp)/"state")
        import studio
        from packet_codec import sha,restore,decode,encode,classify
        from preview import Markup,ref_for
        from selftest import run as prior_tests
        prior_tests()
        root=Path(tmp)/"project";root.mkdir()
        original=b'<!doctype html>\r\n<html><body><main><h1 id="hero">Old title</h1><p>Body</p></main></body></html>\r\n'
        (root/"index.html").write_bytes(original);(root/"app.py").write_text("print('working')\n");(root/"package.json").write_text('{"name":"test","version":"1.0.0"}')
        srv=studio.ThreadingHTTPServer(("127.0.0.1",0),studio.Handler)
        threading.Thread(target=srv.serve_forever,daemon=True).start();base="http://127.0.0.1:"+str(srv.server_port)
        def api(action,**data):
            req=urllib.request.Request(base+"/api/"+action,data=json.dumps(data).encode(),headers={"Content-Type":"application/json","X-Studio-Token":studio.TOKEN,"Origin":base})
            try:return json.loads(urllib.request.urlopen(req).read())
            except urllib.error.HTTPError as e:raise RuntimeError(e.read().decode()) from e
        def call(a,**kw):return api(a,project=pid,**kw)
        def wait(job):
            offset=0;all=[]
            end=time.time()+30
            while time.time()<end:
                r=api("events",job=job,offset=offset);all+=r["events"];offset=r["next"]
                if not r["active"]:return r,all
                time.sleep(.05)
            raise AssertionError("job exceeded test wait")
        try:
            assert api("init")["kinds"]["python"]["code"]
            try:urllib.request.urlopen(urllib.request.Request(base+"/api/init",data=b"{}"))
            except urllib.error.HTTPError as e:assert e.code==403
            else:raise AssertionError("unauthorized request accepted")
            stat=api("init");assert stat["runtime"]["state"] in ("not_configured","stopped")
            pr=api("open",path=str(root));pid=pr["project"];assert "Python" in pr["profile"]["types"];assert "JavaScript / TypeScript" in pr["profile"]["types"]
            pv=call("preview",kind="static",entry="index.html");page=urllib.request.urlopen(pv["url"]).read().decode()
            assert "data-afx-ref" in page and "__AFX_PREVIEW" in page
            node=next(n for n in Markup(original.decode()).nodes if n["tag"]=="h1");ref=ref_for("index.html",node)
            call("visual_edit",path="index.html",ref=ref,operation="text",value="New title",sha256=sha(original))
            new=(root/"index.html").read_bytes();assert new==original.replace(b"Old title",b"New title");assert b"New title" in urllib.request.urlopen(pv["url"]).read()
            call("visual_edit",path="index.html",ref=ref,operation="style",value="color: blue;",sha256=sha(new))
            assert b'style="color: blue;"' in (root/"index.html").read_bytes()
            read=call("read",path="app.py");call("save",path="app.py",sha256=read["sha256"],text="print('changed')\n")
            assert (root/"app.py").read_text()=="print('changed')\n"
            pkt=Path(tmp)/"packet.json";call("packet_export",path="index.html",destination=str(pkt));assert restore(json.loads(pkt.read_text()))==(root/"index.html").read_bytes()
            call("packet_restore",source=str(pkt),path="restored.html");assert (root/"restored.html").read_bytes()==(root/"index.html").read_bytes()
            g={"name":"Verify DAG","packages":[],"nodes":[{"id":"a","type":"input","name":"Input","x":10,"y":10,"config":{"value":7}},{"id":"b","type":"python","name":"Double","x":10,"y":10,"config":{"code":"result=inputs['a']*2"}},{"id":"c","type":"output","name":"Save","x":50,"y":10,"config":{"filename":"value.json"}}],"edges":[{"from":"a","to":"b"},{"from":"b","to":"c"}]}
            j=call("run_dag",graph=g);r,ev=wait(j["job"]);assert r["status"]=="done",ev;assert json.loads((root/"output/value.json").read_text())==14
            d=Path(tmp)/"dag.zip";call("export_dag",destination=str(d));extract=Path(tmp)/"export";extract.mkdir()
            with zipfile.ZipFile(d) as z:z.extractall(extract);assert z.testzip() is None
            subprocess.run([sys.executable,str(extract/"build.py")],cwd=extract,check=True,capture_output=True)
            assert json.loads((extract/"output/value.json").read_text())==14
            j=call("command",argv=["python","-c","raise SystemExit(2)"]);r,ev=wait(j["job"]);assert r["status"]=="failed",ev
            j=call("verify",build=False);r,ev=wait(j["job"]);assert r["status"]=="done",ev
            print("PASS: authenticated API, persistent project, detected stacks, isolated preview, exact visual text/style source edits, source-save, packet exchange, real DAG execution, independent DAG export, real failed-command status and verification")
        finally:studio.cleanup();srv.shutdown();srv.server_close()
if __name__=="__main__":main()
