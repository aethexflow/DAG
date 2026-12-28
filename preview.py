"""Isolated live preview origin and source-preserving edit operations."""
from __future__ import annotations
from html.parser import HTMLParser
from pathlib import Path
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
import html,re,urllib.parse,urllib.request,urllib.error,mimetypes,json,threading,subprocess,sys,os,secrets,time,hashlib,shutil
from forge_core import path_in,files_in,Project,sha
from packet_codec import text_to_packet
BASE=Path(__file__).resolve().parent
VOID=set("area base br col embed hr img input link meta param source track wbr".split())
SKIP_TAGS={"html","head","body","script","style","meta","link","title","base","noscript"}
ATTR_RE=re.compile(r"""([^\s=/>]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?""")
class Markup(HTMLParser):
    def __init__(self,source):
        super().__init__(convert_charrefs=False);self.source=source;self.lines=[0]
        for m in re.finditer("\n",source):self.lines.append(m.end())
        self.nodes=[];self.stack=[];self.feed(source);self.close()
    def pos(self):
        a,b=self.getpos();return self.lines[a-1]+b
    def handle_starttag(self,tag,attrs):
        start=self.pos();raw=self.get_starttag_text();end=start+len(raw)
        n={"tag":tag,"attrs":dict(attrs),"start":start,"open_end":end,"end":end,"close_start":end,"parent":self.stack[-1] if self.stack else None}
        self.nodes.append(n);idx=len(self.nodes)-1
        if tag not in VOID:self.stack.append(idx)
    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if self.stack and self.stack[-1]==len(self.nodes)-1:self.stack.pop()
    def handle_endtag(self,tag):
        start=self.pos();m=re.match(r"</[^>]+>",self.source[start:]);end=start+len(m.group()) if m else start
        for i in range(len(self.stack)-1,-1,-1):
            idx=self.stack[i]
            if self.nodes[idx]["tag"]==tag:
                self.nodes[idx]["close_start"]=start;self.nodes[idx]["end"]=end;del self.stack[i:];break
def load_text(path):
    raw=path.read_bytes();p=text_to_packet(path.name,raw);meta=p["meta"]
    prefix=b""
    if meta["bom"]:
        import codecs
        prefix={"utf-8":codecs.BOM_UTF8,"utf-16le":codecs.BOM_UTF16_LE,"utf-16be":codecs.BOM_UTF16_BE}[meta["encoding"]]
    return raw,raw[len(prefix):].decode(meta["encoding"]),prefix,meta["encoding"]
def ref_for(rel,n):return hashlib.sha256((rel+":"+str(n["start"])).encode()).hexdigest()[:20]
def replace_attr(tag,key,value):
    if not re.fullmatch(r"[A-Za-z_:][A-Za-z0-9_.:-]*",key):raise ValueError("Invalid attribute")
    head=re.match(r"<\s*[^\s/>]+",tag);base=head.end()
    for m in ATTR_RE.finditer(tag,base):
        if m.group(1).lower()==key.lower():
            if value is None:return tag[:m.start()]+tag[m.end():]
            return tag[:m.start()]+key+'="'+html.escape(str(value),quote=True)+'"'+tag[m.end():]
    if value is None:return tag
    end=len(tag)-2 if tag.endswith("/>") else len(tag)-1
    return tag[:end]+" "+key+'="'+html.escape(str(value),quote=True)+'"'+tag[end:]
def static_edit(project,rel,ref,op,value,expected=None):
    p=path_in(project.root,rel);raw,src,prefix,enc=load_text(p)
    if expected and sha(raw)!=expected:raise ValueError("Source changed; refresh the preview")
    nodes=Markup(src).nodes;n=next((n for n in nodes if ref_for(rel,n)==ref),None)
    if not n or n["tag"] in SKIP_TAGS:raise ValueError("Element cannot be mapped to source")
    start,end=n["start"],n["end"];oe,cs=n["open_end"],n["close_start"]
    if op=="text":
        if n["tag"] in VOID or cs<oe or re.search(r"<[^>]+>|\{\{|\{%|<%|\{[^}]*\}",src[oe:cs]):raise ValueError("Select a text-only element or edit its code")
        result=src[:oe]+html.escape(str(value),quote=False)+src[cs:]
    elif op=="style":
        if not isinstance(value,str):raise ValueError("Style must be CSS text")
        if any(k in n["attrs"] for k in (":style","v-bind:style","style:")):raise ValueError("Dynamic style expression: use code editor")
        tag=replace_attr(src[start:oe],"style",value);result=src[:start]+tag+src[oe:]
    elif op=="attribute":
        key=value["name"];val=value.get("value")
        if key.lower().startswith("on"):raise ValueError("Use the source editor for event-handler code")
        result=src[:start]+replace_attr(src[start:oe],key,val)+src[oe:]
    elif op=="duplicate":result=src[:end]+src[start:end]+src[end:]
    elif op=="remove":result=src[:start]+src[end:]
    elif op=="insert_after":
        fragment=str(value)
        Markup(fragment);result=src[:end]+fragment+src[end:]
    elif op=="move_before":
        other=next((x for x in nodes if ref_for(rel,x)==value),None)
        if not other or other["parent"]!=n["parent"] or not (other["end"]<=start or end<=other["start"]):raise ValueError("Only non-overlapping sibling elements can be reordered")
        removed=src[:start]+src[end:];dest=other["start"]-(end-start if other["start"]>start else 0);result=removed[:dest]+src[start:end]+removed[dest:]
    else:raise ValueError("Unsupported visual operation")
    if project.job is None:project.new_job("Visual edit")
    return project.change(rel,prefix+result.encode(enc),sha(raw))
