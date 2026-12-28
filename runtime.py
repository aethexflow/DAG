"""Persistent local runtime lifecycle, llama.cpp streaming chat and research tools."""
from __future__ import annotations
import os,sys,json,subprocess,threading,socket,secrets,time,urllib.request,urllib.parse,urllib.error,hashlib,shutil,re,zipfile,platform
from pathlib import Path
from packet_codec import make,page,encode
from forge_core import HOME,json_load,json_save,path_in,import_zip
CFG=HOME/"studio-settings.json"
DEFAULT={"python":(shutil.which("python") or "") if getattr(sys,"frozen",False) else sys.executable,"llama":"","model":"","mmproj":"","context":8192,"gpu_layers":0,"threads":0,"max_tokens":2048,"temperature":0.25,"auto_start":True,"online":True,"native_window":True}
def config():
    return {**DEFAULT,**json_load(CFG,{})}
def save_config(v):
    s={**DEFAULT,**v}
    for k in ("context","max_tokens","threads","gpu_layers"):s[k]=int(s[k])
    s["temperature"]=float(s["temperature"])
    if s["context"]<=0 or s["max_tokens"]<=0 or s["threads"]<0 or s["gpu_layers"]< -1:raise ValueError("Invalid runtime settings")
    if s["python"] and not Path(s["python"]).is_file():raise ValueError("Python executable not found")
    for k in ("llama","model","mmproj"):
        if s[k] and not Path(s[k]).is_file():raise ValueError(k+" path not found")
    if s["model"] and Path(s["model"]).suffix.lower()!=".gguf":raise ValueError("Choose a GGUF model")
    json_save(CFG,s);return s
def pick_file(kind):
    import tkinter as tk
    from tkinter import filedialog
    r=tk.Tk();r.withdraw()
    try:
        r.attributes("-topmost",True)
        if kind in ("folder","project","destination"):return filedialog.askdirectory(title="Select project folder")
        if kind=="savezip":return filedialog.asksaveasfilename(defaultextension=".zip",filetypes=[("ZIP archive","*.zip")])
        if kind=="savepacket":return filedialog.asksaveasfilename(defaultextension=".packet.json",filetypes=[("Packet","*.packet.json")])
        if kind in ("model","mmproj"):return filedialog.askopenfilename(title="Select GGUF",filetypes=[("GGUF model","*.gguf"),("All files","*")])
        if kind=="zip":return filedialog.askopenfilename(filetypes=[("ZIP archive","*.zip")])
        return filedialog.askopenfilename(title="Select "+kind)
    finally:r.destroy()
def free_port():
    s=socket.socket();s.bind(("127.0.0.1",0));port=s.getsockname()[1];s.close();return port
