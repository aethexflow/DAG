"""Portable local visual block composer and DAG-to-UI runtime (stdlib only)."""
from __future__ import annotations
import argparse, copy, html, json, os, re, secrets, sys, threading, time, uuid, zipfile
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import engine

def uid(): return uuid.uuid4().hex
def copy_data(x): return copy.deepcopy(x)
def identifier(value):
    if not isinstance(value,str) or not re.fullmatch(r"[A-Za-z0-9_-]+",value):
        raise ValueError("Invalid block/page identifier")
    return value

ROLES=("none","input","run","result","status")
def block(name,markup,css="",js="",role="none",node="",span=1):
    return {"id":uid(),"name":name,"html":markup,"css":css,"js":js,"role":role,"node":node,"span":span}
def validate_block(obj):
    if not isinstance(obj,dict):raise ValueError("Block must be an object")
    b={**block("Untitled block",""),**obj}
    identifier(b["id"])
    for key in ("name","html","css","js","role","node"):
        if not isinstance(b[key],str):raise ValueError("Block "+key+" must be text")
    if not b["name"].strip():raise ValueError("Block name is required")
    if b["role"] not in ROLES:raise ValueError("Unknown DAG binding role")
    if b["node"]:identifier(b["node"])
    if type(b["span"]) is not int or not 1<=b["span"]<=12:raise ValueError("Column span must be between 1 and 12")
    return {k:b[k] for k in ("id","name","html","css","js","role","node","span")}
def template(name):
    common=":host{display:block} h2,h3,p{margin:0 0 12px} button,input,textarea,select{font:inherit} button{cursor:pointer}"
    entries={
      "Heading":('<header><p class="eyebrow">WORKSPACE</p><h1>Your new interface</h1><p>Edit this heading or ask local AI to redesign it.</p></header>', '.eyebrow{font-size:11px;letter-spacing:2px;color:#217b70} h1{font-size:clamp(26px,4vw,42px);line-height:1.12;margin:10px 0}p{color:#53677b}',"none"),
      "Text / card":('<article><h3>Feature card</h3><p>Add your content, functionality or instructions here.</p></article>','article{border:1px solid #dbe4ed;border-radius:12px;padding:20px;background:#fff}p{color:#526478}',"none"),
      "Input field":('<label>Input<textarea data-afx-input rows="4" placeholder="Type a value…"></textarea></label>','label{display:grid;gap:8px;font-weight:600}textarea{box-sizing:border-box;width:100%;resize:vertical;border:1px solid #b5c3d4;border-radius:8px;background:white;color:#17243a;padding:12px}',"input"),
      "Run workflow":('<button data-afx-run>Run workflow</button><p data-afx-message role="status"></p>','button{background:#117c6b;color:white;border:0;border-radius:9px;padding:13px 24px;font-weight:700}button:disabled{opacity:.6}p{margin-top:9px;color:#526478}',"run"),
      "Result viewer":('<h3>Result</h3><pre data-afx-output>Waiting for workflow…</pre>','pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#edf3f7;border:1px solid #dae4eb;color:#233348;border-radius:8px;padding:15px}',"result"),
      "Status / progress":('<h3>Workflow status</h3><p data-afx-status>Ready</p><progress data-afx-progress max="100" value="0"></progress>','progress{width:100%;accent-color:#117c6b}p{font-weight:600;color:#117c6b}',"status"),
      "Metrics":('<div class="metrics"><div><small>Tasks</small><b>0</b></div><div><small>Active</small><b>0</b></div><div><small>Completed</small><b>0</b></div></div>','.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(80px,1fr));gap:10px}.metrics div{padding:16px;border-radius:10px;background:#eef5f7;display:grid;gap:8px}b{font-size:27px}small{color:#53677b}',"none"),
      "Table":('<h3>Records</h3><table><thead><tr><th>Name</th><th>Status</th></tr></thead><tbody><tr><td>Example</td><td>Ready</td></tr></tbody></table>','table{border-collapse:collapse;width:100%}th,td{padding:10px;text-align:left;border-bottom:1px solid #dae4eb}th{background:#edf3f7}',"none"),
      "Navigation":('<nav><b>My project</b><div><a href="#top">Home</a><a href="#content">Content</a></div></nav>','nav{display:flex;justify-content:space-between;align-items:center;gap:12px}nav div{display:flex;gap:16px}a{color:#117c6b;text-decoration:none}',"none"),
      "Blank custom block":('<div>New block</div>',"","none"),
    }
    markup,css,role=entries[name]
    return block(name,markup,common+"\n"+css,role=role)
