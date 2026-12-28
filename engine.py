"""Local, dependency-free DAG runtime shared by Studio and exported builds."""
from __future__ import annotations
import os, sys, json, time, shutil, hashlib, zipfile, subprocess, threading, urllib.request, urllib.parse, tempfile, re, pathlib, argparse, base64
from pathlib import Path
from collections import defaultdict, deque

KINDS = {
 "input": {"value": "Hello"},
 "python": {"code":"# inputs contains results from connected nodes.\nresult = {'received': inputs}\n"},
 "command": {"argv":[]},
 "download": {"url":"","filename":"","sha256":""},
 "extract": {"archive":"","destination":"extracted"},
 "file": {"operation":"read","path":"","destination":""},
 "gguf": {"prompt":"Summarize the incoming data accurately."},
 "condition": {"key":"","operator":"truthy","value":True},
 "output": {"filename":"result.json"},
}
DEFAULT_NAMES={"input":"Input","python":"Python Logic","command":"Run Tool","download":"Download Resource","extract":"Extract ZIP","file":"File Operation","gguf":"Local AI","condition":"Condition","output":"Save Result"}
def atomic_json(path, data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+'.'+str(os.getpid())+'.'+str(threading.get_ident())+'.tmp')
    temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8');os.replace(temp,path)
def load_json(path, default=None):
    try:return json.loads(Path(path).read_text(encoding='utf-8'))
    except FileNotFoundError:return default
def safe_path(root, name):
    p=(Path(root)/str(name)).resolve()
    if not p.is_relative_to(Path(root).resolve()):raise ValueError("Path must stay inside project: "+str(name))
    return p
def validate(graph):
    if not isinstance(graph,dict) or not isinstance(graph.get("nodes"),list) or not isinstance(graph.get("edges"),list):raise ValueError("Workflow needs nodes and edges")
    nodes={}
    for n in graph["nodes"]:
        if not isinstance(n,dict) or not re.fullmatch(r"[A-Za-z0-9_-]+",str(n.get("id",""))):raise ValueError("Invalid node ID")
        if n["id"] in nodes:raise ValueError("Duplicate node ID: "+n["id"])
        if n.get("type") not in KINDS or not isinstance(n.get("config",{}),dict):raise ValueError("Invalid node type/config: "+n["id"])
        nodes[n["id"]]=n
    links=defaultdict(list);incoming=defaultdict(list);degree={k:0 for k in nodes};seen=set()
    for e in graph["edges"]:
        a,b=e.get("from"),e.get("to");branch=e.get("branch","always")
        if a not in nodes or b not in nodes or a==b:raise ValueError("Invalid connection")
        if branch not in ("always","true","false") or (branch!="always" and nodes[a]["type"]!="condition"):raise ValueError("Branch requires Condition node")
        if (a,b,branch) in seen:raise ValueError("Duplicate connection")
        seen.add((a,b,branch));links[a].append(b);incoming[b].append(e);degree[b]+=1
    q=deque(k for k in nodes if degree[k]==0);order=[]
    while q:
        a=q.popleft();order.append(a)
        for b in links[a]:
            degree[b]-=1
            if degree[b]==0:q.append(b)
    if len(order)!=len(nodes):raise ValueError("Cycle detected. A DAG cannot contain a loop.")
    return nodes,incoming,order
def lookup(obj,key):
    for k in key.split('.') if key else []:
        obj=obj[int(k)] if isinstance(obj,list) else obj[k]
    return obj
def substitute(value, results):
    if isinstance(value,dict):return {k:substitute(v,results) for k,v in value.items()}
    if isinstance(value,list):return [substitute(v,results) for v in value]
    if not isinstance(value,str):return value
    pattern=r"\$\{([A-Za-z0-9_-]+)(?:\.([^}]+))?\}"
    def get(m):return lookup(results[m.group(1)],m.group(2) or "")
    m=re.fullmatch(pattern,value)
    if m:return get(m)
    return re.sub(pattern,lambda m: str(get(m)) if isinstance(get(m),(str,int,float)) else json.dumps(get(m),ensure_ascii=False),value)
