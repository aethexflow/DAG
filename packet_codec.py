"""AethexFlow Text Packet v1: lossless Python codec + paged model transport."""
from __future__ import annotations
import base64, codecs, hashlib, io, json, re, zipfile, math, stat
from pathlib import Path, PurePosixPath
from datetime import datetime, timezone

MAGIC="PACKET aethexflow.packet v1"
KINDS={"file_tree","zip_manifest","blob","table","diff"}
BOMS=[(codecs.BOM_UTF8,"utf-8"),(codecs.BOM_UTF16_LE,"utf-16le"),(codecs.BOM_UTF16_BE,"utf-16be")]
EOLS={"lf":"\n","crlf":"\r\n","cr":"\r","none":""}
def sha(data):return hashlib.sha256(data).hexdigest()
def now():return datetime.now(timezone.utc).isoformat()
def make(kind,columns,rows,meta=None):
    p={"packet":"aethexflow.packet","version":1,"kind":kind,"meta":meta or {},"columns":list(columns),"rows":list(rows),"truncated":False}
    p["total_rows"]=len(p["rows"]);validate(p);return p
def validate(p,wire=False):
    if not isinstance(p,dict) or p.get("packet")!="aethexflow.packet" or p.get("version")!=1 or p.get("kind") not in KINDS:raise ValueError("Invalid packet")
    cols=p.get("columns");rows=p.get("rows");meta=p.get("meta",{})
    if not isinstance(cols,list) or not 1<=len(cols)<=16 or len(set(cols))!=len(cols) or not all(isinstance(c,str) and re.fullmatch("[a-z][a-z0-9_]{0,31}",c) for c in cols):raise ValueError("Invalid packet columns")
    if not isinstance(rows,list) or any(not isinstance(r,list) or len(r)!=len(cols) or any(not isinstance(c,(str,int,float,bool,type(None))) or isinstance(c,float) and not math.isfinite(c) for c in r) for r in rows):raise ValueError("Malformed rows")
    if not isinstance(meta,dict) or any(not isinstance(k,str) or not isinstance(v,(str,int,float,bool)) for k,v in meta.items()):raise ValueError("Invalid packet metadata")
    required={"file_tree":"path","zip_manifest":"entry","blob":"chunk","diff":"change"}.get(p["kind"])
    if required and required not in cols:raise ValueError("Missing column "+required)
    if p["kind"]=="zip_manifest" and not meta.get("archive"):raise ValueError("Missing archive")
    if p["kind"]=="blob" and meta.get("encoding")!="base64":raise ValueError("Invalid blob encoding")
    if p.get("total_rows",len(rows))<len(rows):raise ValueError("Invalid total_rows")
    if wire and len(rows)>5000:raise ValueError("Packet transport page exceeds 5000 rows")
    return p
def encode(p):
    """JSON-escaped typed cells, with legacy packet framing. No whitespace loss."""
    validate(p);meta={**p.get("meta",{}),"wire":"json-cells-v1"}
    head=[MAGIC,"kind: "+p["kind"]]+[k+": "+json.dumps(v,ensure_ascii=False,separators=(",",":")) for k,v in sorted(meta.items())]
    for k in ("total_rows","truncated","sha256"):
        if k in p:head.append("@"+k+": "+json.dumps(p[k],ensure_ascii=False))
    head.extend(["columns: "+" | ".join(p["columns"]),"---"])
    # Rows use JSON arrays so delimiter characters, null and spaces remain exact.
    return "\n".join(head+[json.dumps(r,ensure_ascii=False,separators=(",",":")) for r in p["rows"]])
def decode(s):
    lines=s.split("\n")
    if not lines or lines[0].strip()!=MAGIC:raise ValueError("Not a v1 packet")
    h={};i=1
    while i<len(lines) and lines[i].strip()!="---":
        k,sep,v=lines[i].partition(":")
        if sep:h[k.strip()]=v.lstrip(" ")
        i+=1
    if i==len(lines):raise ValueError("Missing packet separator")
    kind=h.pop("kind");cols=h.pop("columns").split(" | ");typed=h.get("wire")=='"json-cells-v1"'
    extra={};meta={}
    for k,v in h.items():
        if k.startswith("@"):extra[k[1:]]=json.loads(v)
        elif typed:meta[k]=json.loads(v)
        else:meta[k]=v
    meta.pop("wire",None)
    if typed:rows=[json.loads(l) for l in lines[i+1:] if l!=""]
    else:
        # Legacy TS uses untyped cells; retain whitespace instead of calling trim().
        def split(line):
            cells=[];buf=[];j=0
            while j<len(line):
                if line[j]=="\\" and j+1<len(line) and line[j+1] in "\\|":
                    buf.append(line[j+1]);j+=2
                elif line.startswith(" | ",j):cells.append("".join(buf));buf=[];j+=3
                else:buf.append(line[j]);j+=1
            return cells+["".join(buf)]
        rows=[split(l.rstrip("\r")) for l in lines[i+1:] if l]
        for row in rows:
            for j,c in enumerate(cols):
                if c in ("line","chunk","bytes") and re.fullmatch(r"\d+",row[j]):row[j]=int(row[j])
        for k in ("bom","final_newline"):
            if k in meta:meta[k]=meta[k]=="true"
        for k in ("lines","chunks","bytes","entries"):
            if k in meta and str(meta[k]).isdigit():meta[k]=int(meta[k])
    p=make(kind,cols,rows,meta);p.update(extra);return validate(p)
