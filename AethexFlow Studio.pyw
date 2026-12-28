"""Direct Windows desktop launcher. No command prompt, no old web GUI."""
from __future__ import annotations
import os,sys,subprocess,threading,queue,json,shutil,importlib.util,traceback
from pathlib import Path
BASE=Path(__file__).resolve().parent
STATE=Path(os.environ.get("AFX_FORGE_HOME",str(Path.home()/".aethexflow_forge")));STATE.mkdir(parents=True,exist_ok=True)
CFG=STATE/"studio-settings.json";LOG=STATE/"native-launch.log";SETUP=STATE/"native-setup.json"
def read_config():
    try:return json.loads(CFG.read_text(encoding="utf-8"))
    except Exception:return {}
def selected_python():
    value=read_config().get("python")
    return value if value and Path(value).is_file() else sys.executable
def console_python(exe):
    p=Path(exe)
    if os.name=="nt" and p.name.lower()=="pythonw.exe" and p.with_name("python.exe").is_file():return str(p.with_name("python.exe"))
    return str(p)
def window_python(exe):
    p=Path(exe)
    if os.name=="nt" and p.name.lower()=="python.exe" and p.with_name("pythonw.exe").is_file():return str(p.with_name("pythonw.exe"))
    return str(p)
def can_import(exe,module):
    try:return subprocess.run([console_python(exe),"-c","import "+module],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),timeout=20).returncode==0
    except Exception:return False