def local_ai(settings, messages):
    model=Path(str(settings.get("model",""))).expanduser()
    mode=settings.get("mode","python")
    if mode=="python":
        if not model.is_file():raise ValueError("Select your local GGUF file in AI Settings.")
        try:from llama_cpp import Llama
        except ImportError:raise RuntimeError("Install llama-cpp-python in Studio's Python environment, or select llama-cli mode.")
        global _LLM,_LLM_KEY
        with _LLM_LOCK:
            key=(str(model.resolve()),int(settings.get("context",4096)),int(settings.get("gpu_layers",0)))
            if _LLM_KEY!=key:
                if _LLM is not None:
                    _LLM.close()
                _LLM=None;_LLM_KEY=None
                _LLM=Llama(model_path=key[0],n_ctx=key[1],n_gpu_layers=key[2],verbose=False);_LLM_KEY=key
            answer=_LLM.create_chat_completion(messages=messages,temperature=float(settings.get("temperature",.3)),max_tokens=int(settings.get("max_tokens",2048)))
            return answer["choices"][0]["message"]["content"]
    if mode=="cli":
        exe=Path(str(settings.get("cli",""))).expanduser()
        if not exe.is_file() or not model.is_file():raise ValueError("Select llama-cli executable and GGUF model.")
        prompt="\n".join(m["role"].upper()+": "+m["content"] for m in messages)+"\nASSISTANT:"
        proc=subprocess.run([str(exe.resolve()),"-m",str(model.resolve()),"-p",prompt,"-n",str(int(settings.get("max_tokens",2048))),"-c",str(int(settings.get("context",4096))),"-ngl",str(int(settings.get("gpu_layers",0))),"--no-display-prompt","--no-conversation"],capture_output=True,text=True,encoding="utf-8",errors="replace")
        if proc.returncode:raise RuntimeError(proc.stderr)
        return proc.stdout.strip()
    raise ValueError("Unknown GGUF runtime")
_LLM=None; _LLM_KEY=None; _LLM_LOCK=threading.Lock()

