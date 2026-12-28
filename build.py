"""AethexFlow Studio single-file builder, including the visual UI attacher.

Double-click the generated build.py or run python build.py. A graphical setup
installs missing dependencies and starts the native desktop. No admin rights,
CMD scripts, API keys, or hosted model required. Python 3.10+ with Tk is needed.
"""
from __future__ import annotations
import argparse,base64,hashlib,io,json,os,platform,queue,re,shutil,stat,subprocess,sys,tempfile,threading,time,traceback,urllib.request,uuid,zipfile
from pathlib import Path,PurePosixPath

# Release gate embeds the byte-exact source distribution here.
PACKED_SOURCE_B64 = ""  # PAYLOAD
PACKED_SOURCE_SHA256 = ""  # PAYLOAD_HASH
HERE=Path(__file__).resolve().parent
STATE=Path(os.environ.get("AFX_FORGE_HOME",str(Path.home()/".aethexflow_forge"))).expanduser().resolve()
SETTINGS=STATE/"studio-settings.json"
WIN=os.name=="nt"
NO_WINDOW=getattr(subprocess,"CREATE_NO_WINDOW",0)

def digest(data):return hashlib.sha256(data).hexdigest()
def hash_file(p):
    h=hashlib.sha256()
    with Path(p).open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""):h.update(chunk)
    return h.hexdigest()
def read_json(p,default):
    try:return json.loads(Path(p).read_text(encoding="utf-8"))
    except FileNotFoundError:return default
def atomic_json(p,data):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    tmp=p.with_name(p.name+"."+uuid.uuid4().hex+".tmp")
    try:tmp.write_text(json.dumps(data,indent=2,ensure_ascii=False),encoding="utf-8");os.replace(tmp,p)
    finally:tmp.unlink(missing_ok=True)
def default_target():
    return Path(os.environ.get("LOCALAPPDATA",str(Path.home()))) / "AethexFlow" / "Studio"
def console_python(p):
    p=Path(p).expanduser().resolve()
    if WIN and p.name.lower()=="pythonw.exe" and p.with_name("python.exe").is_file():p=p.with_name("python.exe")
    return p
def window_python(p):
    p=Path(p)
    if WIN and p.with_name("pythonw.exe").is_file():return p.with_name("pythonw.exe")
    return p
def path_member(root,name):
    pp=PurePosixPath(name)
    if not name or "\\" in name or ":" in name or pp.is_absolute() or ".." in pp.parts:raise ValueError("Unsafe archive member: "+name)
    dest=(Path(root)/Path(*pp.parts)).resolve()
    if not dest.is_relative_to(Path(root).resolve()):raise ValueError("Archive member escapes install folder")
    return dest
def extract_zip(z,dest):
    dest=Path(dest);dest.mkdir(parents=True,exist_ok=True)
    for info in z.infolist():
        path=path_member(dest,info.filename)
        if stat.S_ISLNK(info.external_attr>>16):raise ValueError("ZIP symlink rejected: "+info.filename)
        if info.is_dir():path.mkdir(parents=True,exist_ok=True)
        else:
            path.parent.mkdir(parents=True,exist_ok=True)
            with z.open(info) as src,path.open("wb") as out:shutil.copyfileobj(src,out)
            # Preserve executable bits of executable Unix files, not special mode bits.
            mode=(info.external_attr>>16)&0o777
            if not WIN and mode:path.chmod(mode)