def source_candidates(project,info):
    hits=[]
    # Source-map literal template nodes for HTML, Vue, Svelte, Astro and server templates.
    for p in files_in(project.root):
        if p.suffix.lower() not in (".html",".htm",".vue",".svelte",".astro",".jinja",".jinja2",".twig"):continue
        try:
            raw,src,_,_=load_text(p);nodes=Markup(src).nodes
        except (UnicodeError,OSError):continue
        rel=p.relative_to(project.root).as_posix()
        for n in nodes:
            if n["tag"]!=info.get("tag") or n["tag"] in SKIP_TAGS:continue
            text=html.unescape(src[n["open_end"]:n["close_start"]]).strip();attrs=n["attrs"];score=0
            if info.get("idAttr") and attrs.get("id")==info["idAttr"]:score+=10
            if info.get("className") and attrs.get("class")==info["className"]:score+=8
            if info.get("text") and text==info["text"].strip():score+=12
            if score:hits.append({"adapter":"markup","path":rel,"sha256":sha(raw),"ref":ref_for(rel,n),"score":score,"line":src.count("\n",0,n["start"])+1,"text":text[:200],"tag":n["tag"]})
    node=shutil.which("node");script=BASE/"source_adapter.cjs"
    if node and script.is_file() and (BASE/"node_modules/@babel/parser").is_dir():
        r=subprocess.run([node,str(script),"find",str(project.root)],input=json.dumps(info),text=True,encoding="utf-8",capture_output=True,cwd=BASE)
        if r.returncode:raise RuntimeError(r.stderr.strip() or "Source adapter could not run")
        hits.extend(json.loads(r.stdout))
    return sorted(hits,key=lambda x:-x["score"])
def dynamic_edit(project,candidate,op,value):
    if candidate.get("adapter")=="markup":return static_edit(project,candidate["path"],candidate["ref"],op,value,candidate["sha256"])
    rel=candidate["path"];p=path_in(project.root,rel);raw,src,prefix,enc=load_text(p)
    if sha(raw)!=candidate["sha256"]:raise ValueError("Source changed; inspect again")
    node=shutil.which("node")
    if not node:raise ValueError("Node runtime is required for JSX editing")
    q={"source":src,"candidate":candidate,"op":op,"value":value}
    r=subprocess.run([node,str(BASE/"source_adapter.cjs"),"edit"],input=json.dumps(q),text=True,encoding="utf-8",capture_output=True,cwd=BASE)
    if r.returncode:raise ValueError(r.stderr.strip())
    new=json.loads(r.stdout)["source"]
    return project.change(rel,prefix+new.encode(enc),sha(raw))
INSPECTOR=BASE/"inspector.js"
def instrument(src,rel,session,static=True,source_hash=None):
    if static:
        pieces=[]
        for n in Markup(src).nodes:
            if n["tag"] in SKIP_TAGS:continue
            if "data-afx-ref" in n["attrs"]:continue
            s=src[n["start"]:n["open_end"]]
            end=n["open_end"]-(2 if s.endswith("/>") else 1)
            pieces.append((end,' data-afx-ref="'+ref_for(rel,n)+'"'))
        for pos,val in reversed(pieces):src=src[:pos]+val+src[pos:]
    injected="<script>window.__AFX_PREVIEW="+json.dumps({"id":session,"file":rel,"static":static,"sha256":source_hash})+";</script><script src='/__afx_inspector.js'></script>"
    m=re.search(r"</body\s*>",src,re.I)
    return src[:m.start()]+injected+src[m.start():] if m else src+injected