TEMPLATES=("Heading","Text / card","Input field","Run workflow","Result viewer","Status / progress","Metrics","Table","Navigation","Blank custom block")
def dag_block(node):
    b=template("Input field" if node["type"]=="input" else "Result viewer")
    b["name"]=node.get("name",node["id"]);b["node"]=node["id"]
    if b["role"]=="input":
        b["html"]='<label>'+html.escape(b["name"])+'<textarea data-afx-input rows="3"></textarea></label>'
    else:b["html"]='<h3>'+html.escape(b["name"])+'</h3><pre data-afx-output>Waiting for workflow…</pre>'
    return b

def new_page(name="New interface"):
    return {"id":uid(),"name":name,"columns":2,"background":"#edf2f7","blocks":[]}
def validate_page(page):
    if not isinstance(page,dict):raise ValueError("Page must be an object")
    p={**new_page(),**page}
    identifier(p["id"])
    if not isinstance(p["name"],str) or not p["name"].strip():raise ValueError("Page name is required")
    if type(p["columns"]) is not int or not 1<=p["columns"]<=12:raise ValueError("Columns must be between 1 and 12")
    if not isinstance(p["background"],str) or not re.fullmatch(r"#[0-9a-fA-F]{6}",p["background"]):raise ValueError("Background must be a six-digit hex color")
    if not isinstance(p["blocks"],list):raise ValueError("Blocks must be an array")
    p["blocks"]=[validate_block(b) for b in p["blocks"]]
    ids=[b["id"] for b in p["blocks"]]
    if len(ids)!=len(set(ids)):raise ValueError("Duplicate component IDs")
    return {k:p[k] for k in ("id","name","columns","background","blocks")}
def add_block(page,b,index=None):
    b=validate_block(b);b["id"]=uid()
    if index is None:page["blocks"].append(b)
    else:page["blocks"].insert(index,b)
    return b
def binding_errors(page,graph):
    nodes={n["id"]:n for n in graph.get("nodes",[])}
    out=[];seen=set()
    for b in page["blocks"]:
        if b["role"] in ("input","result"):
            if b["role"]=="result" and not b["node"]:continue # aggregate results
            n=nodes.get(b["node"])
            if n is None:out.append(b["name"]+": select an existing DAG node")
            elif b["role"]=="input":
                if n["type"]!="input":out.append(b["name"]+": bind to an Input node")
                if b["node"] in seen:out.append(b["name"]+": input node has multiple editable controls")
                seen.add(b["node"])
    return out
def apply_inputs(page,graph,values):
    errors=binding_errors(page,graph)
    if errors:raise ValueError("; ".join(errors))
    if not isinstance(values,dict):raise ValueError("Input values must be an object")
    allowed={b["node"] for b in page["blocks"] if b["role"]=="input"}
    if set(values)-allowed:raise ValueError("Unknown UI input binding")
    g=copy_data(graph)
    for n in g["nodes"]:
        if n["id"] in values:n.setdefault("config",{})["value"]=values[n["id"]]
    engine.validate(g)
    return g