def launch(exe):
    with LOG.open("a",encoding="utf-8") as dest:
        return subprocess.Popen([window_python(exe),str(BASE/"native_app.py")],cwd=BASE,stdout=dest,stderr=dest,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
def deps_missing():
    return not all((BASE/"node_modules"/x).is_file() for x in ("@babel/parser/package.json","postcss/package.json"))
def npm_args():
    npm=shutil.which("npm")
    if not npm:return None
    args=[npm,"ci" if (BASE/"package-lock.json").is_file() else "install","--no-audit","--no-fund"]
    if os.name=="nt" and npm.lower().endswith((".cmd",".bat")):args=[os.environ.get("COMSPEC","cmd.exe"),"/d","/s","/c",subprocess.list2cmdline(args)]
    return args
def main():
    exe=selected_python()
    if can_import(exe,"PySide6.QtWebEngineWidgets") and (SETUP.is_file() or not deps_missing() or not read_config().get("online",True)):
        launch(exe);return
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    root=tk.Tk();root.title("AethexFlow Studio · First-time setup");root.geometry("790x545");root.minsize(650,460);root.configure(bg="#111b29")
    style=ttk.Style(root);style.theme_use("clam");style.configure(".",background="#1a293a",foreground="#e8f1fa",fieldbackground="#122030",font=("Segoe UI",10));style.configure("TButton",background="#2d4358",foreground="#e8f1fa",padding=9);style.configure("TEntry",padding=7);style.configure("TFrame",background="#111b29");style.configure("TLabel",background="#111b29")
    frame=ttk.Frame(root,padding=24);frame.pack(fill="both",expand=True)
    ttk.Label(frame,text="AethexFlow Studio",font=("Segoe UI",22,"bold")).pack(anchor="w");ttk.Label(frame,text="Native desktop setup · required components are prepared once.",foreground="#a7bed0").pack(anchor="w",pady=(6,14))
    ttk.Label(frame,text="Python executable").pack(anchor="w");row=ttk.Frame(frame);row.pack(fill="x",pady=(4,12));var=tk.StringVar(value=exe);ttk.Entry(row,textvariable=var).pack(side="left",fill="x",expand=True)
    def browse():
        p=filedialog.askopenfilename(title="Select Python executable")
        if p:var.set(p)
    ttk.Button(row,text="Browse",command=browse).pack(side="left",padx=6)
    status=ttk.Label(frame,text="Checking locally installed components…",foreground="#78e3c1");status.pack(anchor="w")
    log=tk.Text(frame,height=13,background="#0c1622",foreground="#c0d0e0",font=("Consolas",10),relief="flat",padx=10,pady=8);log.pack(fill="both",expand=True,pady=9);log.config(state="disabled")
    progress=ttk.Progressbar(frame,mode="indeterminate");progress.pack(fill="x",pady=7)
    controls=ttk.Frame(frame);controls.pack(fill="x",pady=(5,0))
    events=queue.Queue();state={"busy":False,"qt":False,"cancel":False,"proc":None}
    def append(line):
        log.config(state="normal");log.insert("end",str(line)+"\n");log.see("end");log.config(state="disabled")
        with LOG.open("a",encoding="utf-8") as f:f.write(str(line)+"\n")
    def execute(argv):
        events.put(("line","Preparing: "+subprocess.list2cmdline(argv)))
        p=subprocess.Popen(argv,cwd=BASE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding="utf-8",errors="replace",creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0));state["proc"]=p
        try:
            for line in p.stdout:
                events.put(("line",line.rstrip()))
                if state["cancel"]:p.terminate();break
            return p.wait()==0
        finally:state["proc"]=None
    def work(py):
        try:
            if not Path(py).is_file():raise ValueError("Select an existing Python executable.")
            check=subprocess.run([console_python(py),"-c","import sys;raise SystemExit(0 if sys.version_info >= (3,10) else 1)"],creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            if check.returncode:raise ValueError("Python 3.10+ is required.")
            qt=can_import(py,"PySide6.QtWebEngineWidgets")
            if not qt:qt=execute([console_python(py),"-m","pip","install","PySide6>=6.8,<7"]) and can_import(py,"PySide6.QtWebEngineWidgets")
            state["qt"]=qt
            if not qt:raise RuntimeError("Native Qt components could not be installed. Check the setup log and retry. The old web interface will not be opened.")
            if deps_missing() and read_config().get("online",True):
                args=npm_args()
                if args:
                    if not execute(args):events.put(("line","Optional JSX adapter installation failed. Static visual editor, native DAG and local AI remain available."))
                else:events.put(("line","Node.js/npm not found. Install Node.js to enable source-aware JSX editing."))
            settings=read_config();settings["python"]=console_python(py);CFG.write_text(json.dumps(settings,indent=2),encoding="utf-8");SETUP.write_text(json.dumps({"native_ready":True,"jsx_adapter_ready":not deps_missing()},indent=2),encoding="utf-8");events.put(("ready",py))
        except Exception as e:events.put(("error",str(e)))
    def start():
        if state["busy"]:return
        state["busy"]=True;state["cancel"]=False;retry.config(state="disabled");progress.start(12);status.config(text="Preparing native desktop components…");threading.Thread(target=work,args=(var.get(),),daemon=True).start()
    def open_native():
        if not can_import(var.get(),"PySide6.QtWebEngineWidgets"):messagebox.showerror("Native dependencies","Native Qt components are missing. Retry setup.",parent=root);return
        launch(var.get());root.destroy()
    def cancel():
        state["cancel"]=True
        p=state["proc"]
        if p and p.poll() is None:p.terminate()
        root.destroy()
    retry=ttk.Button(controls,text="Retry setup",command=start);retry.pack(side="right");ttk.Button(controls,text="Launch native app",command=open_native).pack(side="right",padx=6);ttk.Button(controls,text="Cancel",command=cancel).pack(side="left")
    def poll():
        try:
            while True:
                kind,value=events.get_nowait()
                if kind=="line":append(value)
                elif kind=="error":state["busy"]=False;progress.stop();retry.config(state="normal");status.config(text="Setup requires attention");append(value)
                elif kind=="ready":
                    state["busy"]=False;progress.stop();status.config(text="Opening native workspace…");append("Native studio ready.");launch(value);root.destroy();return
        except queue.Empty:pass
        root.after(100,poll)
    root.protocol("WM_DELETE_WINDOW",cancel);root.after(100,poll);root.after(300,start);root.mainloop()
if __name__=="__main__":
    try:main()
    except Exception:
        with LOG.open("a",encoding="utf-8") as f:f.write(traceback.format_exc()+"\n")
        try:
            import tkinter as tk
            from tkinter import messagebox
            r=tk.Tk();r.withdraw();messagebox.showerror("AethexFlow Studio","Startup failed. See "+str(LOG),parent=r);r.destroy()
        except Exception:pass