def make_payload(root=HERE):
    """Package local checkout using the release gate's exact required manifest."""
    root=Path(root)
    if not (root/"release_gate.py").is_file():raise RuntimeError("This is the checkout builder; obtain standalone build.py from Releases/Actions.")
    from release_gate import REQUIRED
    files=list(REQUIRED)
    if (root/"package-lock.json").is_file():files.append("package-lock.json")
    manifest={n:hash_file(root/n) for n in files}
    data=io.BytesIO()
    with zipfile.ZipFile(data,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for name in files:
            info=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED
            z.writestr(info,(root/name).read_bytes())
        info=zipfile.ZipInfo("SHA256.json",date_time=(1980,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED
        z.writestr(info,json.dumps(manifest,sort_keys=True).encode())
    return data.getvalue()
def get_payload():
    if PACKED_SOURCE_B64:
        data=base64.b64decode(PACKED_SOURCE_B64,validate=True)
        if digest(data)!=PACKED_SOURCE_SHA256:raise ValueError("Embedded source archive checksum mismatch")
        return data
    return make_payload()
def verify_archive(data):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if z.testzip() is not None:raise ValueError("Corrupt source archive")
        manifest=json.loads(z.read("SHA256.json"))
        if len(z.namelist())!=len(manifest)+1 or set(z.namelist()) != set(manifest)|{"SHA256.json"}:raise ValueError("Source archive manifest mismatch")
        for name,h in manifest.items():
            if digest(z.read(name))!=h:raise ValueError("Source asset checksum mismatch: "+name)
        for name in ("native_app.py","studio.py","ui_attacher.py","ui_blocks.py","engine.py","requirements-desktop.txt","requirements-voice.txt","workspace.py","voice.py","package.json"):
            if name not in manifest:raise ValueError("Required source missing: "+name)
    return manifest
def source_valid(app,manifest):
    try:return all((app/n).is_file() and not (app/n).is_symlink() and hash_file(app/n)==v for n,v in manifest.items())
    except OSError:return False
def install_source(root,log):
    data=get_payload();manifest=verify_archive(data);release=digest(data)[:16]
    versions=root/"releases";versions.mkdir(parents=True,exist_ok=True)
    app=versions/release
    if source_valid(app,manifest):
        log("Source already verified: "+release);return app,release,manifest
    if app.exists():
        for candidate in sorted(versions.glob(release+"-repair-*")):
            if source_valid(candidate,manifest):
                log("Reusing verified repaired source: "+candidate.name);return candidate,release,manifest
        # Never overwrite files changed by the owner. A repaired copy gets its own folder.
        app=versions/(release+"-repair-"+uuid.uuid4().hex[:8])
    stage=versions/(".stage-"+uuid.uuid4().hex)
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:extract_zip(z,stage)
        if not source_valid(stage,manifest):raise RuntimeError("Extracted source verification failed")
        os.replace(stage,app)
    finally:
        if stage.exists():shutil.rmtree(stage)
    log(f"Unpacked and verified {len(manifest)} source assets: {app}")
    return app,release,manifest
def check_python(exe):
    p=console_python(exe)
    if not p.is_file():raise FileNotFoundError("Python executable not found: "+str(p))
    r=subprocess.run([str(p),"-c","import sys; print(sys.version.split()[0]); raise SystemExit(0 if sys.version_info >= (3,10) else 1)"],capture_output=True,text=True,creationflags=NO_WINDOW,timeout=30)
    if r.returncode:raise RuntimeError("Python 3.10 or newer is required")
    return p,r.stdout.strip()
class Builder:
    def __init__(self,root,log_callback=None):
        self.root=Path(root).expanduser().resolve();self.root.mkdir(parents=True,exist_ok=True)
        self.log_callback=log_callback or print;self.log_path=self.root/"build.log"
        self.proc=None;self.cancel=threading.Event()
    def log(self,message):
        line=str(message)
        with self.log_path.open("a",encoding="utf-8") as f:f.write(time.strftime("[%H:%M:%S] ")+line+"\n")
        self.log_callback(line)
    def check_stop(self):
        if self.cancel.is_set():raise InterruptedError("Setup cancelled")
    def run(self,args,cwd=None,env=None):
        self.check_stop();args=list(map(str,args));self.log("Running: "+subprocess.list2cmdline(args))
        self.proc=subprocess.Popen(args,cwd=cwd,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding="utf-8",errors="replace",text=True,creationflags=NO_WINDOW)
        try:
            for line in self.proc.stdout:
                self.log(line.rstrip());self.check_stop()
            rc=self.proc.wait()
            self.check_stop()
            if rc:raise RuntimeError("Command failed (exit "+str(rc)+"). See "+str(self.log_path))
        finally:
            if self.proc.poll() is None:
                self.proc.terminate()
                try:self.proc.wait(timeout=5)
                except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait()
            self.proc=None
    def stop(self):
        self.cancel.set()
        p=self.proc
        if p and p.poll() is None:
            try:p.terminate()
            except OSError:pass
    def query(self,args,cwd=None,env=None):
        self.check_stop()
        try:
            r=subprocess.run(list(map(str,args)),cwd=cwd,env=env,capture_output=True,encoding="utf-8",errors="replace",timeout=30,creationflags=NO_WINDOW)
            return r.returncode==0,r.stdout.strip()
        except (OSError,subprocess.TimeoutExpired):return False,""
    def venv(self,python):
        base,version=check_python(python);tag=digest(str(base).encode())[:12];folder=self.root/"environments"/tag
        py=folder/("Scripts/python.exe" if WIN else "bin/python")
        if not py.is_file() or not self.query([py,"-c","import sys;assert sys.version_info >= (3,10)"])[0]:
            self.run([base,"-m","venv",folder])
        if not py.is_file():raise RuntimeError("Virtual environment setup failed")
        self.log("Python environment ready: "+version+" / "+str(py))
        return base,py
    def qt(self,py,app):
        # Verify actual modules used by the desktop, including Qt WebEngine.
        probe="import PySide6; from PySide6.QtWebEngineWidgets import QWebEngineView; from PySide6.QtWidgets import QApplication; v=tuple(map(int,PySide6.__version__.split('.')[:2])); assert (6,8)<=v<(7,0); print(PySide6.__version__)"
        ok,version=self.query([py,"-c",probe])
        if not ok:
            self.run([py,"-m","pip","install","--disable-pip-version-check","-r",app/"requirements-desktop.txt"])
            ok,version=self.query([py,"-c",probe])
        if not ok:raise RuntimeError("Qt desktop installation did not pass import verification")
        self.log("Qt / WebEngine ready: "+version)
    def voice(self,py,app):
        probe="import faster_whisper,sounddevice; print('Local speech addons ready')"
        ok,_=self.query([py,"-c",probe])
        if not ok:
            self.run([py,"-m","pip","install","--disable-pip-version-check","-r",app/"requirements-voice.txt"])
        if not self.query([py,"-c",probe])[0]:raise RuntimeError("Local voice addons did not pass import verification")
        self.log("Local microphone and multilingual speech recognition ready (model fetched on first voice use)")
    def fetch_json(self,url):
        self.check_stop()
        req=urllib.request.Request(url,headers={"User-Agent":"AethexFlow-Studio-Builder/1.0","Accept":"application/json"})
        with urllib.request.urlopen(req,timeout=40) as response:return json.load(response)
    def fetch_text(self,url):
        self.check_stop()
        with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"AethexFlow-Studio-Builder/1.0"}),timeout=40) as response:return response.read().decode("utf-8")
    def download(self,url,dest,expected):
        if not re.fullmatch(r"[0-9a-fA-F]{64}",expected):raise ValueError("Official SHA-256 is missing; select a verified local binary")
        dest=Path(dest);dest.parent.mkdir(parents=True,exist_ok=True)
        if dest.is_file() and hash_file(dest)==expected.lower():self.log("Reused checksum-verified download "+dest.name);return dest
        temp=dest.with_name(dest.name+".part");h=hashlib.sha256();received=0;last=0
        self.log("Downloading "+url)
        try:
            req=urllib.request.Request(url,headers={"User-Agent":"AethexFlow-Studio-Builder/1.0","Accept":"application/octet-stream"})
            with urllib.request.urlopen(req,timeout=60) as r,temp.open("wb") as out:
                while True:
                    self.check_stop();data=r.read(1024*1024)
                    if not data:break
                    out.write(data);h.update(data);received+=len(data)
                    if received-last>=10*1024*1024:self.log(f"Received {received/1024/1024:.1f} MiB");last=received
            if h.hexdigest()!=expected.lower():raise ValueError("Download SHA-256 mismatch: "+dest.name)
            os.replace(temp,dest);self.log("SHA-256 verified: "+dest.name);return dest
        finally:temp.unlink(missing_ok=True)
    def npm_cmd(self,node,env):
        node=Path(node);cli=node.parent/"node_modules/npm/bin/npm-cli.js"
        if cli.is_file():return [str(node),str(cli)]
        npm=shutil.which("npm",path=env.get("PATH"))
        if not npm:return None
        # Windows npm.cmd is a batch wrapper. Run its npm-cli.js directly when installed normally.
        cli=Path(npm).parent/"node_modules/npm/bin/npm-cli.js"
        if cli.is_file():return [str(node),str(cli)]
        if WIN and Path(npm).suffix.lower() in (".cmd",".bat"):
            return [os.environ.get("COMSPEC","cmd.exe"),"/d","/c",npm]
        return [npm]
    def node_env(self,node):
        env=os.environ.copy();env["PATH"]=str(Path(node).parent)+os.pathsep+env.get("PATH","");return env
    def node_ready(self,node):
        if not node:return False
        env=self.node_env(node);npm=self.npm_cmd(node,env)
        return bool(npm and self.query([node,"-e","if(Number(process.versions.node.split('.')[0])<18)process.exit(1)"],env=env)[0] and self.query([*npm,"--version"],env=env)[0])
    def prepare_node(self,force=False):
        cache=self.root/"runtime"/"node"
        # Existing managed runtimes are preferred; no global environment changes.
        cached=sorted(cache.glob("*/node.exe" if WIN else "*/bin/node"),reverse=True)
        for node in cached:
            if self.node_ready(node):self.log("Reusing portable Node.js: "+str(node));return node
        node=shutil.which("node")
        if not force and node and self.node_ready(node):self.log("Reusing installed Node.js/npm: "+node);return Path(node)
        if not WIN:raise RuntimeError("Install Node.js/npm from https://nodejs.org on this OS; portable auto-download is implemented for Windows.")
        arch=windows_arch()
        index=self.fetch_json("https://nodejs.org/dist/index.json")
        version,filename=select_node(index,arch)
        base="https://nodejs.org/dist/"+version+"/"
        sums=self.fetch_text(base+"SHASUMS256.txt");expected=select_checksum(sums,filename)
        zfile=self.download(base+filename,self.root/"downloads"/filename,expected)
        stage=cache/(".stage-"+uuid.uuid4().hex);dest=cache/version
        try:
            with zipfile.ZipFile(zfile) as z:extract_zip(z,stage)
            source=stage/filename.removesuffix(".zip")
            if not (source/"node.exe").is_file():raise RuntimeError("Node archive missing node.exe")
            if not self.node_ready(source/"node.exe"):raise RuntimeError("Portable Node/npm failed readiness checks")
            if dest.exists():dest=cache/(version+"-"+uuid.uuid4().hex[:8])
            os.replace(source,dest);return dest/"node.exe"
        finally:
            if stage.exists():shutil.rmtree(stage)
    def js(self,node,app):
        env=self.node_env(node);npm=self.npm_cmd(node,env)
        if not npm:raise RuntimeError("npm unavailable")
        probe="require('@babel/parser');require('postcss');console.log('JS editor adapters ready')"
        ok,_=self.query([node,"-e",probe],cwd=app,env=env)
        if not ok:self.run([*npm,"ci" if (app/"package-lock.json").is_file() else "install","--no-audit","--no-fund"],cwd=app,env=env)
        if not self.query([node,"-e",probe],cwd=app,env=env)[0]:raise RuntimeError("Babel/PostCSS failed import verification")
        self.log("Babel/PostCSS editor addons ready");return env
    def llama(self,selected,auto):
        if selected:
            p=Path(selected).expanduser().resolve()
            if not p.is_file():raise FileNotFoundError("llama-server not found: "+str(p))
            self.log("Using selected llama-server: "+str(p));return p
        found=shutil.which("llama-server")
        if found:return Path(found)
        cache=self.root/"runtime"/"llama"
        for exe in sorted(cache.glob("**/llama-server.exe" if WIN else "**/llama-server"),reverse=True):
            if exe.is_file() and self.query([exe,"--version"])[0]:self.log("Reusing local llama-server: "+str(exe));return exe
        if not auto:return None
        if not WIN:raise RuntimeError("Choose an installed llama-server executable; automatic CPU runtime download is implemented for Windows.")
        arch=windows_arch()
        info=self.fetch_json("https://api.github.com/repos/ggml-org/llama.cpp/releases/latest")
        try:asset=select_llama(info,arch)
        except RuntimeError:
            info=self.fetch_json("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=30")
            asset=select_llama(info,arch)
        filename=asset["name"];checksum=asset["digest"].split(":",1)[1]
        archive=self.download(asset["browser_download_url"],self.root/"downloads"/filename,checksum)
        stage=cache/(".stage-"+uuid.uuid4().hex)
        try:
            with zipfile.ZipFile(archive) as z:extract_zip(z,stage)
            exe=next(stage.rglob("llama-server.exe"),None)
            if exe is None:raise RuntimeError("Official CPU package lacks llama-server.exe")
            if not self.query([exe,"--version"])[0]:raise RuntimeError("Downloaded llama-server cannot start. Check CPU architecture and Visual C++ runtime, or select your installed llama-server.")
            relative=exe.relative_to(stage);dest=cache/(Path(filename).stem+"-"+checksum[:10]);cache.mkdir(parents=True,exist_ok=True)
            if dest.exists():dest=cache/(dest.name+"-"+uuid.uuid4().hex[:8])
            os.replace(stage,dest);result=dest/relative;self.log("Local llama-server ready: "+str(result));return result
        finally:
            if stage.exists():shutil.rmtree(stage)
    def install(self,python,model="",llama="",mmproj="",download_llama=False,force_node=False,verify=False,launch=True):
        self.check_stop();self.log("AethexFlow Studio setup / upgrade")
        original=read_json(SETTINGS,{})
        # User-specified local paths override previous values; otherwise preserve existing valid selections.
        def choose(value,key):
            if value:return value
            prior=original.get(key,"")
            return prior if prior and Path(prior).is_file() else ""
        model=choose(model,"model");llama=choose(llama,"llama");mmproj=choose(mmproj,"mmproj")
        for value,key in ((model,"GGUF model"),(mmproj,"mmproj")):
            if value and (not Path(value).expanduser().is_file() or Path(value).suffix.lower()!=".gguf"):raise ValueError(key+" must be an existing .gguf file")
        check_python(python)
        if llama and not Path(llama).expanduser().is_file():raise FileNotFoundError("Selected llama-server not found: "+llama)
        app,release,manifest=install_source(self.root,self.log)
        base,py=self.venv(python);self.qt(py,app);self.voice(py,app);node=self.prepare_node(force_node);env=self.js(node,app)
        selected=self.llama(llama,download_llama)
        if verify:
            # Same complete functional tests from the installed source/environment.
            self.run([py,app/"release_gate.py","adapter"],cwd=app,env=env)
            self.run([py,app/"native_smoke.py"],cwd=app,env=env)
        self.check_stop()
        config=dict(original)
        config["python"]=str(base)
        config["install_target"]=str(self.root)
        config["llama"]=str(selected) if selected else ""
        config["model"]=str(Path(model).expanduser().resolve()) if model else ""
        config["mmproj"]=str(Path(mmproj).expanduser().resolve()) if mmproj else ""
        config["auto_start"]=True
        # Keep existing project paths and state; never replace workspace databases.
        # A new downloaded CPU runtime must not inherit incompatible GPU layers.
        if selected and not llama:config["gpu_layers"]=0
        atomic_json(SETTINGS,config)
        atomic_json(STATE/"native-setup.json",{"native_ready":True,"jsx_adapter_ready":True,"installed_release":release})
        info={"release":release,"app":str(app),"python":str(py),"node":str(node),"state":str(STATE),"llama":config["llama"],"model":config["model"],"source_assets":len(manifest)}
        atomic_json(self.root/"installation.json",info)
        launcher=self.root/"AethexFlow Studio.pyw"
        launcher.write_text(LAUNCHER,encoding="utf-8")
        self.log("Build complete. Native desktop launcher: "+str(launcher))
        if not config["model"]:self.log("No GGUF selected yet. Choose your local model inside Settings.")
        if launch:self.launch(info)
        return info
    def launch(self,info):
        env=self.node_env(info["node"]);env["AFX_FORGE_HOME"]=info["state"]
        log=Path(info["state"])/"native-launch.log";log.parent.mkdir(parents=True,exist_ok=True)
        with log.open("a",encoding="utf-8") as dest:
            p=subprocess.Popen([str(window_python(info["python"])),str(Path(info["app"])/"native_app.py")],cwd=info["app"],env=env,stdout=dest,stderr=dest,creationflags=NO_WINDOW)
        time.sleep(1)
        if p.poll() is not None:raise RuntimeError("Native Studio exited immediately. Check "+str(log))
        self.log("Native Studio process started (PID "+str(p.pid)+")")

