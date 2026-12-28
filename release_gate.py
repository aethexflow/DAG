"""Source manifest, syntax check, real JSX smoke test and release package."""
from __future__ import annotations
import argparse, base64, hashlib, json, subprocess, tempfile, zipfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent
REQUIRED = (
    "AethexFlow Studio.pyw", "README.md", "READ_ME_FIRST.txt",
    "native_app.py", "studio.py", "engine.py", "forge_core.py",
    "packet_codec.py", "runtime.py", "preview.py", "inspector.js",
    "source_adapter.cjs", "package.json", "requirements-desktop.txt",
    "packet_protocol/packet-schema.python.json",
    "packet_protocol/original/README(3).md", "packet_protocol/original/codec.ts",
    "packet_protocol/original/packet.ts", "packet_protocol/original/packet-schema.json",
    "selftest.py", "integration_test.py", "runtime_test.py",
    "native_smoke.py", "release_gate.py", "ui_blocks.py", "ui_attacher.py", "ui_blocks_test.py", "build.py", "bootstrap_test.py", "workspace.py", "voice.py", "requirements-voice.txt", "workspace_test.py",
)
def check():
    for name in REQUIRED:
        p = ROOT / name
        if not p.is_file() or not p.stat().st_size:
            raise SystemExit(f"Missing or empty required asset: {name}")
        if p.suffix in (".py", ".pyw"):
            compile(p.read_bytes(), name, "exec")
        elif p.suffix == ".json":
            json.loads(p.read_text(encoding="utf-8"))
    for name in ("inspector.js", "source_adapter.cjs"):
        subprocess.run(["node", "--check", str(ROOT / name)], check=True)
    from ui_blocks import SCRIPT
    with tempfile.TemporaryDirectory() as d:
        script=Path(d)/"visual-preview.js";script.write_text(SCRIPT,encoding="utf-8")
        subprocess.run(["node","--check",str(script)],check=True)
    print(f"PASS: {len(REQUIRED)} required distribution assets, Python/JavaScript syntax, JSON parse")
def adapter():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        source = 'export default function App(){return <h1 id="hero">Old title</h1>;}'
        (root / "App.tsx").write_text(source, encoding="utf-8")
        def call(action, value, *args):
            result = subprocess.run(["node", str(ROOT / "source_adapter.cjs"), action, *args], input=json.dumps(value), text=True, capture_output=True)
            if result.returncode:
                raise RuntimeError(result.stderr.strip() or result.stdout.strip())
            return json.loads(result.stdout)
        hits = call("find", {"tag":"h1","idAttr":"hero","text":"Old title"}, str(root))
        assert hits and hits[0]["path"] == "App.tsx", hits
        new = call("edit", {"source":source,"candidate":hits[0],"op":"text","value":"New title"})["source"]
        assert "New title" in new and "Old title" not in new, new
        styled = call("edit", {"source":source,"candidate":hits[0],"op":"style","value":"color: blue; font-size: 20px;"})["source"]
        assert '"color":"blue"' in styled and '"fontSize":"20px"' in styled, styled
        print("PASS: actual Babel JSX/TSX source mapping and edits, PostCSS style parsing")
def bootstrap():
    from build import make_payload, verify_archive
    raw=make_payload(ROOT);verify_archive(raw)
    template=(ROOT/"build.py").read_text(encoding="utf-8")
    code=template.replace('PACKED_SOURCE_B64 = ""  # PAYLOAD','PACKED_SOURCE_B64 = '+repr(base64.b64encode(raw).decode("ascii"))+'  # PAYLOAD',1)
    code=code.replace('PACKED_SOURCE_SHA256 = ""  # PAYLOAD_HASH','PACKED_SOURCE_SHA256 = '+repr(hashlib.sha256(raw).hexdigest())+'  # PAYLOAD_HASH',1)
    compile(code,"build.py","exec")
    out=ROOT/"dist";out.mkdir(exist_ok=True);p=out/"build.py";p.write_text(code,encoding="utf-8")
    p.with_suffix(".py.sha256").write_text(hashlib.sha256(p.read_bytes()).hexdigest()+"  build.py\n",encoding="utf-8")
    print("PASS: complete single-file builder generated: "+str(p))
    return p

def package():
    check()
    out = ROOT / "dist"
    out.mkdir(exist_ok=True)
    archive = out / "AethexFlow_Studio_Native.zip"
    files = list(REQUIRED)
    if (ROOT / "package-lock.json").is_file():
        files.append("package-lock.json")
    manifest = {name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in files}
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for name in files:
            z.write(ROOT/name, "AethexFlow_Studio/"+name)
        z.writestr("AethexFlow_Studio/SHA256.json", json.dumps(manifest, indent=2)+"\n")
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None
        for name,digest in manifest.items():
            assert hashlib.sha256(z.read("AethexFlow_Studio/"+name)).hexdigest()==digest
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix(".zip.sha256").write_text(f"{digest}  {archive.name}\n", encoding="utf-8")
    print(f"PASS: {len(files)} source files packaged and round-trip verified: {archive}")
    bootstrap()
if __name__ == "__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("action",choices=("check","adapter","package","bootstrap"))
    globals()[cli.parse_args().action]()
