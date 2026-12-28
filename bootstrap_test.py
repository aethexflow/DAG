"""Offline regression tests for the self-contained installer and verified downloads."""
import hashlib,io,json,os,subprocess,sys,tempfile,zipfile
from pathlib import Path
import build
import release_gate

def run():
    packed=release_gate.bootstrap()
    with tempfile.TemporaryDirectory() as tmp:
        tmp=Path(tmp);standalone=tmp/"build.py";standalone.write_bytes(packed.read_bytes())
        target=tmp/"Install with spaces"
        def extract():
            subprocess.run([sys.executable,str(standalone),"--headless","--target",str(target),"--extract-only"],cwd=tmp,check=True)
        extract()
        release_dirs=list((target/"releases").iterdir());assert len(release_dirs)==1,release_dirs
        source=release_dirs[0];manifest=json.loads((source/"SHA256.json").read_text(encoding="utf-8"))
        assert set(release_gate.REQUIRED)<=set(manifest)
        assert build.source_valid(source,manifest)
        extract();assert list((target/"releases").iterdir())==release_dirs
        original=source/"README.md";original.write_text("owner edit",encoding="utf-8")
        extract();assert original.read_text(encoding="utf-8")=="owner edit"
        repaired=[p for p in (target/"releases").iterdir() if p!=source];assert len(repaired)==1 and build.source_valid(repaired[0],manifest)
        extract();assert len(list((target/"releases").iterdir()))==2
        # Malicious archive member must not escape installer target.
        data=io.BytesIO()
        with zipfile.ZipFile(data,"w") as z:z.writestr("../escaped.txt","unsafe")
        with zipfile.ZipFile(data) as z:
            try:build.extract_zip(z,tmp/"bad")
            except ValueError:pass
            else:raise AssertionError("Traversal accepted")
        assert not (tmp/"escaped.txt").exists()
        assert build.select_node([{"version":"v22.15.0","lts":"Jod","files":["win-x64-zip"]}],"x64")==("v22.15.0","node-v22.15.0-win-x64.zip")
        checksum="a"*64;assert build.select_checksum(checksum+"  node-v22.15.0-win-x64.zip\n","node-v22.15.0-win-x64.zip")==checksum
        asset={"name":"llama-b9999-bin-win-cpu-x64.zip","digest":"sha256:"+checksum,"browser_download_url":"https://github.com/ggml-org/llama.cpp/releases/download/b9999/llama-b9999-bin-win-cpu-x64.zip"}
        assert build.select_llama([{"assets":[asset]}],"x64")==asset
        for bad in ({**asset,"digest":None},{**asset,"browser_download_url":"https://example.com/"+asset["name"]}):
            try:build.select_llama([{"assets":[bad]}],"x64")
            except RuntimeError:pass
            else:raise AssertionError("Unsafe or unchecked runtime accepted")
        assert "native_app.py" in build.LAUNCHER and "AFX_FORGE_HOME" in build.LAUNCHER
    print("PASS: standalone builder extraction, full manifest, repeat reuse, preserved owner changes, archive confinement, official checksum and release selection")
if __name__=="__main__":run()
