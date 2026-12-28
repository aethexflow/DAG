"""Managed workspace paths, safe project imports and deterministic command intent."""
from __future__ import annotations
import os,re,shutil,tempfile,uuid
from pathlib import Path
from forge_core import HOME,SKIP,files_in,import_zip,path_in,hash_file,json_load
FOLDERS=("assets","files","modules","resources","output","workflows")
PROJECT_MARKERS={"package.json","pyproject.toml","requirements.txt","requirements-desktop.txt","setup.py","main.py","app.py","index.html","Cargo.toml","go.mod","CMakeLists.txt","build.gradle","pom.xml"}
def home_paths():
    settings=json_load(HOME/"studio-settings.json",{});root=Path(settings.get("workspace_root") or HOME/"workspace").expanduser().resolve()
    paths={"workspace":root,"projects":root/"Projects","downloads":root/"Downloads","exports":root/"Exports","models":HOME/"models","logs":HOME/"logs"}
    for p in paths.values():p.mkdir(parents=True,exist_ok=True)
    return {k:str(v.resolve()) for k,v in paths.items()}

def safe_name(name):
    name=re.sub(r'[<>:"/\\|?*\x00-\x1f]',"_",str(name)).strip(" .")
    if not name or name in (".",".."):name="Untitled"
    if re.match(r'^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)',name,re.I):name="_"+name
    return name

def unique(parent,name):
    parent=Path(parent);parent.mkdir(parents=True,exist_ok=True)
    candidate=parent/safe_name(name);i=2
    while candidate.exists():candidate=parent/(safe_name(name)+"-"+str(i));i+=1
    return candidate
def standard_dirs(root):
    for name in FOLDERS:
        p=Path(root)/name
        if not p.exists():p.mkdir()
def make_project(name):
    root=unique(home_paths()["projects"],name);root.mkdir();standard_dirs(root);return root
def directory_rows(root):
    root=Path(root);rows=[]
    for cur,dirs,_ in os.walk(root,followlinks=False):
        cur=Path(cur);dirs[:]=sorted(n for n in dirs if n not in SKIP and not (cur/n).is_symlink())
        for n in dirs:rows.append({"path":(cur/n).relative_to(root).as_posix(),"bytes":0,"type":"dir"})
    return rows
def vacant(root,ignore=()):
    ignored={Path(x).resolve() for x in ignore}
    return all(p.resolve() in ignored for p in files_in(root))
def extracted_root(stage):
    # Standard project ZIPs usually have a single enclosing project folder.
    p=Path(stage)
    while True:
        items=[x for x in p.iterdir() if x.name not in ("__MACOSX",".DS_Store")]
        if len(items)==1 and items[0].is_dir() and items[0].name not in ("src","assets","files","resources","modules","output","workflows","tests"):p=items[0]
        else:return p
def unpack(archive,destination=None):
    archive=Path(archive).expanduser().resolve()
    if not archive.is_file():raise ValueError("ZIP archive not found")
    dest=Path(destination).expanduser().resolve() if destination else unique(home_paths()["projects"],archive.stem)
    if dest.exists() and not dest.is_dir():raise ValueError("Destination is not a folder")
    if dest.exists() and any(dest.iterdir()):raise ValueError("Destination is not empty")
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".afx-import-",dir=dest.parent) as raw:
        stage=Path(raw)/"source";import_zip(archive,stage);src=extracted_root(stage)
        if not any(src.iterdir()):raise ValueError("Archive is empty")
        # All validation and extraction occurs before source becomes visible.
        if dest.exists():dest.rmdir()
        os.replace(src,dest)
    standard_dirs(dest)
    return dest
def merge_archive(archive,root):
    """Repair legacy ZIP-only project without changing its registered project ID.
    Stage safely, then move only non-colliding paths. Retain original archive.
    """
    root=Path(root).resolve();archive=Path(archive).resolve()
    with tempfile.TemporaryDirectory(prefix=".afx-restore-",dir=root.parent) as raw:
        stage=Path(raw)/"source";import_zip(archive,stage);src=extracted_root(stage)
        entries=list(src.iterdir())
        if not entries:raise ValueError("Archive is empty")
        moves=[]
        def plan(entry,target):
            if target.is_symlink():raise ValueError("Import collides with link: "+str(target))
            if target.exists():
                if entry.is_dir() and target.is_dir():
                    for child in entry.iterdir():plan(child,target/child.name)
                else:raise ValueError("Import would overwrite "+str(target.relative_to(root)))
            else:moves.append((entry,target))
        for entry in entries:plan(entry,root/entry.name)
        completed=[]
        try:
            for source,target in moves:
                os.replace(source,target);completed.append((source,target))
        except BaseException:
            for source,target in reversed(completed):os.replace(target,source)
            raise
    standard_dirs(root)
    return root