class Store:
    def __init__(self,root):self.root=Path(root)
    def path(self,ident):return self.root/(identifier(ident)+".json")
    def list(self):
        out=[]
        if self.root.exists():
            for p in sorted(self.root.glob("*.json")):
                try:
                    d=json.loads(p.read_text(encoding="utf-8"));out.append(d)
                except (OSError,ValueError):continue
        return out
    def get(self,ident):return json.loads(self.path(ident).read_text(encoding="utf-8"))
    def save_page(self,page):
        page=validate_page(page);engine.atomic_json(self.path(page["id"]),page);return page
    def save_block(self,b):
        b=validate_block(b);b["id"]=uid();engine.atomic_json(self.path(b["id"]),b);return b
    def delete(self,ident):self.path(ident).unlink()

class ImportHTML(HTMLParser):
    """Extract inline document body, CSS and scripts; preserve fragment markup."""
    def __init__(self):
        super().__init__(convert_charrefs=False);self.markup=[];self.styles=[];self.scripts=[];self.mode=None;self.external=[];self.body=False;self.has_body=False;self.head=False
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag=="html":return
        if tag=="head":self.head=True;return
        if tag=="body":self.body=True;self.has_body=True;self.markup=[];return
        if tag=="style":self.mode="css";return
        if tag=="script":
            if attrs.get("src"):self.external.append(attrs["src"]);self.mode="skip"
            elif attrs.get("type","").lower() in ("","text/javascript","application/javascript"):self.mode="js"
            else:self.mode="skip";self.external.append("script type="+attrs.get("type",""))
            return
        if tag=="link" and attrs.get("rel")=="stylesheet":self.external.append(attrs.get("href",""));return
        if not self.head and not self.mode:self.markup.append(self.get_starttag_text())
    def handle_startendtag(self,tag,attrs):self.handle_starttag(tag,attrs)
    def handle_endtag(self,tag):
        if tag in ("style","script"):self.mode=None;return
        if tag=="head":self.head=False;return
        if tag in ("html","body"):return
        if not self.head and not self.mode:self.markup.append("</"+tag+">")
    def handle_data(self,data):
        if self.mode=="css":self.styles.append(data)
        elif self.mode=="js":self.scripts.append(data)
        elif not self.mode and not self.head:self.markup.append(data)
    def handle_entityref(self,name):self.handle_data("&"+name+";")
    def handle_charref(self,name):self.handle_data("&#"+name+";")
    def handle_comment(self,data):self.handle_data("<!--"+data+"-->")
def import_html(text,name):
    p=ImportHTML();p.feed(text);p.close()
    return validate_block(block(name,"".join(p.markup),"\n".join(p.styles),"\n".join(p.scripts))),p.external

def model_block(model,prompt,graph,current=None):
    context=[{"id":n["id"],"name":n.get("name",n["id"]),"type":n["type"]} for n in graph.get("nodes",[])]
    msg=[
       {"role":"system","content":"You are a local UI designer. Return only a JSON object with name, html, css, js, role, node, span. HTML is a component fragment, not an entire page. CSS is scoped to a shadow root. JS runs inside a function(root, context); use root.querySelector, not document, to access this block. Use data-afx-input for input, data-afx-run for workflow button, data-afx-output for results, data-afx-status for status and data-afx-progress for progress. role must be none/input/run/result/status. Input role can bind only an existing input node; result can bind an existing node or leave node empty for all. Do not invent nodes or dependencies. Preserve unrequested behaviour when editing. For ordinary UI let role be none and node empty. span is an integer 1 to 12. Use accessible markup and responsive CSS. Do not emit executable backend code."},
       {"role":"user","content":json.dumps({"request":prompt,"available_dag_nodes":context,"current_block":current},ensure_ascii=False)}
    ]
    raw=model(msg)
    if not isinstance(raw,str):raise ValueError("Model did not return text")
    raw=raw.strip()
    if raw.startswith("```"):
        raw=re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$","",raw,flags=re.I)
    obj=json.loads(raw)
    if not isinstance(obj,dict):raise ValueError("Model response is not a block object")
    base={**(current or block("AI block","")),**obj}
    base["id"]=current["id"] if current else uid()
    b=validate_block(base)
    err=binding_errors({"blocks":[b]},graph)
    if err:raise ValueError("; ".join(err))
    return b