class Runner:
    def __init__(self,graph,root,settings=None,emit=None):
        self.graph=graph;self.root=Path(root).resolve();self.root.mkdir(parents=True,exist_ok=True)
        self.settings=settings or {};self.emit=emit or (lambda x:None);self.stop_event=threading.Event();self.paused=threading.Event();self.proc=None
        self.run_dir=self.root/"runs"/(time.strftime("%Y%m%d-%H%M%S")+"-"+str(time.time_ns())[-9:])
        self.results={};self.status={}
    def log(self,message,node=None):
        self.emit({"kind":"log","node":node,"message":str(message),"time":time.strftime("%H:%M:%S")})
    def state(self,node,status,**extra):
        self.status[node]=status;self.emit({"kind":"state","node":node,"status":status,**extra})
    def stop(self):
        self.stop_event.set()
        p=self.proc
        if p and p.poll() is None:
            try:p.terminate()
            except OSError:pass
    def check(self):
        while self.paused.is_set() and not self.stop_event.is_set():time.sleep(.1)
        if self.stop_event.is_set():raise InterruptedError("Run stopped")
    def process(self,argv,cwd,env=None):
        if not isinstance(argv,list) or not argv or not all(isinstance(x,str) for x in argv):raise ValueError("Command argv must be a nonempty JSON array")
        self.proc=subprocess.Popen(argv,cwd=cwd,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding="utf-8",errors="replace",bufsize=1)
        out=[]
        try:
            for line in self.proc.stdout:
                out.append(line);self.log(line.rstrip("\n"))
                if self.stop_event.is_set():self.proc.terminate();break
            rc=self.proc.wait()
        finally:self.proc=None
        if self.stop_event.is_set():raise InterruptedError("Run stopped")
        if rc:raise RuntimeError(f"Process exited {rc}: "+''.join(out[-15:]))
        return {"stdout":"".join(out),"returncode":rc}
    def execute(self,node,inputs):
        kind=node["type"];c={**KINDS[kind],**node.get("config",{})}
        # Python code is literal source, other fields support typed DAG references.
        c={k:(v if k=="code" else substitute(v,self.results)) for k,v in c.items()}
        d=self.run_dir/node["id"];d.mkdir(parents=True,exist_ok=True)
        if kind=="input":return c["value"]
        if kind=="python":
            script=d/"task.py"; inp=d/"input.json";out=d/"output.json"
            atomic_json(inp,inputs)
            script.write_text("import os,json\nfrom pathlib import Path\ninputs=json.loads(Path(os.environ['AFX_INPUT']).read_text(encoding='utf-8'))\nproject=Path(os.environ['AFX_PROJECT'])\nworkdir=Path.cwd()\nresult=None\n"+c["code"]+"\nPath(os.environ['AFX_OUTPUT']).write_text(json.dumps(result,ensure_ascii=False,default=str),encoding='utf-8')\n",encoding="utf-8")
            self.process([self.settings.get("python",sys.executable),str(script)],d,{**os.environ,"AFX_INPUT":str(inp),"AFX_OUTPUT":str(out),"AFX_PROJECT":str(self.root)})
            if not out.is_file():raise RuntimeError("Python node did not write its result.")
            return load_json(out)
        if kind=="command":
            argv=list(c["argv"])
            if argv and argv[0] in ("python","python3"):argv[0]=self.settings.get("python",sys.executable)
            if argv and ("/" in argv[0] or "\\" in argv[0]) and not Path(argv[0]).is_absolute():argv[0]=str(safe_path(self.root,argv[0]))
            return self.process(argv,self.root)
        if kind=="download":
            url=str(c["url"]);parsed=urllib.parse.urlparse(url)
            if parsed.scheme not in ("https","http") or not parsed.hostname:raise ValueError("Provide an HTTP(S) download URL.")
            name=c["filename"] or Path(urllib.parse.unquote(parsed.path)).name or "download.bin"
            dst=safe_path(self.root/"resources",name);dst.parent.mkdir(parents=True,exist_ok=True)
            expected=str(c.get("sha256","")).strip().lower()
            if expected and not re.fullmatch(r"[0-9a-f]{64}",expected):raise ValueError("Invalid SHA-256")
            def hashfile(path):
                h=hashlib.sha256()
                with open(path,"rb") as f:
                    for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
                return h.hexdigest()
            if dst.exists() and (not expected or hashfile(dst)==expected):
                return {"path":str(dst),"sha256":hashfile(dst),"cached":True,"bytes":dst.stat().st_size}
            temp=dst.with_name(dst.name+".part");h=hashlib.sha256();size=0
            try:
                with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"AethexFlow-DAG/1.0"}),timeout=60) as response,open(temp,"wb") as f:
                    if urllib.parse.urlparse(response.geturl()).scheme not in ("http","https"):raise ValueError("Unsafe redirect")
                    for block in iter(lambda:response.read(1024*1024),b""):
                        if self.stop_event.is_set():raise InterruptedError("Run stopped")
                        f.write(block);h.update(block);size+=len(block)
                if expected and h.hexdigest()!=expected:raise ValueError("SHA-256 mismatch")
                os.replace(temp,dst)
            finally:
                if temp.exists():temp.unlink()
            return {"path":str(dst),"sha256":h.hexdigest(),"bytes":size,"cached":False}
        if kind=="extract":
            archive=safe_path(self.root,c["archive"]);dest=safe_path(self.root,c["destination"]);dest.mkdir(parents=True,exist_ok=True)
            with zipfile.ZipFile(archive) as z:
                for info in z.infolist():
                    if self.stop_event.is_set():raise InterruptedError("Run stopped")
                    target=safe_path(dest,info.filename)
                    if (info.external_attr>>16)&0o170000==0o120000:raise ValueError("ZIP symlinks are unsupported")
                    if info.is_dir():target.mkdir(parents=True,exist_ok=True)
                    else:
                        target.parent.mkdir(parents=True,exist_ok=True)
                        with z.open(info) as s,target.open("wb") as f:shutil.copyfileobj(s,f)
            return {"path":str(dest)}
        if kind=="file":
            p=safe_path(self.root,c["path"]);op=c["operation"]
            if op=="read":return {"path":str(p),"text":p.read_text(encoding="utf-8")}
            if op=="list":return {"files":[str(x.relative_to(self.root)) for x in p.rglob("*") if x.is_file()]}
            if op=="copy":
                dst=safe_path(self.root,c["destination"]);dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(p,dst);return {"path":str(dst)}
            if op=="write":
                dst=p;dst.parent.mkdir(parents=True,exist_ok=True);dst.write_text(str(c.get("text",json.dumps(inputs,ensure_ascii=False,indent=2))),encoding="utf-8");return {"path":str(dst)}
            raise ValueError("Unsupported file operation")
        if kind=="gguf":return {"text":local_ai(self.settings,[{"role":"system","content":"You are a local task assistant."},{"role":"user","content":str(c["prompt"])+"\n\nIncoming data:\n"+json.dumps(inputs,ensure_ascii=False)}])}
        if kind=="condition":
            obj=next(iter(inputs.values()),None) if len(inputs)==1 else inputs
            val=lookup(obj,c["key"]) if c["key"] else obj
            op=c["operator"];target=c["value"]
            if op=="truthy":passed=bool(val)
            elif op=="eq":passed=val==target
            elif op=="ne":passed=val!=target
            elif op=="contains":passed=target in val
            elif op=="gt":passed=val>target
            elif op=="lt":passed=val<target
            else:raise ValueError("Unknown operator")
            return {"passed":bool(passed),"value":val}
        if kind=="output":
            p=safe_path(self.root/"output",c["filename"]);value=next(iter(inputs.values())) if len(inputs)==1 else inputs
            atomic_json(p,value);return {"path":str(p),"value":value}
        raise ValueError("Unknown node type")
    def run(self):
        nodes,incoming,order=validate(self.graph);self.run_dir.mkdir(parents=True,exist_ok=True)
        self.emit({"kind":"run","status":"running","total":len(order),"run_dir":str(self.run_dir)})
        failure=False
        try:
            for idx,nid in enumerate(order):
                self.check()
                edges=incoming[nid];active=[]
                for e in edges:
                    src=e["from"];branch=e.get("branch","always")
                    if self.status.get(src)!="done":continue
                    if branch=="always" or bool(self.results[src]["passed"])==(branch=="true"): active.append(src)
                if edges and not active:
                    self.state(nid,"skipped",progress=idx+1,total=len(order));continue
                if any(self.status.get(e["from"])=="failed" for e in edges):
                    self.state(nid,"skipped",progress=idx+1,total=len(order));continue
                self.state(nid,"running");self.log("Running "+nodes[nid].get("name",nid),nid)
                try:
                    result=self.execute(nodes[nid],{a:self.results[a] for a in active})
                    self.results[nid]=result;atomic_json(self.run_dir/"results.json",self.results)
                    self.state(nid,"done",result=result,progress=idx+1,total=len(order))
                except InterruptedError:raise
                except Exception as exc:
                    failure=True;self.log(str(exc),nid);self.state(nid,"failed",error=str(exc),progress=idx+1,total=len(order))
            status="failed" if failure else "done"
        except InterruptedError:
            status="stopped"
            for nid in order:
                if self.status.get(nid)=="running":self.state(nid,"stopped")
        finally:atomic_json(self.run_dir/"results.json",self.results)
        self.emit({"kind":"run","status":status,"run_dir":str(self.run_dir)})
        return status