def windows_arch():
    v=platform.machine().lower()
    if v in ("amd64","x86_64"):return "x64"
    if v in ("arm64","aarch64"):return "arm64"
    raise RuntimeError("Windows portable runtime supports x64 and ARM64. Select locally installed addons for other architectures.")
def select_node(index,arch):
    if not isinstance(index,list):raise RuntimeError("Official Node.js release index is invalid")
    for release in index:
        version=release.get("version","")
        if release.get("lts") and re.fullmatch(r"v\d+\.\d+\.\d+",version) and ("win-"+arch+"-zip") in release.get("files",[]):
            return version,f"node-{version}-win-{arch}.zip"
    raise RuntimeError("No official LTS Windows Node.js ZIP found for "+arch)
def select_checksum(text,filename):
    for line in text.splitlines():
        parts=line.strip().split(maxsplit=1)
        if len(parts)==2 and parts[1].lstrip("*")==filename and re.fullmatch(r"[0-9a-fA-F]{64}",parts[0]):return parts[0].lower()
    raise RuntimeError("Official Node.js checksum missing: "+filename)
def select_llama(releases,arch):
    if isinstance(releases,dict):releases=[releases]
    for release in releases:
        if release.get("draft") or release.get("prerelease"):continue
        for a in release.get("assets",[]):
            name=a.get("name","");url=a.get("browser_download_url","");d=a.get("digest","") or ""
            # Only released Windows CPU assets, not CUDA/Vulkan or third-party builds.
            if re.fullmatch(r"llama-[A-Za-z0-9_.-]+-bin-win-cpu-"+arch+r"\.zip",name,re.I) and url.startswith("https://github.com/ggml-org/llama.cpp/releases/download/") and url.rsplit("/",1)[-1]==name and re.fullmatch(r"sha256:[0-9a-fA-F]{64}",d):
                return a
    raise RuntimeError("No checksum-published official Windows CPU llama.cpp binary found. Choose your existing llama-server or download it from https://github.com/ggml-org/llama.cpp/releases.")