# One self-contained responsive page. Block styles live in independent shadow roots.
SCRIPT=r"""
const config = JSON.parse(document.getElementById('afx-config').textContent);
const page=config.page, graph=config.graph, live=config.live;
const panel=document.getElementById('grid'), notice=document.getElementById('notice');
const hosts=[], nodes=Object.fromEntries(graph.nodes.map(n=>[n.id,n]));
window.__AFX_INSPECT=false;window.__AFX_SELECTED=null;
let selectedElement=null,selectedContainer=null;
window.__AFX_EDIT_ELEMENT=(operation,value)=>{
 if(!selectedElement||!selectedContainer)return null;
 if(operation==='text')selectedElement.textContent=value;
 else if(operation==='style')selectedElement.setAttribute('style',value);
 else return null;
 return {id:window.__AFX_SELECTED.id,html:selectedContainer.innerHTML}
};
let running=false;
const showError=(e)=>{notice.textContent=String(e);notice.hidden=false;};
function valueOf(element){
  if(element.type==='checkbox')return element.checked;
  if(element.type==='number')return element.valueAsNumber;
  const raw=element.value;try{return JSON.parse(raw)}catch{return raw}
}
function values(){const result={};for(const h of hosts){
  if(h.block.role==='input'&&h.block.node){const el=h.root.querySelector('[data-afx-input]');if(el)result[h.block.node]=valueOf(el)}
}return result}
async function api(path,payload){
 const options=payload===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)};
 const response=await fetch(path,options), data=await response.json();if(!response.ok)throw Error(data.error||response.statusText);return data
}
async function run(){try{if(!live)throw Error('Static UI. Run the exported build.py for live DAG bindings.'); if(running)return;
 let result=await api('run',{values:values()});update(result)
}catch(e){showError(e)}}
async function stop(){try{if(live)await api('stop',{})}catch(e){showError(e)}}
function update(state){
 running=state.status==='running';const total=graph.nodes.length, finished=Object.values(state.nodes||{}).filter(v=>v!=='running').length;
 for(const h of hosts){
  const b=h.block,root=h.root;
  for(const el of root.querySelectorAll('[data-afx-run]'))el.disabled=running;
  const out=root.querySelector('[data-afx-output]');if(out&&b.role==='result'){
   const v=b.node?(state.results||{})[b.node]:state.results;
   if(v!==undefined)out.textContent=typeof v==='string'?v:JSON.stringify(v,null,2);
   else if(running)out.textContent='Running…';else if(state.status==='failed')out.textContent=state.error||'Workflow failed';
  }
  const status=root.querySelector('[data-afx-status]');if(status)status.textContent=b.node?(state.nodes||{})[b.node]||state.status:state.status;
  const progress=root.querySelector('[data-afx-progress]');if(progress)progress.value=total?100*finished/total:0;
  const msg=root.querySelector('[data-afx-message]');if(msg)msg.textContent=state.error||state.status;
  try{root.dispatchEvent(new CustomEvent('afx-state',{detail:state}))}catch{}
 }
 document.getElementById('stop').disabled=!running;
 notice.textContent=state.error||'';notice.hidden=!state.error;
}
for(const b of page.blocks){
 const outer=document.createElement('article');outer.className='block';outer.dataset.block=b.id;
 outer.style.gridColumn='span '+Math.min(b.span,page.columns);
 const root=outer.attachShadow({mode:'open'});
 const style=document.createElement('style');style.textContent=':host{box-sizing:border-box;display:block;font-family:system-ui,sans-serif;color:#243449} *,*::before,*::after{box-sizing:border-box} img{max-width:100%} '+b.css;
 root.append(style);
 const container=document.createElement('div');container.innerHTML=b.html;root.append(container);
 container.addEventListener('click',e=>{
   if(!window.__AFX_INSPECT)return;
   e.preventDefault();e.stopImmediatePropagation();
   const target=e.target;if(!(target instanceof Element))return;
   selectedElement=target;selectedContainer=container;
   window.__AFX_SELECTED={id:b.id,tag:target.tagName.toLowerCase(),text:target.textContent,style:target.getAttribute('style')||'',nonce:Date.now()+Math.random()};
 },true);
 hosts.push({block:b,root});panel.append(outer);
 const input=root.querySelector('[data-afx-input]');
 if(input&&b.role==='input'&&nodes[b.node]){const v=nodes[b.node].config?.value;
  if(input.type==='checkbox')input.checked=Boolean(v);else if(v!==undefined)input.value=typeof v==='string'?v:JSON.stringify(v)}
 for(const el of root.querySelectorAll('[data-afx-run]'))el.addEventListener('click',e=>{e.preventDefault();run()});
 for(const el of root.querySelectorAll('[data-afx-stop]'))el.addEventListener('click',e=>{e.preventDefault();stop()});
 if(b.js)try{new Function('root','context',b.js)(root,{block:b,graph,values,run,stop,live})}catch(e){showError(b.name+': '+e)}
}
if(!hosts.length){const el=document.createElement('div');el.className='empty';el.textContent='Drop a UI block or a DAG node here to start building.';panel.append(el)}
document.getElementById('stop').addEventListener('click',stop);
if(live){async function poll(){try{update(await api('status'))}catch(e){showError(e)}finally{setTimeout(poll,500)}}poll()}
else document.getElementById('stop').hidden=true;
"""
def render_page(page,graph=None,live=False):
    page=validate_page(page);graph=graph or {"nodes":[],"edges":[],"packages":[]}
    browser_graph={"nodes":[{"id":n["id"],"name":n.get("name",n["id"]),"type":n["type"],"config":{"value":n.get("config",{}).get("value")} if n["type"]=="input" else {}} for n in graph.get("nodes",[])],"edges":graph.get("edges",[])}
    data=json.dumps({"page":page,"graph":browser_graph,"live":live},ensure_ascii=False).replace("<","\\u003c")
    name=html.escape(page["name"])
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
    '<title>'+name+'</title><style>html{color-scheme:light}body{margin:0;background:'+page["background"]+';font:15px system-ui,sans-serif;color:#243449}'
    '.top{display:flex;align-items:center;justify-content:space-between;gap:15px;padding:19px 25px;background:#fff;border-bottom:1px solid #dbe4ed}h1{margin:0;font-size:20px}'
    '#grid{display:grid;grid-template-columns:repeat('+str(page["columns"])+',minmax(0,1fr));gap:15px;padding:22px;max-width:1500px;margin:auto}.block{min-width:0;background:white;border:1px solid #dce5ed;padding:20px;border-radius:13px;box-shadow:0 3px 12px #2d45550b}.empty{grid-column:1/-1;border:2px dashed #adbdca;border-radius:12px;padding:65px 24px;text-align:center;color:#53677b;background:#f9fbfd}#notice{margin:12px 22px;padding:10px;background:#fff0e9;color:#8c3b19;border-radius:8px}#stop{font:inherit;padding:8px 13px;background:#fff;border:1px solid #c0cbd5;border-radius:7px;color:#28394b;cursor:pointer}#stop:disabled{opacity:.5}@media(max-width:650px){#grid{grid-template-columns:1fr;padding:12px}.block{grid-column:1!important}.top{padding:14px}}</style></head><body id="top"><header class="top"><h1>'+
    name+'</h1><button id="stop" disabled>Stop run</button></header><div id="notice" hidden role="alert"></div><main id="content"><div id="grid"></div></main><script id="afx-config" type="application/json">'+data+'</script><script>'+SCRIPT+'</script></body></html>')

