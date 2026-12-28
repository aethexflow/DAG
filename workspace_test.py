"""Real offline workspace regression: migration, managed paths, no-model setup and tools."""
from pathlib import Path
import os,tempfile,time,zipfile,json,sys,wave,types
def main():
    with tempfile.TemporaryDirectory(prefix="afx-workspace-") as temp:
        tmp=Path(temp);os.environ["AFX_FORGE_HOME"]=str(tmp/"state")
        import studio,workspace as ws,ui_blocks as ui,voice
        def route(a,**data):return studio.route(a,data)
        def wait(j):
            deadline=time.monotonic()+120
            while time.monotonic()<deadline:
                r=route("events",job=j["job"])
                if not r["active"]:return r
                time.sleep(.05)
            raise AssertionError("Job did not finish")
        try:
            paths=route("init")["paths"];assert all(Path(p).is_dir() for p in paths.values())
            new=route("create",name="My tool");pid=new["project"];root=Path(new["path"])
            assert root.parent==Path(paths["projects"]);assert {x["path"] for x in new["tree"] if x["type"]=="dir"}==set(ws.FOLDERS)
            archive=tmp/"fixture.zip"
            with zipfile.ZipFile(archive,"w") as z:
                z.writestr("Fixture/app.py","print('actual source')\n");z.writestr("Fixture/requirements.txt","")
                z.writestr("Fixture/assets/empty/","")
            imported=route("import_file",project=pid,source=str(archive));assert imported["project"]==pid and imported["extracted"]
            assert (root/"app.py").is_file() and (root/"assets/empty").is_dir()
            data=route("refresh",project=pid);assert "Python" in data["profile"]["types"]
            assert {"path":"assets/empty","bytes":0,"type":"dir"} in data["tree"]
            # Screenshot's old ZIP-as-attachment is repaired in place. Archive is retained.
            legacy=tmp/"legacy";(legacy/"files").mkdir(parents=True);old=legacy/"files"/"fixture.zip";old.write_bytes(archive.read_bytes())
            oldid=studio.register(legacy);recovered=route("select_project",project=oldid)
            assert recovered["project"]==oldid and recovered["recovered_archive"]=="fixture.zip" and old.exists() and (legacy/"app.py").is_file()
            assert "recovered_archive" not in route("select_project",project=oldid)
            # Nonempty project imports should create a new unique project, never overwrite source.
            second=route("import_file",project=pid,source=str(archive));assert second["project"]!=pid and (Path(second["path"])/"app.py").is_file()
            auto=route("import_zip",archive=str(archive));assert Path(auto["path"]).parent==Path(paths["projects"])
            assert Path(auto["path"])!=Path(second["path"])
            source=tmp/"new.py";source.write_text("print('direct import')")
            assert route("import_file",project=pid,source=str(source))["path"]=="new.py"
            assert route("import_file",project=pid,source=str(source))["reused"]
            source.write_text("print('different')")
            other=route("import_file",project=pid,source=str(source))["path"];assert other!="new.py" and (root/other).is_file()
            # All setup commands work without GGUF; fail if local model is called.
            def no_model(*a,**k):raise AssertionError("Deterministic setup called the GGUF model")
            studio.RUNTIME.chat=no_model
            chat=route("new_chat",project=pid)["chat"]
            assert ws.intent("ok setup the envoirment first")=="setup"
            run=wait(route("send_chat",project=pid,chat=chat,message="ok setup the envoirment first",mode="auto",online=False,commands=True))
            assert run["status"]=="done",run
            env=route("refresh",project=pid)["environment"];assert env["ready"] and Path(env["python"]).is_file()
            run=wait(route("send_chat",project=pid,chat=chat,message="setup environment",mode="auto",online=False,commands=True));assert run["status"]=="done"
            assert "already prepared" in route("chat",chat=chat)["messages"][-1]["content"]
            # Agent-facing project control functions persist real DAG and visual page data.
            p=studio.project_obj(pid);p.new_job("Model tool fixture")
            graph={"name":"Test graph","packages":[],"nodes":[{"id":"a","name":"Input","type":"input","config":{"value":1},"x":10,"y":10}],"edges":[]}
            assert p.dispatch({"action":"workflow_save","workflow":graph},True,False)["saved"]
            assert p.dispatch({"action":"workflow_read"},True,False)==graph
            page=ui.new_page("Agent page");page["blocks"]=[ui.template("Heading")]
            out=p.dispatch({"action":"ui_save","page":page},True,False);assert out["saved"]["changed"]
            assert p.dispatch({"action":"ui_read","id":page["id"]},True,False)["name"]=="Agent page"
            # Verify the local speech handoff writes valid PCM and yields transcript.
            class Transcriber:
                def transcribe(self,path,**kw):
                    with wave.open(path,"rb") as w:assert w.getnchannels()==1 and w.getframerate()==16000 and w.getsampwidth()==2 and w.getnframes()==1600
                    return [types.SimpleNamespace(text=" setup environment ")],None
            speech=voice.Speech();speech.prepare=lambda:None;speech.model=Transcriber()
            assert speech.transcribe(b"\0\0"*1600,16000)=="setup environment"
            bad=tmp/"bad.zip"
            with zipfile.ZipFile(bad,"w") as z:z.writestr("../escape.txt","bad")
            try:route("import_zip",archive=str(bad))
            except ValueError:pass
            else:raise AssertionError("Traversal not rejected")
            assert not (Path(paths["projects"])/"escape.txt").exists()
            print("PASS: managed paths, empty directories, ZIP flattening, in-place legacy recovery, source import, no-GGUF real venv setup, workflow/UI agent tools, speech PCM pipeline (mock transcript)")
        finally:studio.cleanup()
if __name__=="__main__":main()