LAUNCHER=r'''"""Launch the installed native Studio. Settings and model remain local."""
import json,os,subprocess,sys
from pathlib import Path
try:
    root=Path(__file__).resolve().parent
    info=json.loads((root/"installation.json").read_text(encoding="utf-8"))
    py=Path(info["python"])
    if os.name=="nt" and py.with_name("pythonw.exe").is_file():py=py.with_name("pythonw.exe")
    env=os.environ.copy();env["AFX_FORGE_HOME"]=info["state"];env["PATH"]=str(Path(info["node"]).parent)+os.pathsep+env.get("PATH","")
    target=Path(info["app"])/"native_app.py"
    if not py.is_file() or not target.is_file():raise FileNotFoundError("Installed runtime/source missing. Run build.py again.")
    log=Path(info["state"])/"native-launch.log";log.parent.mkdir(parents=True,exist_ok=True)
    with log.open("a",encoding="utf-8") as out:subprocess.Popen([str(py),str(target)],cwd=target.parent,env=env,stdout=out,stderr=out,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
except Exception as exc:
    try:
        import tkinter as tk
        from tkinter import messagebox
        root=tk.Tk();root.withdraw();messagebox.showerror("AethexFlow Studio",str(exc));root.destroy()
    except Exception:print(exc,file=sys.stderr)
'''

