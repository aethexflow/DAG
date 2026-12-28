"use strict";
const fs=require("fs"),path=require("path"),crypto=require("crypto");
let parser;try{parser=require("@babel/parser")}catch(e){console.error("JSX source adapter requires @babel/parser. Open AethexFlow Studio.pyw for setup, or run npm install in the Studio source folder.");process.exit(2)}
const input=JSON.parse(fs.readFileSync(0,"utf8"));
const hash=b=>crypto.createHash("sha256").update(b).digest("hex");
const skip=new Set([".git","node_modules","dist","build","target",".next",".venv","vendor","__pycache__"]);
function parse(s,f="x.tsx"){let plugins=["jsx","decorators-legacy"];if(/\.tsx?$/.test(f))plugins.push("typescript");return parser.parse(s,{sourceType:"unambiguous",plugins,errorRecovery:false})}
function walk(o,fn){if(!o||typeof o!=="object")return;if(Array.isArray(o)){o.forEach(x=>walk(x,fn));return}if(typeof o.type==="string")fn(o);for(const k of Object.keys(o))if(!["loc","start","end","extra","comments","tokens","errors"].includes(k))walk(o[k],fn)}
function attr(a){return a.type==="JSXAttribute"&&a.name.type==="JSXIdentifier"?a.name.name:null}
function literal(a){if(!a?.value)return "";if(a.value.type==="StringLiteral")return a.value.value;if(a.value.type==="JSXExpressionContainer"&&a.value.expression.type==="StringLiteral")return a.value.expression.value;return null}
function files(dir){let out=[];for(const d of fs.readdirSync(dir,{withFileTypes:true})){if(d.isSymbolicLink())continue;const p=path.join(dir,d.name);if(d.isDirectory()&&!skip.has(d.name))out=out.concat(files(p));else if(d.isFile()&&/\.(jsx|tsx|js|ts)$/.test(d.name))out.push(p)}return out}
function match(root,info){
 const hits=[];for(const p of files(root)){let buf=fs.readFileSync(p),source=buf.toString("utf8");if(!Buffer.from(source,"utf8").equals(buf))continue;let bom=source.charCodeAt(0)===0xfeff;if(bom)source=source.slice(1);let ast;try{ast=parse(source,p)}catch{continue}
 walk(ast,n=>{if(n.type!=="JSXElement"||n.openingElement.name.type!=="JSXIdentifier")return;const name=n.openingElement.name.name;if(name!==info.tag)return;
 const attrs=n.openingElement.attributes,id=literal(attrs.find(a=>attr(a)==="id")),cls=literal(attrs.find(a=>attr(a)==="className"||attr(a)==="class")),text=n.children.filter(c=>c.type==="JSXText").map(c=>c.value.trim()).filter(Boolean).join(" ");let score=1;
 if(info.idAttr&&id===info.idAttr)score+=10;if(info.className&&cls===info.className)score+=8;if(info.text&&text===info.text.trim())score+=12;
 if(score<2)return;
 hits.push({path:path.relative(root,p).split(path.sep).join("/"),sha256:hash(buf),start:n.start,end:n.end,tag:name,score,line:n.loc.start.line,text:text.slice(0,200),className:cls||"",id:id||""})
 })}return hits.sort((a,b)=>b.score-a.score||a.path.localeCompare(b.path))
}
function edit(q){
 const s=q.source,c=q.candidate,ast=parse(s,c.path);let n=null;walk(ast,x=>{if(x.type==="JSXElement"&&x.start===c.start&&x.end===c.end)n=x});if(!n)throw Error("JSX source moved");
 const open=n.openingElement,attrs=open.attributes,op=q.op,value=q.value;let a,b,v;
 function setAttr(name,repr){if(!/^[A-Za-z_][\w:-]*$/.test(name)||/^on[A-Z]/.test(name))throw Error("Use source editor for event handlers");const old=attrs.find(x=>attr(x)===name);if(old){a=old.start;b=old.end;v=repr===null?"":name+"="+repr}else{if(repr===null){a=b=open.end;v="";return}a=b=open.end-(open.selfClosing?2:1);v=" "+name+"="+repr}}
 if(op==="text"){const children=n.children.filter(x=>!(x.type==="JSXText"&&!x.value.trim()));if(children.length!==1||children[0].type!=="JSXText")throw Error("Choose a static text-only JSX element");a=children[0].start;b=children[0].end;v="{"+JSON.stringify(String(value))+"}"}
 else if(op==="attribute"){let name=value.name==="class"?"className":value.name;setAttr(name,value.value===null?null:"{"+JSON.stringify(String(value.value))+"}")}
 else if(op==="style"){let css;try{const postcss=require("postcss");css=postcss.parse("x{"+String(value)+"}").first.nodes}catch(e){throw Error("PostCSS required or invalid CSS: "+e.message)}
  const obj={};for(const d of css)if(d.type==="decl"){let key=d.prop.startsWith("--")?d.prop:d.prop.replace(/-([a-z])/g,(_,c)=>c.toUpperCase());obj[key]=d.value+(d.important?" !important":"")}
  const old=attrs.find(x=>attr(x)==="style"),expr=old?.value?.type==="JSXExpressionContainer"?s.slice(old.value.expression.start,old.value.expression.end):null;
  const repr=expr?"{{...("+expr+"),..."+JSON.stringify(obj)+"}}":"{"+JSON.stringify(obj)+"}";setAttr("style",repr)}
 else if(op==="remove"){a=n.start;b=n.end;v=""}
 else if(op==="duplicate"){a=b=n.end;v=s.slice(n.start,n.end)}
 else if(op==="insert_after"){a=b=n.end;v=String(value)}
 else throw Error("This visual change requires a source editor for JSX");
 const out=s.slice(0,a)+v+s.slice(b);parse(out,c.path);return {source:out}
}
try{const action=process.argv[2];console.log(JSON.stringify(action==="find"?match(process.argv[3],input):edit(input)))}catch(e){console.error(e.message);process.exit(1)}