def text_to_packet(name,raw,encoding=None):
    bom=False;prefix=b""
    if encoding is None:
        encoding="utf-8"
        for marker,enc in BOMS:
            if raw.startswith(marker):bom=True;prefix=marker;encoding=enc;break
    else:
        for marker,enc in BOMS:
            if encoding==enc and raw.startswith(marker):bom=True;prefix=marker;break
    body=raw[len(prefix):].decode(encoding,errors="strict")
    if "\x00" in body:raise UnicodeError("NUL-containing content is treated as binary")
    # Preserve each line terminator independently, including mixed EOL and empty file.
    rows=[];pos=0
    for m in re.finditer(r"\r\n|\r|\n",body):
        rows.append([len(rows)+1,body[pos:m.start()],{ "\r\n":"crlf","\r":"cr","\n":"lf"}[m.group()]]);pos=m.end()
    if pos<len(body):rows.append([len(rows)+1,body[pos:],"none"])
    counts={k:sum(1 for r in rows if r[2]==k) for k in ("lf","crlf","cr")}
    preferred=max(counts,key=counts.get) if any(counts.values()) else "lf"
    return make("table",["line","text","eol"],rows,{"name":name,"encoding":encoding,"bom":bom,"eol":preferred,"final_newline":bool(rows and rows[-1][2]!="none"),"lines":len(rows),"source_sha256":sha(raw)})
def complete(p):
    validate(p)
    if p.get("truncated") or p.get("total_rows",len(p["rows"]))!=len(p["rows"]):raise ValueError("Partial packet cannot reconstruct a file")
def packet_to_text(p):
    complete(p)
    if p["kind"]!="table" or not {"line","text"}.issubset(p["columns"]):raise ValueError("Not a text packet")
    a=p["columns"].index("line");b=p["columns"].index("text");rows=sorted(p["rows"],key=lambda r:int(r[a]));meta=p["meta"];enc=meta.get("encoding","utf-8")
    if len({int(r[a]) for r in rows})!=len(rows):raise ValueError("Duplicate line IDs")
    if "eol" in p["columns"]:
        c=p["columns"].index("eol");body="".join(str(r[b] or "")+EOLS[r[c]] for r in rows)
    else:
        sep=EOLS[meta.get("eol","lf")];body=sep.join(str(r[b] or "") for r in rows)
        if meta.get("final_newline") in (True,"true"):body+=sep
    prefix=next((x for x,e in BOMS if e==enc),b"") if meta.get("bom") in (True,"true") else b""
    return prefix+body.encode(enc,errors="strict")
def binary_to_packet(name,raw):
    parts=[raw[i:i+49152] for i in range(0,len(raw),49152)] or [b""]
    return make("blob",["chunk","bytes","sha256","data"],[[i,len(b),sha(b),base64.b64encode(b).decode("ascii")] for i,b in enumerate(parts)],{"name":name,"encoding":"base64","bytes":len(raw),"chunks":len(parts),"sha256":sha(raw)})
def packet_to_binary(p):
    complete(p)
    if p["kind"]!="blob" or p["columns"]!=["chunk","bytes","sha256","data"]:raise ValueError("Not a blob")
    chunks=[]
    for i,r in enumerate(sorted(p["rows"],key=lambda r:int(r[0]))):
        b=base64.b64decode(r[3],validate=True)
        if int(r[0])!=i or int(r[1])!=len(b) or sha(b)!=r[2]:raise ValueError("Chunk checksum/index failed")
        chunks.append(b)
    out=b"".join(chunks);m=p["meta"]
    if int(m["chunks"])!=len(chunks) or int(m["bytes"])!=len(out) or sha(out)!=m["sha256"]:raise ValueError("Whole-file checksum failed")
    return out