def repair_legacy(root):
    root=Path(root);items=list(files_in(root))
    archives=[p for p in items if p.suffix.lower()==".zip"]
    if len(items)==1 and len(archives)==1 and archives[0].parent==root/"files":
        merge_archive(archives[0],root);return archives[0].name
    return None
def destination_for(root,source):
    source=Path(source);suffix=source.suffix.lower()
    if suffix in {".py",".pyw",".js",".jsx",".ts",".tsx",".html",".htm",".css",".json",".toml",".yaml",".yml",".md",".txt",".ini",".cfg",".xml",".sql",".sh",".bat",".cmd",".ps1",".c",".cpp",".h",".rs",".go",".java",".kt",".cs"}:
        parent=Path(root)
    elif suffix in {".png",".jpg",".jpeg",".webp",".svg",".gif",".mp4",".wav",".mp3",".ogg",".ico",".ttf",".woff",".woff2"}:parent=Path(root)/"assets"
    else:parent=Path(root)/"files"
    candidate=parent/source.name
    if candidate.exists() and candidate.is_file() and hash_file(candidate)==hash_file(source):return candidate.relative_to(root).as_posix(),True
    if candidate.exists():candidate=unique(parent,source.stem).with_suffix(source.suffix)
    i=2
    while candidate.exists():candidate=parent/(source.stem+"-"+str(i)+source.suffix);i+=1
    return candidate.relative_to(root).as_posix(),False
def clean_command(text):
    return re.sub(r"[^\w\s\u0600-\u06ff]"," ",text.casefold()).strip()
def intent(text):
    t=clean_command(text);t=" ".join(t.split());t=re.sub(r"\b(?:envoirment|enviroment|environement|envirment|envirnoment)\b","environment",t)
    if re.fullmatch(r"(?:please |ok |okay |can you |kindly |now )*(?:set\s*up|setup|prepare|configure|initialize|initialise|install) (?:the |this |my |project |local |development |all )*(?:environment|env|dependencies|requirements|project|addons)(?: first| now| automatically| please)*",t) or re.fullmatch(r"(?:environment|env|dependencies|requirements|project) (?:setup|set up|taiyar|tyar|install|configure) (?:karo|kr do|krdo|kar do|kro|karna|karen)",t) or ("سیٹ" in t and ("انوائرنمنٹ" in t or "اینوارنمنٹ" in t or "انورمنٹ" in t or "ماحول" in t or "پروجیکٹ" in t)):return "setup"
    if re.fullmatch(r"(?:please )?(?:run |start |execute )?(?:the )?(?:workflow|dag)(?: now)?",t) or t in ("ورک فلو چلاؤ","ورک فلو چلائیں","dag chalao","workflow chalao"):return "workflow_run"
    if t in ("build","build project","build the project","build and verify","build verify","test project","verify project","پروجیکٹ بلڈ کرو"):return "build"
    if t in ("refresh","refresh files","refresh project","scan project","rescan project","پروجیکٹ سکین کرو"):return "refresh"
    if t in ("stop","stop task","stop job","cancel task","روک دو","بند کرو"):return "stop"
    if t in ("pause","pause task","pause job","روکیں"):return "pause"
    if t in ("resume","resume task","continue task","دوبارہ چلاؤ"):return "resume"
    if t in ("open workflow","show workflow","open dag","show dag","ورک فلو کھولو"):return "tab_workflow"
    if t in ("open visual editor","show visual editor","visual editor","ویژول ایڈیٹر کھولو"):return "tab_visual"
    if t in ("open ui attacher","show ui attacher","ui attacher"):return "tab_attacher"
    if t in ("open settings","show settings","local ai settings","settings","سیٹنگ کھولو"):return "settings"
    if t in ("open project","open folder","پروجیکٹ کھولو"):return "open"
    if t in ("import zip","import project","zip import","زپ امپورٹ کرو"):return "import"
    if t in ("preview","show preview","open preview","preview project"):return "preview"
    if t in ("show files","open files","project files","فائلیں دکھاؤ"):return "files"
    return None
def needs_agent(text):
    """Auto mode: purely conversational requests use chat; changes/actions use tools."""
    t=clean_command(text)
    if re.fullmatch(r"(hi|hello|hey|salam|assalamualaikum|assalam o alaikum|سلام|اسلام علیکم|thanks|thank you|شکریہ|good morning|good evening)( there)?",t):return False
    if re.match(r"^(what is|what are|who is|why is|explain|tell me about|define|how does|کیا ہے|کیا ہیں|سمجھاؤ)\b",t):return False
    return True