class UIHost:
    """Private loopback preview/export runtime. Only the saved DAG may execute."""
    def __init__(self,root,page,graph,settings=None,callback=None,port=0):
        self.root=Path(root).resolve();self.settings=settings or {};self.callback=callback
        self.lock=threading.RLock();self.token=secrets.token_urlsafe(30);self.cancel=threading.Event()
        self.state={"status":"ready","results":{},"nodes":{},"error":""};self.thread=None;self.runner=None
        self.page=validate_page(page);engine.validate(graph);self.graph=copy_data(graph)
        host=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args):pass
            def send(self,status,payload,ctype="application/json"):
                if not isinstance(payload,bytes):payload=json.dumps(payload,ensure_ascii=False,default=str).encode()
                self.send_response(status);self.send_header("Content-Type",ctype);self.send_header("Content-Length",str(len(payload)));self.send_header("Cache-Control","no-store");self.send_header("Referrer-Policy","no-referrer");self.send_header("X-Content-Type-Options","nosniff")
                self.send_header("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval'; style-src 'unsafe-inline'; img-src data: blob: 'self'; connect-src 'self'; font-src data:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
                self.end_headers();self.wfile.write(payload)
            def route(self):
                if self.headers.get("Host")!="127.0.0.1:"+str(self.server.server_port):return None
                p=urlsplit(self.path).path
                prefix="/"+host.token+"/"
                return p[len(prefix):] if p.startswith(prefix) else None
            def do_GET(self):
                path=self.route()
                if path=="":
                    with host.lock:page,graph=copy_data(host.page),copy_data(host.graph)
                    self.send(200,render_page(page,graph,True).encode(),"text/html; charset=utf-8")
                elif path=="status":self.send(200,host.snapshot())
                else:self.send(404,{"error":"Not found"})
            def do_POST(self):
                p=self.route()
                if p not in ("run","stop"):self.send(404,{"error":"Not found"});return
                if self.headers.get("Origin")!="http://127.0.0.1:"+str(self.server.server_port):self.send(403,{"error":"Invalid origin"});return
                try:
                    data=json.loads(self.rfile.read(int(self.headers.get("Content-Length","0"))) or b"{}")
                    if p=="run":host.start(data.get("values",{}))
                    else:host.stop()
                    self.send(200,host.snapshot())
                except Exception as e:self.send(400,{"error":str(e)})
        self.server=ThreadingHTTPServer(("127.0.0.1",port),Handler);self.server.daemon_threads=True
        self.url=f"http://127.0.0.1:{self.server.server_port}/{self.token}/"
        self.serving=threading.Thread(target=self.server.serve_forever,daemon=True);self.serving.start()
    def snapshot(self):
        with self.lock:return copy_data(self.state)
    def set_page(self,page,graph):
        page=validate_page(page);engine.validate(graph)
        with self.lock:
            if self.state["status"]=="running":raise ValueError("Stop the current UI workflow before editing")
            self.page=page;self.graph=copy_data(graph);self.state={"status":"ready","results":{},"nodes":{},"error":""}
    def emit(self,event):
        if event.get("kind")=="state":
            with self.lock:
                self.state["nodes"][event["node"]]=event["status"]
                if "result" in event:self.state["results"][event["node"]]=event["result"]
                if "error" in event:self.state["error"]=str(event["error"])
    def start(self,values):
        with self.lock:
            if self.state["status"]=="running":raise ValueError("UI workflow already running")
            if not self.graph["nodes"]:raise ValueError("Add DAG nodes before running")
            graph=apply_inputs(self.page,self.graph,values)
            self.cancel.clear();self.state={"status":"running","results":{},"nodes":{},"error":""}
            def work():
                try:
                    if self.callback:status,results,nodes=self.callback(graph,self.emit,self.cancel)
                    else:
                        r=engine.Runner(graph,self.root,self.settings,self.emit);self.runner=r
                        if self.cancel.is_set():r.stop()
                        status=r.run();results=r.results;nodes=r.status
                    with self.lock:self.state.update(status=status,results=results,nodes=nodes)
                except Exception as e:
                    with self.lock:self.state.update(status="failed",error=str(e))
                finally:self.runner=None
            self.thread=threading.Thread(target=work,daemon=True);self.thread.start()
    def stop(self):
        self.cancel.set()
        if self.runner:self.runner.stop()
    def close(self):
        self.stop();self.server.shutdown();self.server.server_close();self.serving.join(timeout=3)
        if self.thread and self.thread.is_alive():self.thread.join(timeout=3)

def export_ui(page,graph,root,destination):
    page=validate_page(page);engine.validate(graph)
    err=binding_errors(page,graph)
    if err:raise ValueError("; ".join(err))
    root=Path(root).resolve();destination=Path(destination).resolve()
    if destination.is_relative_to(root):raise ValueError("Export outside the source project folder")
    destination.parent.mkdir(parents=True,exist_ok=True)
    build='''from ui_blocks import launch_export
if __name__ == "__main__": launch_export()
'''
    requirements="\n".join(graph.get("packages",[]))
    excluded={".git",".venv","venv","node_modules","__pycache__","dist","build","target","runs","output",".aethexflow",".afx_backups"}
    with zipfile.ZipFile(destination,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("build.py",build);z.writestr("workflow.json",json.dumps(graph,ensure_ascii=False,indent=2))
        z.writestr("ui.json",json.dumps(page,ensure_ascii=False,indent=2));z.writestr("index.html",render_page(page,graph,False))
        z.writestr("requirements.txt",requirements);z.write(Path(__file__),"ui_blocks.py");z.write(Path(engine.__file__),"engine.py")
        for directory,dirs,files in os.walk(root):
            dirs[:]=[d for d in dirs if d not in excluded and not (Path(directory)/d).is_symlink()]
            for name in files:
                p=Path(directory)/name
                if p.is_symlink() or name.startswith(".env") or p.suffix.lower() in (".gguf",".pem",".key",".pfx",".pyc") or name in ("studio-settings.json","native-setup.json"):continue
                z.write(p,"project/"+p.relative_to(root).as_posix())
        z.writestr("README.txt","Run python build.py to open the functional local UI. Use --no-browser to print its private URL instead. --install installs declared workflow packages. For GGUF select --model and optionally --llama-cli, or set AFX_GGUF_MODEL / AFX_LLAMA_CLI. The HTML alone is a static preview. Run only trusted project code.")
    return str(destination)
def launch_export():
    import subprocess, webbrowser
    root=Path(__file__).resolve().parent
    cli=argparse.ArgumentParser(description="Run the attached UI and its local DAG")
    cli.add_argument("--no-browser",action="store_true");cli.add_argument("--install",action="store_true")
    cli.add_argument("--model",default=os.environ.get("AFX_GGUF_MODEL",""));cli.add_argument("--llama-cli",default=os.environ.get("AFX_LLAMA_CLI",""));cli.add_argument("--port",type=int,default=0)
    args=cli.parse_args()
    graph=json.loads((root/"workflow.json").read_text(encoding="utf-8"));page=json.loads((root/"ui.json").read_text(encoding="utf-8"))
    if args.install and graph.get("packages"):subprocess.check_call([sys.executable,"-m","pip","install",*graph["packages"]])
    host=UIHost(root/"project",page,graph,{"mode":"cli" if args.llama_cli else "python","model":args.model,"cli":args.llama_cli},port=args.port)
    print(host.url,flush=True)
    if not args.no_browser:webbrowser.open(host.url)
    try:
        while True:time.sleep(.5)
    except KeyboardInterrupt:pass
    finally:host.close()