class Runtime:
    def __init__(self):
        self.lock=threading.RLock();self.proc=None;self.port=None;self.key=None;self.state="not_configured";self.error="";self.want=False;self.close_event=threading.Event();self.cfg=config();self.log=HOME/"llama-server.log";self.generation=0
        threading.Thread(target=self.monitor,daemon=True).start()
    def status(self):
        with self.lock:return {"state":self.state,"error":self.error,"pid":self.proc.pid if self.proc and self.proc.poll() is None else None,"model":Path(self.cfg.get("model","")).name,"configured":bool(self.cfg.get("llama") and self.cfg.get("model"))}
    def update(self,s):
        with self.lock:
            old=self.cfg;new=save_config(s);changed=any(old.get(k)!=new.get(k) for k in ("llama","model","mmproj","context","gpu_layers","threads"))
            if changed:self.stop();self.cfg=new
            else:self.cfg=new
            if changed and new["auto_start"] and new["llama"] and new["model"]:self.start()
        return self.status()
    def start(self):
        with self.lock:
            if self.proc and self.proc.poll() is None:return self.status()
            c=self.cfg
            if not c.get("llama") or not c.get("model"):
                self.state="not_configured";self.error="Select llama-server and a local GGUF in Settings.";return self.status()
            if not Path(c["llama"]).is_file() or not Path(c["model"]).is_file():
                self.state="failed";self.error="Configured runtime or model is missing. Update Settings.";self.want=False;return self.status()
            self.port=free_port();self.key=secrets.token_urlsafe(24);self.state="loading";self.error="";self.want=True;self.generation+=1
            args=[c["llama"],"-m",c["model"],"--host","127.0.0.1","--port",str(self.port),"--api-key",self.key,"-c",str(c["context"]),"-ngl",str(c["gpu_layers"])]
            if c["threads"]:args+=["-t",str(c["threads"])]
            if c.get("mmproj"):args+=["--mmproj",c["mmproj"]]
            HOME.mkdir(parents=True,exist_ok=True)
            try:
                with self.log.open("w",encoding="utf-8") as f:
                    self.proc=subprocess.Popen(args,cwd=str(Path(c["llama"]).parent),stdout=f,stderr=subprocess.STDOUT,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0) if os.name=="nt" else 0)
            except OSError as e:self.state="failed";self.error=str(e);self.want=False
            return self.status()
    def stop(self):
        with self.lock:
            self.want=False;self.generation+=1
            p=self.proc;self.proc=None;self.state="stopped"
            if p and p.poll() is None:
                p.terminate()
                try:p.wait(timeout=5)
                except subprocess.TimeoutExpired:p.kill();p.wait()
    def close(self):self.close_event.set();self.stop()
    def monitor(self):
        if self.cfg.get("auto_start"):self.start()
        delay=1
        while not self.close_event.wait(1):
            with self.lock:p=self.proc;want=self.want;port=self.port;key=self.key
            if not want:continue
            if p is None or p.poll() is not None:
                with self.lock:
                    if p is not self.proc or not self.want:continue
                    self.state="recovering";self.error="llama-server exited; inspect runtime log. Retrying with backoff."
                if self.close_event.wait(delay):break
                with self.lock:
                    if self.want and p is self.proc:self.start()
                delay=min(delay*2,60);continue
            try:
                req=urllib.request.Request(f"http://127.0.0.1:{port}/health",headers={"Authorization":"Bearer "+key})
                with urllib.request.urlopen(req,timeout=2) as r:ok=r.status==200
                if ok:
                    with self.lock:
                        if p is self.proc:self.state="ready";self.error="";delay=1
            except Exception:pass
    def wait_ready(self,cancel=None):
        while True:
            st=self.status()
            if st["state"]=="ready":return
            if st["state"] in ("not_configured","stopped","failed"):raise RuntimeError(st["error"] or "Local runtime is stopped.")
            if cancel and cancel.is_set():raise InterruptedError("Cancelled")
            time.sleep(.2)
    def chat(self,messages,emit=None,cancel=None,structured=False):
        self.wait_ready(cancel)
        with self.lock:
            port,key,gen,c=self.port,self.key,self.generation,dict(self.cfg)
        body={"model":Path(c["model"]).name,"messages":messages,"temperature":c["temperature"],"max_tokens":c["max_tokens"],"stream":bool(emit)}
        if structured:body["response_format"]={"type":"json_object"}
        req=urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions",data=json.dumps(body,ensure_ascii=False).encode(),headers={"Content-Type":"application/json","Authorization":"Bearer "+key})
        with urllib.request.urlopen(req,timeout=600) as r:
            if not emit:return json.loads(r.read())["choices"][0]["message"].get("content","")
            parts=[]
            for b in r:
                if cancel and cancel.is_set():raise InterruptedError("Cancelled")
                if gen!=self.generation:raise InterruptedError("Runtime changed")
                line=b.decode("utf-8").strip()
                if not line.startswith("data:"):continue
                data=line[5:].strip()
                if data=="[DONE]":break
                obj=json.loads(data);choices=obj.get("choices",[])
                if choices:
                    text=choices[0].get("delta",{}).get("content") or ""
                    if text:parts.append(text);emit(text)
            return "".join(parts)
    def inference(self,settings,messages):return self.chat(messages,structured=True)
def fetch_json(url,token=None):
    headers={"User-Agent":"AethexFlow-Studio/1","Accept":"application/json"}
    if token:headers["Authorization"]="Bearer "+token
    with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=30) as r:return json.loads(r.read())
def research(query,kind="github",offset=1):
    if not config().get("online"):raise ValueError("Online research disabled")
    q=str(query).strip()
    if not q:raise ValueError("Enter a search query")
    if kind=="github":
        o=fetch_json("https://api.github.com/search/repositories?"+urllib.parse.urlencode({"q":q,"sort":"stars","order":"desc","page":offset,"per_page":20}),os.environ.get("GITHUB_TOKEN"))
        rows=[[x["full_name"],x.get("description") or "",x["stargazers_count"],(x.get("license") or {}).get("spdx_id",""),x["html_url"],x.get("updated_at","")] for x in o["items"]]
        return make("table",["name","description","stars","license","url","updated"],rows,{"source":"GitHub","query":q,"total":o["total_count"],"page":offset})
    if kind=="pypi":
        o=fetch_json("https://pypi.org/pypi/"+urllib.parse.quote(q,safe="")+"/json")
        i=o["info"];rows=[[i["name"],i["version"],i.get("summary") or "",i.get("license_expression") or i.get("license") or "",x["url"],x["digests"]["sha256"]] for x in o["urls"]]
        return make("table",["name","version","summary","license","url","sha256"],rows,{"source":"PyPI","query":q})
    if kind=="npm":
        o=fetch_json("https://registry.npmjs.org/-/v1/search?"+urllib.parse.urlencode({"text":q,"size":20,"from":(int(offset)-1)*20}))
        return make("table",["name","version","description","url"],[[x["package"]["name"],x["package"]["version"],x["package"].get("description") or "",x["package"].get("links",{}).get("npm","")] for x in o["objects"]],{"source":"npm","query":q,"total":o["total"],"page":offset})
    if kind=="releases":
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",q):raise ValueError("Enter owner/repository")
        o=fetch_json("https://api.github.com/repos/"+q+"/releases/latest")
        rows=[[x["name"],x["browser_download_url"],x["size"],x.get("digest") or ""] for x in o["assets"]]
        return make("table",["name","url","bytes","digest"],rows,{"source":"GitHub releases","repo":q,"tag":o["tag_name"]})
    raise ValueError("Unknown search provider")
