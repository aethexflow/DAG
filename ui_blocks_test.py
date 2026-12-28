"""Functional visual composer, private HTTP bindings and independently exported UI."""
import json,os,sys,subprocess,tempfile,time,urllib.request,urllib.error,zipfile
from pathlib import Path
import ui_blocks as u

def request(url,path="",data=None,origin=True):
    h={"Content-Type":"application/json"}
    if data is not None and origin:
        from urllib.parse import urlsplit
        x=urlsplit(url);h["Origin"]=x.scheme+"://"+x.netloc
    req=urllib.request.Request(url+path,data=json.dumps(data).encode() if data is not None else None,headers=h)
    with urllib.request.urlopen(req,timeout=10) as r:return r.read()
def status(url):
    end=time.monotonic()+15
    while time.monotonic()<end:
        x=json.loads(request(url,"status"))
        if x["status"]!="running":return x
        time.sleep(.1)
    raise AssertionError("Workflow did not finish")

def run():
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)/"project";root.mkdir();(root/"asset.txt").write_text("source")
        graph={"name":"UI test","nodes":[
            {"id":"a","name":"Value","type":"input","config":{"value":2}},
            {"id":"b","name":"Double","type":"python","config":{"code":"result=inputs['a']*2"}},
            {"id":"c","name":"Save","type":"output","config":{"filename":"value.json"}}
        ],"edges":[{"from":"a","to":"b"},{"from":"b","to":"c"}],"packages":[]}
        page=u.new_page("Fixture")
        a=u.add_block(page,u.dag_block(graph["nodes"][0]));b=u.add_block(page,u.dag_block(graph["nodes"][1]))
        u.add_block(page,u.template("Run workflow"));u.add_block(page,u.template("Status / progress"))
        assert not u.binding_errors(page,graph)
        library=u.Store(Path(tmp)/"library");saved=library.save_block(a);assert library.get(saved["id"])["node"]=="a"
        page_store=u.Store(root/"ui_pages");page_store.save_page(page);assert page_store.get(page["id"])==page
        fixture='<html><head><style>h1{color:blue}</style><script src="other.js"></script></head><body><h1>Old</h1><script>root.querySelector("h1").textContent="Hi"</script></body></html>'
        imported,external=u.import_html(fixture,"Imported");assert imported["html"]=="<h1>Old</h1>" and "color:blue" in imported["css"] and external==["other.js"]
        generated=u.model_block(lambda _:json.dumps({"name":"Generated","html":"<h1>New</h1>","css":"h1{color:blue}","js":"","role":"none","node":"","span":2}),"New feature",graph)
        assert generated["name"]=="Generated"
        updated=u.model_block(lambda _:json.dumps({"html":"<h2>Revised</h2>"}),"Edit this block",graph,generated)
        assert updated["id"]==generated["id"] and updated["css"]==generated["css"]
        u.add_block(page,generated)
        page["blocks"].insert(0,page["blocks"].pop())
        assert page["blocks"][0]["name"]=="Generated"
        invalid=u.copy_data(page);invalid["blocks"][1]["node"]="unknown"
        assert u.binding_errors(invalid,graph)
        try:u.apply_inputs(page,graph,{"unknown":1})
        except ValueError:pass
        else:raise AssertionError("Unbound input accepted")
        h=u.UIHost(root,page,graph)
        try:
            document=request(h.url).decode();assert "attachShadow" in document and "Generated" in document and "inputs['a']" not in document
            try:request(h.url,"run",{"values":{"a":7}},origin=False)
            except urllib.error.HTTPError as e:assert e.code==403
            else:raise AssertionError("Untrusted origin accepted")
            request(h.url,"run",{"values":{"a":7}});result=status(h.url)
            assert result["status"]=="done" and result["results"]["b"]==14 and result["results"]["c"]["value"]==14,result
            assert graph["nodes"][0]["config"]["value"]==2
            assert json.loads((root/"output/value.json").read_text())==14
        finally:h.close()
        pack=Path(tmp)/"ui.zip";u.export_ui(page,graph,root,pack)
        dest=Path(tmp)/"bundle";dest.mkdir()
        with zipfile.ZipFile(pack) as z:
            assert {"build.py","index.html","ui.json","workflow.json","ui_blocks.py","engine.py","project/asset.txt"}<=set(z.namelist());assert z.testzip() is None;z.extractall(dest)
        proc=subprocess.Popen([sys.executable,str(dest/"build.py"),"--no-browser"],cwd=dest,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        try:
            url=proc.stdout.readline().strip();assert url.startswith("http://127.0.0.1:"),proc.poll()
            assert b"Fixture" in request(url)
            request(url,"run",{"values":{"a":11}});result=status(url)
            assert result["status"]=="done" and result["results"]["b"]==22,result
            assert json.loads((dest/"project/output/value.json").read_text())==22
        finally:
            proc.terminate();proc.wait(timeout=10);proc.stdout.close();proc.stderr.close()
    print("PASS: persisted reusable UI blocks, HTML import, AI JSON orchestration (scripted model), block reorder, private live input-to-DAG-to-result, independent exported build.py web UI")

if __name__=="__main__":run()