def gui():
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    saved=read_json(SETTINGS,{})
    root=tk.Tk();root.title("AethexFlow Studio · Setup");root.geometry("830x650");root.minsize(690,560)
    root.configure(bg="#172333")
    style=ttk.Style(root);style.theme_use("clam")
    style.configure(".",font=("Segoe UI",10),background="#172333",foreground="#e6eef7",fieldbackground="#25394d")
    style.configure("TButton",padding=8,background="#2d4c61",foreground="#eff8ff")
    body=ttk.Frame(root,padding=22);body.pack(fill="both",expand=True)
    ttk.Label(body,text="AethexFlow Studio",font=("Segoe UI",22,"bold")).pack(anchor="w")
    ttk.Label(body,text="Native DAG + AI assistant + Visual UI Attacher",foreground="#a8d8d1").pack(anchor="w",pady=(3,14))
    variables={}
    def field(key,title,value,kind):
        ttk.Label(body,text=title).pack(anchor="w",pady=(5,0))
        row=ttk.Frame(body);row.pack(fill="x");var=tk.StringVar(value=str(value or ""));variables[key]=var
        ttk.Entry(row,textvariable=var).pack(side="left",fill="x",expand=True)
        def pick():
            p=filedialog.askdirectory(title=title) if kind=="dir" else filedialog.askopenfilename(title=title,filetypes=[("GGUF model","*.gguf"),("All files","*.*")] if kind=="gguf" else [("Executable","*.exe"),("All files","*.*")])
            if p:var.set(p)
        ttk.Button(row,text="Browse",command=pick).pack(side="right",padx=(5,0))
    field("target","Install folder",saved.get("install_target") or default_target(),"dir")
    field("python","Python executable",saved.get("python") or console_python(sys.executable),"exe")
    field("llama","Existing llama-server (optional if downloading)",saved.get("llama",""),"exe")
    field("model","Local GGUF model (optional until first launch)",saved.get("model",""),"gguf")
    field("mmproj","Vision mmproj (optional)",saved.get("mmproj",""),"gguf")
    auto=tk.BooleanVar(value=WIN and not bool(saved.get("llama") and Path(saved["llama"]).is_file()))
    ttk.Checkbutton(body,text="Download official CPU llama-server if missing (Windows)",variable=auto).pack(anchor="w",pady=8)
    label=ttk.Label(body,text="Ready to build. Existing valid addons will be reused.",foreground="#7be1c5");label.pack(anchor="w")
    progress=ttk.Progressbar(body,mode="indeterminate");progress.pack(fill="x",pady=7)
    logbox=tk.Text(body,height=9,bg="#0e1927",fg="#c9d9e9",font=("Consolas",9),wrap="word");logbox.pack(fill="both",expand=True);logbox.configure(state="disabled")
    controls=ttk.Frame(body);controls.pack(fill="x",pady=(9,0));events=queue.Queue();state={"builder":None,"running":False}
    def append(line):
        logbox.configure(state="normal");logbox.insert("end",line+"\n");logbox.see("end");logbox.configure(state="disabled")
    def start():
        if state["running"]:return
        values={k:v.get().strip() for k,v in variables.items()}
        if not values["target"] or not values["python"]:messagebox.showerror("Missing setup data","Select an install folder and Python executable.");return
        state["running"]=True;go.configure(state="disabled");progress.start(12);label.configure(text="Preparing source and required addons…")
        download=auto.get()
        def work():
            try:
                b=Builder(values["target"],lambda line:events.put(("log",line)));state["builder"]=b
                b.install(values["python"],values["model"],values["llama"],values["mmproj"],download_llama=download)
                events.put(("done","Build complete. Studio is launching."))
            except Exception as e:events.put(("error",str(e)))
        threading.Thread(target=work,daemon=True).start()
    def cancel():
        if state["running"]:
            if state["builder"]:state["builder"].stop()
            label.configure(text="Stopping setup…");return
        root.destroy()
    go=ttk.Button(controls,text="Update & launch Studio" if (Path(saved.get("install_target") or default_target())/"installation.json").is_file() else "Build & launch Studio",command=start);go.pack(side="right")
    ttk.Button(controls,text="Cancel / Close",command=cancel).pack(side="right",padx=8)
    def poll():
        try:
            while True:
                kind,value=events.get_nowait()
                if kind=="log":append(value);label.configure(text=value[:150])
                else:
                    state["running"]=False;progress.stop();go.configure(state="normal");label.configure(text=value)
                    if kind=="done":root.after(1000,root.destroy);return
                    append("ERROR: "+value);messagebox.showerror("Setup failed",value+"\nSee build.log in the installation folder.",parent=root)
        except queue.Empty:pass
        root.after(120,poll)
    root.protocol("WM_DELETE_WINDOW",cancel);root.after(120,poll)
    # An already-configured installation needs no repeated path selection.
    if (Path(saved.get("install_target") or default_target())/"installation.json").is_file() and saved.get("python") and Path(saved["python"]).is_file():
        label.configure(text="Existing setup detected. Updating automatically…");root.after(900,start)
    root.mainloop()

def main():
    if len(sys.argv)==1:gui();return 0
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--headless",action="store_true",help="Use command line setup rather than graphical installer")
    cli.add_argument("--target",default=str(default_target()));cli.add_argument("--python",default=str(console_python(sys.executable)))
    cli.add_argument("--model",default="");cli.add_argument("--llama",default="");cli.add_argument("--mmproj",default="")
    cli.add_argument("--download-llama",action="store_true");cli.add_argument("--force-portable-node",action="store_true")
    cli.add_argument("--extract-only",action="store_true",help="Verify and unpack source without downloading dependencies")
    cli.add_argument("--no-launch",action="store_true");cli.add_argument("--verify",action="store_true",help="Exercise actual installed source adapter and native desktop tests")
    args=cli.parse_args()
    try:
        b=Builder(args.target)
        if args.extract_only:install_source(b.root,b.log)
        else:b.install(args.python,args.model,args.llama,args.mmproj,download_llama=args.download_llama,force_node=args.force_portable_node,verify=args.verify,launch=not args.no_launch)
        return 0
    except Exception as exc:
        traceback.print_exc();return 1
if __name__=="__main__":raise SystemExit(main())