class Preview:
    def __init__(self,project,kind="static",entry=None,url=None):
        self.project=project;self.kind=kind;self.entry=entry or "index.html";self.url=url;self.id=secrets.token_urlsafe(18);self.server=None
        if kind=="static":
            if not path_in(project.root,self.entry).is_file():raise ValueError("HTML entry not found")
        else:
            u=urllib.parse.urlparse(url)
            if u.scheme!="http" or u.hostname not in ("127.0.0.1","localhost","::1") or not u.port:raise ValueError("Use a local development server URL")
            self.proxy_origin=f"http://127.0.0.1:{u.port}";self.entry=u.path.lstrip("/") or ""
            try:
                with urllib.request.urlopen(self.proxy_origin+"/"+self.entry,timeout=2) as probe:
                    if probe.status>=400:raise ValueError("Preview server not ready")
            except Exception as e:raise ValueError("Local dev server not ready: "+str(e))
        outer=self
        class H(BaseHTTPRequestHandler):
            def log_message(self,*a):pass
            def send(self,b,mime,status=200):
                self.send_response(status);self.send_header("Content-Type",mime);self.send_header("Content-Length",str(len(b)));self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff");self.end_headers();self.wfile.write(b)
            def do_GET(self):
                parsed=urllib.parse.urlsplit(self.path);path=urllib.parse.unquote(parsed.path)
                if path=="/__afx_inspector.js":self.send(INSPECTOR.read_bytes(),"application/javascript");return
                try:
                    if outer.kind=="static":
                        rel=path.lstrip("/") or outer.entry
                        if any(seg.startswith(".") for seg in Path(rel).parts) or Path(rel).suffix.lower() in (".pem",".key",".env",".sqlite",".db"):raise ValueError("Private path")
                        p=path_in(outer.project.root,rel)
                        if p.is_dir():p=p/"index.html";rel=p.relative_to(outer.project.root).as_posix()
                        if not p.is_file():raise FileNotFoundError(rel)
                        mime=mimetypes.guess_type(p)[0] or "application/octet-stream";b=p.read_bytes()
                        if p.suffix.lower() in (".html",".htm"):
                            raw,src,_,_=load_text(p);b=instrument(src,rel,outer.id,True,sha(raw)).encode();mime="text/html; charset=utf-8"
                        self.send(b,mime)
                    else:
                        # Proxy only the configured local origin, not arbitrary destinations.
                        target=outer.proxy_origin+parsed.path+("?"+parsed.query if parsed.query else "")
                        req=urllib.request.Request(target,headers={"Accept":self.headers.get("Accept","*/*"),"Accept-Encoding":"identity","User-Agent":"AethexFlow Preview"})
                        with urllib.request.urlopen(req,timeout=15) as res:
                            if urllib.parse.urlparse(res.geturl()).hostname not in ("127.0.0.1","localhost","::1"):raise ValueError("Non-local proxy redirect")
                            b=res.read();mime=res.headers.get("Content-Type","application/octet-stream")
                            if "text/html" in mime:b=instrument(b.decode("utf-8","replace"),"",outer.id,False).encode();mime="text/html; charset=utf-8"
                            self.send(b,mime,res.status)
                except urllib.error.HTTPError as e:self.send(str(e).encode(),"text/plain",e.code)
                except Exception as e:self.send(str(e).encode(),"text/plain; charset=utf-8",404)
            def do_POST(self):
                if outer.kind!="proxy":self.send(b"Static preview is read-only for HTTP requests","text/plain",405);return
                parsed=urllib.parse.urlsplit(self.path);target=outer.proxy_origin+parsed.path+("?"+parsed.query if parsed.query else "")
                try:
                    data=self.rfile.read(int(self.headers.get("Content-Length","0")))
                    req=urllib.request.Request(target,data=data,headers={"Content-Type":self.headers.get("Content-Type","application/json")},method="POST")
                    with urllib.request.urlopen(req,timeout=30) as res:self.send(res.read(),res.headers.get("Content-Type","application/octet-stream"),res.status)
                except Exception as e:self.send(str(e).encode(),"text/plain",502)
        self.server=ThreadingHTTPServer(("127.0.0.1",0),H);threading.Thread(target=self.server.serve_forever,daemon=True).start()
    def info(self):return {"id":self.id,"url":f"http://127.0.0.1:{self.server.server_port}/"+urllib.parse.quote(self.entry,safe="/"),"kind":self.kind,"entry":self.entry}
    def close(self):
        if self.server:self.server.shutdown();self.server.server_close();self.server=None