def classify(name,raw):
    # Extension alone is not enough: use strict decoding. UTF-16 with BOM is supported.
    try:
        p=text_to_packet(name,raw)
        if any(ord(c)<32 and c not in "\t\r\n\f" for r in p["rows"] for c in r[1]):return binary_to_packet(name,raw)
        return p
    except (UnicodeError,LookupError):return binary_to_packet(name,raw)
def restore(p):return packet_to_binary(p) if p["kind"]=="blob" else packet_to_text(p)
def apply_edits(p,edits):
    """Original-line addressing, with optional insert_before/insert_after operations."""
    complete(p)
    if p["kind"]!="table" or p["columns"]!=["line","text","eol"]:raise ValueError("Editable text packet required")
    rows=p["rows"];maxline=len(rows);before={};after={};replacements={};append=[]
    for e in edits:
        i=e.get("line");op=e.get("op","replace");v=e.get("text")
        if not isinstance(i,int) or isinstance(i,bool) or i<1 or (v is not None and not isinstance(v,str)):raise ValueError("Invalid row edit")
        if v is not None and ("\n" in v or "\r" in v):raise ValueError("Each edit must contain one logical line; use separate insertions.")
        if op=="insert_before" and i<=maxline and v is not None:before.setdefault(i,[]).append(v)
        elif op=="insert_after" and i<=maxline and v is not None:after.setdefault(i,[]).append(v)
        elif op in ("replace","delete") and i<=maxline:
            if i in replacements:raise ValueError("Duplicate replacement")
            replacements[i]=None if op=="delete" else v
        elif op in ("append","replace") and i>maxline and v is not None:append.append((i,v))
        else:raise ValueError("Invalid edit address or operation")
    preferred=p["meta"]["eol"];out=[]
    for i,t,eol in rows:
        out.extend([[0,x,preferred] for x in before.get(i,[])])
        if i not in replacements or replacements[i] is not None:out.append([0,replacements.get(i,t),eol])
        out.extend([[0,x,preferred] for x in after.get(i,[])])
    out.extend([[0,x,preferred] for _,x in sorted(append)])
    final=p["meta"].get("final_newline",False)
    for j,row in enumerate(out):
        row[0]=j+1
        if j<len(out)-1 and row[2]=="none":row[2]=preferred
    if out:
        if not final:out[-1][2]="none"
        elif out[-1][2]=="none":out[-1][2]=preferred
    meta={**p["meta"],"lines":len(out)};meta.pop("source_sha256",None)
    return make("table",p["columns"],out,meta)
def page(p,start=0,count=200,max_bytes=64*1024):
    validate(p);rows=p["rows"];start=max(0,int(start));count=max(1,min(5000,int(count)));out={**p,"rows":[],"total_rows":len(rows),"truncated":True,"meta":{**p.get("meta",{}),"offset":start}}
    for r in rows[start:start+count]:
        candidate={**out,"rows":out["rows"]+[r]}
        if len(encode(candidate).encode("utf-8"))>max_bytes:
            if not out["rows"]:out["meta"]["oversize_row"]=start+1
            break
        out["rows"].append(r)
    out["meta"]["next_offset"]=start+len(out["rows"])
    out["truncated"]=start>0 or len(out["rows"])<len(rows)
    return out
def zip_name(name):
    p=PurePosixPath(name)
    if not name or "\\" in name or p.is_absolute() or ".." in p.parts or ":" in name or "\x00" in name:raise ValueError("Unsafe archive path: "+name)
    return p.as_posix()
def zip_to_packets(name,raw):
    entries={};rows=[]
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for info in z.infolist():
            n=zip_name(info.filename)
            if n in entries:raise ValueError("Duplicate archive entry")
            if stat.S_ISLNK(info.external_attr>>16):raise ValueError("Archive symlinks unsupported")
            if info.is_dir():rows.append([info.filename,0,"dir",""]);continue
            data=z.read(info);entries[n]=classify(n,data);rows.append([n,len(data),"text" if entries[n]["kind"]=="table" else "binary",sha(data)])
    return make("zip_manifest",["entry","bytes","type","sha256"],rows,{"archive":name,"generated_at":now()}),entries
def packets_to_zip(manifest,entries):
    complete(manifest);buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,"w",zipfile.ZIP_DEFLATED) as z:
        for row in manifest["rows"]:
            n=zip_name(row[0])
            if row[2]=="dir":z.writestr(n.rstrip("/")+"/",b"");continue
            if n not in entries:raise ValueError("Missing ZIP entry "+n)
            z.writestr(n,restore(entries[n]))
    return buffer.getvalue()
