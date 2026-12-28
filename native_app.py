"""AethexFlow Studio: one native Qt workspace, direct Python backend."""
from __future__ import annotations
import os,sys,json,traceback,threading,re,uuid,math,time
from pathlib import Path
from PySide6.QtCore import Qt,QTimer,Signal,QObject,QPointF,QRectF,QUrl
from PySide6.QtGui import QAction,QBrush,QColor,QFont,QPen,QPainter,QPainterPath,QSyntaxHighlighter,QTextCharFormat,QTextCursor
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QSplitter,QLabel,QPushButton,QToolButton,QComboBox,QLineEdit,QPlainTextEdit,QTextBrowser,QTreeWidget,QTreeWidgetItem,QListWidget,QListWidgetItem,QTabWidget,QStackedWidget,QFormLayout,QScrollArea,QFileDialog,QMessageBox,QInputDialog,QDialog,QDialogButtonBox,QTableWidget,QTableWidgetItem,QHeaderView,QCheckBox,QGraphicsView,QGraphicsScene,QGraphicsItem,QGraphicsRectItem,QGraphicsEllipseItem,QGraphicsTextItem,QGraphicsPathItem,QGroupBox,QFrame,QSpinBox,QDoubleSpinBox)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEnginePage,QWebEngineProfile
import studio as backend
from packet_codec import encode
import engine as dag
from ui_attacher import UIComposer

BASE=Path(__file__).resolve().parent
STYLE="""
QWidget {background:#101722;color:#eaf0f7;font-family:'Segoe UI';font-size:13px;}
QMainWindow{background:#101722}
QToolTip {background:#283749;color:#f4f8fc;border:1px solid #53657a;padding:6px;}
QPushButton,QToolButton {background:#243346;border:1px solid #3a4e64;border-radius:7px;padding:8px 13px;font-weight:500;}
QPushButton:hover,QToolButton:hover{background:#30455b;border-color:#6f91aa}
QPushButton:disabled{color:#728090;background:#1a2532}
QPushButton[primary="true"]{background:#69dfba;border-color:#69dfba;color:#0e3028;font-weight:700}
QPushButton[primary="true"]:hover{background:#92f1d5}
QPushButton[danger="true"]{color:#ff98a6;border-color:#764653}
QLineEdit,QPlainTextEdit,QTextBrowser,QComboBox,QSpinBox,QDoubleSpinBox{background:#111b28;border:1px solid #3a4e64;border-radius:7px;padding:7px;selection-background-color:#376b75;}
QLineEdit:focus,QPlainTextEdit:focus,QComboBox:focus{border-color:#69dfba}
QListWidget,QTreeWidget,QTableWidget{background:#15202e;border:0;alternate-background-color:#192838;outline:none;}
QListWidget::item,QTreeWidget::item{padding:6px;border-radius:4px;}
QListWidget::item:selected,QTreeWidget::item:selected,QTableWidget::item:selected{background:#2d4f58;color:#e9fff8}
QHeaderView::section{background:#233447;color:#becddd;border:0;border-bottom:1px solid #43566b;padding:7px}
QTabWidget::pane{border:1px solid #314256;border-radius:8px;background:#142030}
QTabBar::tab{background:#202e40;padding:10px 18px;color:#aebed0;margin-right:3px;border-top-left-radius:6px;border-top-right-radius:6px}
QTabBar::tab:selected{background:#31515a;color:#aff5db}
QSplitter::handle{background:#2e4055;width:4px;height:4px}
QScrollBar:vertical{background:#15202e;width:11px}QScrollBar::handle:vertical{background:#45596e;border-radius:5px;min-height:22px}QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
QGroupBox {border:1px solid #32475d;border-radius:9px;margin-top:12px;padding:12px;font-weight:600;}QGroupBox::title{subcontrol-origin:margin;left:10px;padding:0 5px;color:#9fb6cc;}
QLabel[muted="true"]{color:#9fb0c1} QLabel[heading="true"]{font-size:21px;font-weight:700} QLabel[section="true"]{font-size:12px;font-weight:700;color:#aec4d8;letter-spacing:1px}
QStatusBar{background:#182334;color:#a5bad0}
"""
def label(text="",kind=None):
    w=QLabel(text)
    if kind:w.setProperty(kind,True)
    return w
def button(text,fn=None,primary=False,danger=False):
    w=QPushButton(text)
    if primary:w.setProperty("primary",True)
    if danger:w.setProperty("danger",True)
    if fn:w.clicked.connect(fn)
    return w
def layout_of(widget,vertical=True,margins=(12,12,12,12),spacing=7):
    l=QVBoxLayout(widget) if vertical else QHBoxLayout(widget);l.setContentsMargins(*margins);l.setSpacing(spacing);return l
def mono(widget):
    widget.setFont(QFont("Cascadia Code",11) if "Cascadia Code" else QFont("Consolas",11))
def pretty(x):return json.dumps(x,ensure_ascii=False,indent=2,default=str)
def scroll(child):
    a=QScrollArea();a.setWidgetResizable(True);a.setWidget(child);a.setFrameShape(QFrame.Shape.NoFrame);return a
class Signals(QObject):
    done=Signal(object,object)
class CodeHighlighter(QSyntaxHighlighter):
    def __init__(self,doc):
        super().__init__(doc);self.rules=[]
        for pattern,color in [(r'\b(def|class|return|import|from|if|else|elif|for|while|try|except|raise|with|as|async|await|function|const|let|var|export|type|interface|public|private|new|switch|case|break)\b',"#a9b4ff"),(r'\b(True|False|None|true|false|null|undefined)\b',"#f2be88"),(r'\b\d+(?:\.\d+)?\b',"#f2be88"),(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'',"#9adbbb"),(r'(^|\s)(#|//).*$',"#718ba3")]:
            f=QTextCharFormat();f.setForeground(QColor(color));self.rules.append((re.compile(pattern),f))
    def highlightBlock(self,text):
        for rx,fmt in self.rules:
            for m in rx.finditer(text):self.setFormat(m.start(),m.end()-m.start(),fmt)

class Port(QGraphicsEllipseItem):
    def __init__(self,parent,node,kind,branch,callback,x,y):
        super().__init__(-7,-7,14,14,parent);self.node=node;self.kind=kind;self.branch=branch;self.callback=callback;self.setPos(x,y)
        self.setBrush(QBrush(QColor("#172839")));self.setPen(QPen(QColor("#70e8c6" if branch=="true" else "#ff98a6" if branch=="false" else "#9eadff"),2));self.setZValue(5)
        self.setToolTip("Input" if kind=="in" else branch+" output")
    def mousePressEvent(self,event):
        self.callback(self.node,self.kind,self.branch);event.accept()
class Node(QGraphicsRectItem):
    W=214;H=98
    def __init__(self,n,canvas,state):
        super().__init__(0,0,self.W,self.H);self.n=n;self.canvas=canvas;self.state=state;self.setPos(float(n.get("x",70)),float(n.get("y",70)))
        self.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsMovable|QGraphicsItem.GraphicsItemFlag.ItemIsSelectable|QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setBrush(QBrush(QColor("#223247")));self.setPen(QPen(QColor("#526b83"),1.5));self.setZValue(2)
        self.title=QGraphicsTextItem(n.get("name",n["type"]),self);self.title.setDefaultTextColor(QColor("#f0f7fd"));self.title.setFont(QFont("Segoe UI",11,QFont.Weight.DemiBold));self.title.setTextWidth(self.W-26);self.title.setPos(9,4)
        t=QGraphicsTextItem(n["type"].upper()+"   •   "+state.upper(),self);t.setDefaultTextColor(QColor("#6ee5bf" if state=="done" else "#ff9ca9" if state=="failed" else "#a5bed7"));t.setFont(QFont("Segoe UI",9));t.setPos(9,46)
        Port(self,n["id"],"in","always",canvas.port,0,49)
        for branch,y in ([("true",37),("false",68)] if n["type"]=="condition" else [("always",49)]):Port(self,n["id"],"out",branch,canvas.port,self.W,y)
    def itemChange(self,change,value):
        if change==QGraphicsItem.GraphicsItemChange.ItemPositionHasChanged and hasattr(self,"n"):
            self.n["x"]=self.pos().x();self.n["y"]=self.pos().y()
            if hasattr(self.canvas,"items"):self.canvas.draw_edges()
        return super().itemChange(change,value)

class GraphView(QGraphicsView):
    def __init__(self,scene):
        super().__init__(scene);self.setRenderHint(QPainter.RenderHint.Antialiasing);self.setBackgroundBrush(QBrush(QColor("#111c29")));self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
    def wheelEvent(self,event):
        if event.modifiers()&Qt.KeyboardModifier.ControlModifier:
            factor=1.14 if event.angleDelta().y()>0 else 1/1.14;self.scale(factor,factor);event.accept()
        else:super().wheelEvent(event)

class GraphCanvas(QWidget):
    def __init__(self,owner):
        super().__init__();self.owner=owner;self.items={};self.edge_items=[];self.pending=None;self.graph={"name":"New workflow","packages":[],"nodes":[],"edges":[]};self.states={}
        l=layout_of(self,margins=(0,0,0,0));self.scene=QGraphicsScene(self);self.scene.setSceneRect(-100,-100,2800,1800);self.view=GraphView(self.scene);l.addWidget(self.view);self.scene.selectionChanged.connect(self.selected)
    def redraw(self):
        self.scene.blockSignals(True);self.scene.clear();self.items={};self.edge_items=[]
        for n in self.graph["nodes"]:
            item=Node(n,self,self.states.get(n["id"],"ready"));self.scene.addItem(item);self.items[n["id"]]=item
        self.draw_edges();self.scene.blockSignals(False)
    def draw_edges(self):
        if not hasattr(self,"scene"):return
        for p in self.edge_items:
            if p.scene():self.scene.removeItem(p)
        self.edge_items=[]
        for e in self.graph.get("edges",[]):
            a=self.items.get(e["from"]);b=self.items.get(e["to"])
            if a is None or b is None:continue
            branch=e.get("branch","always");x=a.pos().x()+Node.W;y=a.pos().y()+(37 if branch=="true" else 68 if branch=="false" else 49);tx=b.pos().x();ty=b.pos().y()+49
            d=max(60,abs(tx-x)*.5);path=QPainterPath(QPointF(x,y));path.cubicTo(x+d,y,tx-d,ty,tx,ty)
            p=QGraphicsPathItem(path);p.setPen(QPen(QColor("#6ee5bf" if branch=="true" else "#f38b9e" if branch=="false" else "#7896bf"),2));p.setZValue(0);self.scene.addItem(p);self.edge_items.append(p)
    def port(self,nid,kind,branch):
        try:
            if kind=="out":self.pending=(nid,branch);self.owner.statusBar().showMessage("Select an input port to connect");return
            if not self.pending:raise ValueError("Select an output port first")
            a,br=self.pending;edge={"from":a,"to":nid,"branch":br}
            g={**self.graph,"edges":self.graph["edges"]+[edge]};dag.validate(g);self.graph["edges"].append(edge);self.pending=None;self.draw_edges();self.owner.statusBar().showMessage("Connected")
        except Exception as e:self.owner.error(e)
    def selected(self):
        n=next((i.n for i in self.scene.selectedItems() if isinstance(i,Node)),None);self.owner.show_node(n)
    def add(self,kind):
        self.owner.need();n={"id":kind+"_"+uuid.uuid4().hex[:9],"type":kind,"name":dag.DEFAULT_NAMES[kind],"x":80+len(self.graph["nodes"])%4*245,"y":100+(len(self.graph["nodes"])//4)*140,"config":json.loads(json.dumps(dag.KINDS[kind]))}
        self.graph["nodes"].append(n);self.redraw();self.items[n["id"]].setSelected(True)
    def remove(self):
        ids={x.n["id"] for x in self.scene.selectedItems() if isinstance(x,Node)}
        self.graph["nodes"]=[n for n in self.graph["nodes"] if n["id"] not in ids];self.graph["edges"]=[e for e in self.graph["edges"] if e["from"] not in ids and e["to"] not in ids];self.redraw();self.owner.show_node(None)
    def disconnect(self):
        ids={x.n["id"] for x in self.scene.selectedItems() if isinstance(x,Node)}
        self.graph["edges"]=[e for e in self.graph["edges"] if e["from"] not in ids and e["to"] not in ids];self.draw_edges()

class StudioWindow(QMainWindow):
    def __init__(self):
        super().__init__();self.setWindowTitle("AethexFlow Studio  •  Native Workspace");self.resize(1560,960);self.setMinimumSize(1000,680)
        self.pid=None;self.project_path=None;self.profile={};self.files=[];self.file_path=None;self.file_hash=None;self.file_binary=False;self.dirty=False;self.chat=None;self.attachments=[];self.job=None;self.offset=0;self.preview=None;self.selection=None;self.preview_nonce=None;self.candidates=[];self.chat_live="";self.packet_offset=0;self.packet_next=0;self.packet_total=0;self.loading=False;self.signals=Signals();self.signals.done.connect(self.async_done);self.callbacks={};self.native_profiles=[]
        self.init=backend.route("init",{});self.settings=self.init["settings"]
        host=QWidget();self.setCentralWidget(host);outer=layout_of(host,margins=(0,0,0,0),spacing=0)
        # Native command bar, with a visible project selector and actual runtime state.
        bar=QWidget();bl=layout_of(bar,False,(16,10,16,10));brand=label("AethexFlow  /  Studio", "heading");bl.addWidget(brand);bl.addSpacing(10)
        self.project_combo=QComboBox();self.project_combo.setMinimumWidth(220);self.project_combo.currentIndexChanged.connect(self.project_changed);bl.addWidget(self.project_combo)
        bl.addWidget(button("Open folder",self.open_folder));bl.addWidget(button("New project",self.new_project));bl.addWidget(button("Import ZIP",self.import_zip));bl.addStretch(1)
        self.runtime_badge=label("GGUF · checking","muted");bl.addWidget(self.runtime_badge);bl.addWidget(button("Local AI settings",self.settings_dialog));bl.addWidget(button("Export project",self.export_project,True));outer.addWidget(bar)
        split=QSplitter(Qt.Orientation.Horizontal);outer.addWidget(split,1)
        side=QWidget();sl=layout_of(side,margins=(12,12,8,12));sl.addWidget(label("WORKSPACE","section"));self.search=QLineEdit();self.search.setPlaceholderText("Find a file…");self.search.textChanged.connect(self.render_tree);sl.addWidget(self.search)
        sr=QHBoxLayout();sr.addWidget(button("+ File",self.new_file));sr.addWidget(button("Import",self.import_file));sr.addWidget(button("↻",self.refresh_project));sl.addLayout(sr)
        self.tree=QTreeWidget();self.tree.setHeaderLabels(["Project files","Size"]);self.tree.header().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch);self.tree.header().setSectionResizeMode(1,QHeaderView.ResizeMode.ResizeToContents);self.tree.itemDoubleClicked.connect(self.tree_open);sl.addWidget(self.tree,1)
        self.types=label("No project","muted");self.types.setWordWrap(True);sl.addWidget(self.types);split.addWidget(side)
        self.tabs=QTabWidget();self.tabs.setDocumentMode(True);split.addWidget(self.tabs);split.setSizes([285,1275]);split.setStretchFactor(1,1)
        self.home_tab();self.chat_tab();self.dag_tab();self.visual_tab();self.ui_composer=UIComposer(self);self.tabs.addTab(self.ui_composer,"UI Attacher");self.tabs.currentChanged.connect(lambda _:self.ui_composer.activate() if self.tabs.currentWidget()==self.ui_composer else None);self.code_tab();self.research_tab();self.build_tab()
        logbox=QWidget();ll=layout_of(logbox,margins=(12,0,12,9));row=QHBoxLayout();row.addWidget(label("EXECUTION","section"));self.job_label=label("Ready","muted");row.addWidget(self.job_label);row.addStretch();row.addWidget(button("Pause next",lambda:self.job_action("pause")));row.addWidget(button("Resume",lambda:self.job_action("resume")));row.addWidget(button("Stop",lambda:self.job_action("stop"),danger=True));row.addWidget(button("Clear",lambda:self.log.clear()));ll.addLayout(row);self.log=QPlainTextEdit();self.log.setReadOnly(True);mono(self.log);self.log.setMaximumHeight(158);ll.addWidget(self.log);outer.addWidget(logbox)
        self.statusBar().showMessage("Local workspace · no cloud model connection");self.refresh_projects()
        recent=self.init.get("recent")
        if recent:self.select_project(recent)
        self.timer=QTimer(self);self.timer.timeout.connect(self.poll);self.timer.start(450);self.runtime_timer=QTimer(self);self.runtime_timer.timeout.connect(self.runtime_status);self.runtime_timer.start(1400)
        self.preview_timer=QTimer(self);self.preview_timer.timeout.connect(self.poll_preview);self.preview_timer.start(350)
        QTimer.singleShot(100,self.runtime_status)
        if not self.settings.get("llama") or not self.settings.get("model"):QTimer.singleShot(700,self.first_setup)
    def req(self,action,**data):return backend.route(action,{"project":self.pid,**data})
    def need(self):
        if not self.pid:raise ValueError("Open or create a project first")
    def error(self,e):QMessageBox.critical(self,"AethexFlow Studio",str(e))
    def message(self,text):self.statusBar().showMessage(text,7000)
    def safe(self,fn):
        try:return fn()
        except Exception as e:self.error(e)
    def async_call(self,fn,callback=None):
        k=uuid.uuid4().hex;self.callbacks[k]=callback;self.statusBar().showMessage("Working locally…")
        def work():
            try:self.signals.done.emit(k,{"value":fn()})
            except Exception as e:self.signals.done.emit(k,{"error":str(e)})
        threading.Thread(target=work,daemon=True).start()
    def async_done(self,k,result):
        fn=self.callbacks.pop(k,None)
        if "error" in result:self.error(result["error"]);self.statusBar().showMessage("Operation failed");return
        try:
            if fn:fn(result["value"])
            self.statusBar().showMessage("Ready",3000)
        except Exception as e:self.error(e)
    def home_tab(self):
        self.home=QWidget();l=layout_of(self.home,margins=(25,20,25,20),spacing=14)
        l.addWidget(label("Development workspace","heading"));l.addWidget(label("Create, inspect, repair and package projects from one local application.","muted"))
        r=QHBoxLayout()
        for title,desc,fn in [("Open existing project","Load source folder and discover its stack.",self.open_folder),("Create new project","Start an independent tool, bot or website.",self.new_project),("Import ZIP project","Extract into a clean local workspace.",self.import_zip)]:
            g=QGroupBox(title);gl=layout_of(g);d=label(desc,"muted");d.setWordWrap(True);gl.addWidget(d);gl.addStretch();gl.addWidget(button("Continue",fn,True));r.addWidget(g,1)
        l.addLayout(r);self.home_summary=QTextBrowser();self.home_summary.setOpenExternalLinks(False);l.addWidget(self.home_summary,1);self.tabs.addTab(self.home,"Overview")
    def chat_tab(self):
        self.chat_page=QWidget();l=layout_of(self.chat_page,margins=(10,10,10,10));split=QSplitter(Qt.Orientation.Horizontal);l.addWidget(split,1)
        side=QWidget();sl=layout_of(side,margins=(2,2,4,2));sl.addWidget(label("CONVERSATIONS","section"));self.chats=QListWidget();self.chats.itemClicked.connect(self.load_chat_item);sl.addWidget(self.chats,1);sl.addWidget(button("+ New conversation",self.new_chat));sl.addWidget(button("Delete conversation",self.delete_chat,danger=True));split.addWidget(side)
        main=QWidget();ml=layout_of(main,margins=(10,2,4,2));self.chat_display=QTextBrowser();self.chat_display.setOpenExternalLinks(False);ml.addWidget(self.chat_display,1)
        self.attachment_label=label("No attachments","muted");ml.addWidget(self.attachment_label);self.prompt=QPlainTextEdit();self.prompt.setPlaceholderText("Describe the tool, fix, workflow or question…");self.prompt.setMaximumHeight(110);ml.addWidget(self.prompt)
        row=QHBoxLayout();row.addWidget(button("Attach project file",self.attach_chat));row.addWidget(button("Clear attachments",self.clear_attachments));self.mode=QComboBox();self.mode.addItems(["Ask","Autonomous agent","Modify DAG"]);row.addWidget(self.mode);row.addStretch();self.send=button("Send",self.send_chat,True);row.addWidget(self.send);ml.addLayout(row)
        flags=QHBoxLayout();self.commands=QCheckBox("Execute project commands");self.commands.setChecked(True);self.online=QCheckBox("Online research and downloads");self.online.setChecked(True);flags.addWidget(self.commands);flags.addWidget(self.online);flags.addStretch();ml.addLayout(flags);split.addWidget(main);split.setSizes([210,970]);self.tabs.addTab(self.chat_page,"AI Assistant")
    def dag_tab(self):
        self.dag_page=QWidget();l=layout_of(self.dag_page,margins=(10,10,10,10));bar=QHBoxLayout();self.graph_name=QLineEdit("New workflow");self.graph_name.setMaximumWidth(270);bar.addWidget(self.graph_name);bar.addStretch()
        for text,fn in [("Undo",self.undo_graph),("Save",self.save_graph),("Export build",self.export_dag),("Disconnect selected",lambda:self.canvas.disconnect()),("Delete selected",lambda:self.canvas.remove()),("Fit",lambda:self.canvas.view.fitInView(self.canvas.scene.itemsBoundingRect().adjusted(-50,-50,50,50),Qt.AspectRatioMode.KeepAspectRatio))]:bar.addWidget(button(text,fn))
        bar.addWidget(button("▶ Run",self.run_dag,True));l.addLayout(bar)
        split=QSplitter(Qt.Orientation.Horizontal);nodes=QWidget();nl=layout_of(nodes,margins=(5,5,5,5));nl.addWidget(label("NODE LIBRARY","section"))
        for kind,name in dag.DEFAULT_NAMES.items():nl.addWidget(button(name,lambda _,k=kind:self.safe(lambda:self.canvas.add(k))))
        nl.addStretch();split.addWidget(nodes);self.canvas=GraphCanvas(self);split.addWidget(self.canvas)
        self.node_panel=QWidget();self.node_layout=layout_of(self.node_panel,margins=(12,5,12,5));split.addWidget(scroll(self.node_panel));split.setSizes([170,760,290]);split.setStretchFactor(1,1);l.addWidget(split,1);self.tabs.addTab(self.dag_page,"Workflow");self.show_node(None)
    def visual_tab(self):
        self.visual_page=QWidget();l=layout_of(self.visual_page,margins=(10,10,10,10));bar=QHBoxLayout();self.html_entry=QComboBox();bar.addWidget(self.html_entry,1);bar.addWidget(button("New page",self.create_page));bar.addWidget(button("Preview page",self.preview_static,True));bar.addWidget(button("Start dev server",self.dev_start));bar.addWidget(button("Connect local URL",self.preview_proxy));bar.addWidget(button("Stop dev",self.dev_stop));self.inspect_toggle=QCheckBox("Inspect elements");self.inspect_toggle.setChecked(True);self.inspect_toggle.toggled.connect(self.toggle_inspect);bar.addWidget(self.inspect_toggle);bar.addWidget(button("Reload",self.reload_preview));l.addLayout(bar)
        split=QSplitter(Qt.Orientation.Horizontal);self.web=QWebEngineView();self.web_profile=QWebEngineProfile(self);self.web_page=QWebEnginePage(self.web_profile,self.web);self.web.setPage(self.web_page);self.web.setHtml("<html><body style='background:#162334;color:#b3c7da;font-family:Arial;padding:50px'><h2>Local website preview</h2><p>Open an HTML page or connect your local development server.</p></body></html>");split.addWidget(self.web)
        right=QWidget();self.visual_form=layout_of(right,margins=(15,8,15,8));split.addWidget(scroll(right));split.setSizes([920,320]);split.setStretchFactor(0,1);l.addWidget(split,1);self.tabs.addTab(self.visual_page,"Visual editor");self.show_visual()
    def code_tab(self):
        self.code_page=QWidget();l=layout_of(self.code_page,margins=(10,10,10,10));bar=QHBoxLayout();self.code_title=label("Select a file from the explorer","heading");bar.addWidget(self.code_title,1)
        for name,fn in [("Create file",self.new_file),("Export packet",self.export_packet),("Restore packet",self.restore_packet),("Delete",self.delete_file)]:bar.addWidget(button(name,fn,danger=name=="Delete"))
        bar.addWidget(button("Save source",self.save_file,True));l.addLayout(bar);self.edit_tabs=QTabWidget();self.edit=QPlainTextEdit();mono(self.edit);self.edit.textChanged.connect(self.edit_changed);self.highlighter=CodeHighlighter(self.edit.document());self.edit_tabs.addTab(self.edit,"Source code")
        p=QWidget();pl=layout_of(p);row=QHBoxLayout();self.packet_label=label("No packet","muted");row.addWidget(self.packet_label,1);row.addWidget(button("Previous",lambda:self.packet_page(-1)));row.addWidget(button("Next",lambda:self.packet_page(1)));pl.addLayout(row);self.packet=QPlainTextEdit();self.packet.setReadOnly(True);mono(self.packet);pl.addWidget(self.packet,1);self.edit_tabs.addTab(p,"Structured Text Packet");l.addWidget(self.edit_tabs,1);self.tabs.addTab(self.code_page,"Source & packets")
    def research_tab(self):
        self.research_page=QWidget();l=layout_of(self.research_page,margins=(15,12,15,12));top=QHBoxLayout();self.provider=QComboBox();self.provider.addItems(["GitHub repositories","PyPI package","npm search","GitHub releases"]);self.query=QLineEdit();self.query.setPlaceholderText("Search libraries, plugin, owner/repository…");top.addWidget(self.provider);top.addWidget(self.query,1);top.addWidget(button("Search",self.do_research,True));l.addLayout(top)
        self.results=QTableWidget();self.results.setAlternatingRowColors(True);self.results.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows);self.results.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents);self.results.horizontalHeader().setStretchLastSection(True);l.addWidget(self.results,1);self.research_rows=[];self.research_cols=[]
        row=QHBoxLayout();row.addWidget(button("Use selected URL",self.use_url));row.addWidget(button("Use selected package",self.use_package));row.addStretch();row.addWidget(button("Prepare JSX editor",self.prepare_editors));l.addLayout(row)
        box=QSplitter(Qt.Orientation.Horizontal);dl=QGroupBox("Download a resource");d=QFormLayout(dl);self.dl_url=QLineEdit();self.dl_path=QLineEdit("resources/");self.dl_sha=QLineEdit();d.addRow("URL",self.dl_url);d.addRow("Destination",self.dl_path);d.addRow("SHA-256",self.dl_sha);d.addRow(button("Download",self.download,True));box.addWidget(dl)
        install=QGroupBox("Install dependency");f=QFormLayout(install);self.manager=QComboBox();self.manager.addItems(["Python virtual environment","npm project"]);self.spec=QLineEdit();self.spec.setPlaceholderText("package==version");f.addRow("Manager",self.manager);f.addRow("Package",self.spec);f.addRow(button("Install",self.install,True));box.addWidget(install);l.addWidget(box);self.tabs.addTab(self.research_page,"Research & resources")
    def build_tab(self):
        self.build_page=QWidget();l=layout_of(self.build_page,margins=(15,12,15,12));bar=QHBoxLayout();bar.addWidget(button("Static checks",lambda:self.start_verify(False)));bar.addWidget(button("Build & verify",lambda:self.start_verify(True),True));bar.addWidget(button("Rollback tracked edits",self.rollback,danger=True));bar.addStretch();l.addLayout(bar)
        self.detected=QWidget();self.detected_layout=layout_of(self.detected,False,(0,0,0,0));l.addWidget(self.detected);row=QHBoxLayout();self.custom_cmd=QLineEdit('["python","-m","unittest","discover"]');row.addWidget(self.custom_cmd,1);row.addWidget(button("Run command",self.custom_command));l.addLayout(row)
        self.jobs_table=QTableWidget(0,4);self.jobs_table.setHorizontalHeaderLabels(["Time","Task","Status","Details"]);self.jobs_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch);self.jobs_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows);self.jobs_table.itemDoubleClicked.connect(self.inspect_job);l.addWidget(self.jobs_table,1);self.tabs.addTab(self.build_page,"Build & audit")
    def refresh_projects(self):
        self.project_combo.blockSignals(True);self.project_combo.clear()
        for p in backend.list_projects():self.project_combo.addItem(p["name"],p["id"]);self.project_combo.setItemData(self.project_combo.count()-1,p["path"],Qt.ItemDataRole.ToolTipRole)
        if self.pid:
            idx=self.project_combo.findData(self.pid)
            if idx>=0:self.project_combo.setCurrentIndex(idx)
        else:self.project_combo.setCurrentIndex(-1)
        self.project_combo.blockSignals(False)
    def project_changed(self):
        pid=self.project_combo.currentData()
        if pid and pid!=self.pid:self.safe(lambda:self.select_project(pid))
    def choose_project(self,action,**data):
        if self.job:raise ValueError("Stop the active job before switching projects")
        r=self.req(action,**data);self.select_project(r["project"])
    def open_folder(self):
        p=QFileDialog.getExistingDirectory(self,"Open source project")
        if p:self.safe(lambda:self.choose_project("open",path=p))
    def new_project(self):
        p=QFileDialog.getExistingDirectory(self,"Select parent folder")
        if not p:return
        n,ok=QInputDialog.getText(self,"Create project","New folder name")
        if ok and n:self.safe(lambda:self.choose_project("create",path=str(Path(p)/n)))
    def import_zip(self):
        p,_=QFileDialog.getOpenFileName(self,"Select project ZIP","","ZIP archives (*.zip)")
        if not p:return
        dest=QFileDialog.getExistingDirectory(self,"Select empty destination folder")
        if dest:self.safe(lambda:self.choose_project("import_zip",archive=p,destination=dest))
    def export_project(self):
        def run():
            self.need();dest,_=QFileDialog.getSaveFileName(self,"Export project",str(Path(self.project_path).parent/(Path(self.project_path).name+".zip")),"ZIP (*.zip)")
            if dest:self.async_call(lambda:self.req("export_project",destination=dest,include_generated=False),lambda r:self.message("Exported "+r["path"]))
        self.safe(run)
    def select_project(self,pid):
        if self.job:raise ValueError("Stop the active job before switching projects")
        if self.dirty and QMessageBox.question(self,"Unsaved file","Discard unsaved editor changes?")!=QMessageBox.StandardButton.Yes:self.refresh_projects();return
        if self.pid and self.pid!=pid:self.req("preview_close")
        self.pid=pid;self.chat=None;self.file_path=None;self.dirty=False;self.preview=None;self.selection=None;self.attachments=[];self.attachment_label.setText("No attachments");self.web.setUrl(QUrl("about:blank"));self.edit.blockSignals(True);self.edit.clear();self.edit.blockSignals(False);self.code_title.setText("Select a file");self.packet.clear();self.refresh_projects()
        self.refresh_project();self.canvas.graph=self.req("graph")["graph"];self.graph_name.setText(self.canvas.graph.get("name","Workflow"));self.canvas.states={};self.canvas.redraw();self.show_node(None);self.load_chats();self.refresh_jobs();self.ui_composer.set_project(pid);self.tabs.setCurrentWidget(self.home)
    def refresh_project(self):
        if not self.pid:return
        def apply(r):
            self.project_path=r["path"];self.profile=r["profile"];self.files=r["tree"];self.types.setText(" · ".join(self.profile["types"]));self.render_tree()
            old=self.html_entry.currentText();self.html_entry.clear();self.html_entry.addItems([f["path"] for f in self.files if f["path"].lower().endswith((".html",".htm"))])
            if old:self.html_entry.setCurrentText(old)
            # Native overview is driven by real detected files and project manifests.
            p=Path(self.project_path);self.home_summary.setMarkdown("# "+p.name+"\n**Path:** "+self.project_path+"\n\n**Detected stack:** "+", ".join(self.profile["types"])+"\n\n**Source files:** "+str(len(self.files))+"\n\n**Manifests**\n"+("\n".join("- "+x for x in self.profile["manifests"]) or "- Generic workspace")+"\n\n### Workflow\nOpen a file, inspect its Text Packet, modify through the source editor or local AI, run build checks, and export the completed project.")
            while self.detected_layout.count():
                it=self.detected_layout.takeAt(0)
                if it.widget():it.widget().deleteLater()
            for c in self.profile["commands"]:self.detected_layout.addWidget(button(c["label"],lambda _,c=c:self.start_command(c["argv"])))
            self.detected_layout.addStretch()
        self.async_call(lambda:self.req("refresh"),apply)
    def render_tree(self):
        self.tree.clear();prefix={};q=self.search.text().casefold()
        for f in self.files:
            rel=f["path"]
            if q and q not in rel.casefold():continue
            parts=rel.split("/");parent=None
            for i,part in enumerate(parts[:-1]):
                k="/".join(parts[:i+1])
                if k not in prefix:
                    item=QTreeWidgetItem([part,""]);item.setData(0,Qt.ItemDataRole.UserRole,None)
                    if parent:parent.addChild(item)
                    else:self.tree.addTopLevelItem(item)
                    prefix[k]=item
                parent=prefix[k]
            item=QTreeWidgetItem([parts[-1],str(f["bytes"])]);item.setData(0,Qt.ItemDataRole.UserRole,rel);item.setToolTip(0,rel)
            if parent:parent.addChild(item)
            else:self.tree.addTopLevelItem(item)
        if q:self.tree.expandAll()
    def tree_open(self,item,column):
        rel=item.data(0,Qt.ItemDataRole.UserRole)
        if rel:self.open_file(rel)
    def new_file(self):
        def run():
            self.need();p,ok=QInputDialog.getText(self,"New file","Project-relative path")
            if ok and p:
                self.req("new_file",path=p,text="");self.refresh_project();self.open_file(p)
        self.safe(run)
    def import_file(self):
        def run():
            self.need();p,_=QFileDialog.getOpenFileName(self,"Import local file")
            if p:self.async_call(lambda:self.req("import_file",source=p),lambda r:(self.refresh_project(),self.message("Imported")))
        self.safe(run)
    def open_file(self,rel):
        if self.dirty and QMessageBox.question(self,"Unsaved source","Discard unsaved changes?")!=QMessageBox.StandardButton.Yes:return
        def apply(r):
            self.file_path=rel;self.file_hash=r["sha256"];self.file_binary=r["binary"];self.code_title.setText(rel);self.edit.blockSignals(True);self.edit.setReadOnly(r["binary"]);self.edit.setPlainText("Binary file · "+str(r["bytes"])+" bytes\nSHA-256: "+r["sha256"] if r["binary"] else r["text"]);self.edit.blockSignals(False);self.dirty=False;self.show_packet(r["packet"]);self.tabs.setCurrentWidget(self.code_page);self.edit_tabs.setCurrentIndex(0)
        self.async_call(lambda:self.req("read",path=rel),apply)
    def edit_changed(self):
        if self.file_path and not self.file_binary:self.dirty=True;self.code_title.setText(self.file_path+"  • unsaved")
    def save_file(self):
        def run():
            if not self.file_path or self.file_binary:raise ValueError("Select an editable source file")
            rel=self.file_path;txt=self.edit.toPlainText();digest=self.file_hash
            self.async_call(lambda:self.req("save",path=rel,text=txt,sha256=digest),lambda r:self.saved(rel,r))
        self.safe(run)
    def saved(self,rel,r):
        if self.file_path==rel:self.file_hash=r.get("sha256",self.file_hash);self.dirty=False;self.code_title.setText(rel)
        self.message("Source saved");self.refresh_project()
    def delete_file(self):
        if not self.file_path:return
        if QMessageBox.question(self,"Delete source","Delete selected file? A tracked backup will be retained.")==QMessageBox.StandardButton.Yes:
            self.safe(lambda:self.req("delete_file",path=self.file_path,sha256=self.file_hash));self.file_path=None;self.edit.clear();self.refresh_project()
    def show_packet(self,p):
        self.packet_offset=int(p.get("meta",{}).get("offset",0));self.packet_next=int(p.get("meta",{}).get("next_offset",len(p["rows"])));self.packet_total=p.get("total_rows",len(p["rows"]));self.packet.setPlainText(encode(p));self.packet_label.setText(f"Rows {self.packet_offset}–{self.packet_next} / {self.packet_total}")
    def packet_page(self,direction):
        if not self.file_path:return
        offset=self.packet_next if direction>0 else max(0,self.packet_offset-180)
        if offset>=self.packet_total and direction>0:return
        self.async_call(lambda:self.req("packet",path=self.file_path,offset=offset),lambda r:self.show_packet(r["packet"]))
    def export_packet(self):
        if not self.file_path:return
        p,_=QFileDialog.getSaveFileName(self,"Save full packet",Path(self.file_path).name+".packet.json","Packet (*.packet.json)")
        if p:self.async_call(lambda:self.req("packet_export",path=self.file_path,destination=p),lambda r:self.message("Packet exported"))
    def restore_packet(self):
        p,_=QFileDialog.getOpenFileName(self,"Restore full packet","","Packet (*.json *.packet *.txt)")
        if p:
            rel,ok=QInputDialog.getText(self,"Destination","Project-relative destination")
            if ok and rel:self.async_call(lambda:self.req("packet_restore",source=p,path=rel),lambda r:self.refresh_project())
    def load_chats(self):
        if not self.pid:return
        r=self.req("chats")["chats"]
        if not r:self.chat=self.req("new_chat")["chat"];r=self.req("chats")["chats"]
        elif not any(c["id"]==self.chat for c in r):self.chat=r[0]["id"]
        self.chats.clear()
        for c in r:
            item=QListWidgetItem(c["title"]);item.setData(Qt.ItemDataRole.UserRole,c["id"]);self.chats.addItem(item)
            if c["id"]==self.chat:self.chats.setCurrentItem(item)
        self.render_chat()
    def render_chat(self):
        if not self.chat:return
        rows=self.req("chat",chat=self.chat)["messages"];parts=[]
        for r in rows:parts.append("**"+("You" if r["role"]=="user" else "AethexFlow · local AI")+"**\n\n"+r["content"]+"\n\n---")
        self.chat_base="\n\n".join(parts);self.chat_display.setMarkdown(self.chat_base);self.chat_display.moveCursor(QTextCursor.MoveOperation.End)
    def load_chat_item(self,item):
        if self.job:return
        self.chat=item.data(Qt.ItemDataRole.UserRole);self.render_chat()
    def new_chat(self):
        def run():
            self.need()
            if self.job:raise ValueError("A task is running")
            self.chat=self.req("new_chat")["chat"];self.load_chats()
        self.safe(run)
    def delete_chat(self):
        if self.chat and not self.job:self.safe(lambda:self.req("delete_chat",chat=self.chat));self.chat=None;self.load_chats()
    def attach_chat(self):
        if not self.pid:return
        names=[f["path"] for f in self.files]
        if not names:return
        rel,ok=QInputDialog.getItem(self,"Attach project source","File",names,0,False)
        if ok and rel not in self.attachments:self.attachments.append(rel);self.attachment_label.setText("Attached: "+", ".join(self.attachments))
    def clear_attachments(self):self.attachments=[];self.attachment_label.setText("No attachments")
    def send_chat(self):
        def run():
            self.need()
            if self.job:raise ValueError("A task is already active")
            text=self.prompt.toPlainText().strip()
            if not text:return
            if not self.chat:self.chat=self.req("new_chat")["chat"]
            r=self.req("send_chat",chat=self.chat,message=text,mode=["ask","agent","workflow"][self.mode.currentIndex()],attachments=self.attachments,commands=self.commands.isChecked(),online=self.online.isChecked())
            self.prompt.clear();self.clear_attachments();self.chat_live="";self.render_chat();self.start_job(r)
        self.safe(run)
    def show_node(self,n):
        while self.node_layout.count():
            i=self.node_layout.takeAt(0)
            if i.widget():i.widget().deleteLater()
        self.node_layout.addWidget(label("NODE INSPECTOR","section"))
        if not n:
            self.node_layout.addWidget(label("Select a node to configure its backend.","muted"));self.node_layout.addStretch();return
        name=QLineEdit(n.get("name",n["type"]));self.node_layout.addWidget(label("Name","muted"));self.node_layout.addWidget(name);fields={}
        for k,v in n.get("config",{}).items():
            self.node_layout.addWidget(label(k,"muted"));e=QPlainTextEdit();mono(e);e.setPlainText(v if isinstance(v,str) else pretty(v));e.setMaximumHeight(180 if k=="code" else 85);self.node_layout.addWidget(e);fields[k]=(e,isinstance(v,str))
        def apply():
            def run():
                n["name"]=name.text();n["config"]={k:(e.toPlainText() if is_str else json.loads(e.toPlainText())) for k,(e,is_str) in fields.items()};self.canvas.redraw();self.canvas.items[n["id"]].setSelected(True);self.message("Node updated")
            self.safe(run)
        self.node_layout.addWidget(button("Apply configuration",apply,True));self.node_layout.addWidget(label("ID: "+n["id"],"muted"));self.node_layout.addStretch()
    def save_graph(self):
        def run():
            self.need();self.canvas.graph["name"]=self.graph_name.text();self.req("save_graph",graph=self.canvas.graph);self.message("Workflow saved")
        self.safe(run)
    def undo_graph(self):
        def run():
            self.canvas.graph=self.req("undo_graph")["graph"];self.graph_name.setText(self.canvas.graph["name"]);self.canvas.redraw();self.show_node(None)
        self.safe(run)
    def run_dag(self):
        def run():
            self.need();self.canvas.graph["name"]=self.graph_name.text();self.canvas.states={};self.canvas.redraw();self.start_job(self.req("run_dag",graph=self.canvas.graph))
        self.safe(run)
    def export_dag(self):
        def run():
            self.need();self.canvas.graph["name"]=self.graph_name.text();self.req("save_graph",graph=self.canvas.graph)
            dest,_=QFileDialog.getSaveFileName(self,"Export standalone workflow ZIP","workflow.zip","ZIP (*.zip)")
            if dest:self.async_call(lambda:self.req("export_dag",destination=dest),lambda r:self.message("Exported "+r["path"]))
        self.safe(run)
    def create_page(self):
        def run():
            self.need();rel,ok=QInputDialog.getText(self,"New visual page","New project-relative HTML path",text="pages/index.html")
            if not ok or not rel:return
            kind,ok=QInputDialog.getItem(self,"Page layout","Choose layout",["Landing page","Dashboard","Contact form","Blank page"],0,False)
            if not ok:return
            layouts={
              "Landing page":('<header><strong>My site</strong><nav>Home &nbsp; Features &nbsp; Contact</nav></header><main><section class="hero"><h1>Build something useful.</h1><p>Describe your product and make this page your own.</p><a href="#" class="action">Get started</a></section><section class="grid"><article><h2>Feature one</h2><p>Describe the benefit.</p></article><article><h2>Feature two</h2><p>Describe the benefit.</p></article><article><h2>Feature three</h2><p>Describe the benefit.</p></article></section></main>',''),
              "Dashboard":('<header><strong>Project dashboard</strong></header><main><h1>Overview</h1><section class="grid"><article><h2>Projects</h2><p>0 active</p></article><article><h2>Tasks</h2><p>0 pending</p></article><article><h2>Activity</h2><p>No records</p></article></section></main>',''),
              "Contact form":('<header><strong>Contact</strong></header><main><section class="hero"><h1>Get in touch</h1><form><label>Name<input name="name" required></label><label>Email<input name="email" type="email" required></label><label>Message<textarea name="message" required></textarea></label><button type="submit">Submit</button></form></section></main>','form{display:grid;gap:12px;max-width:520px;margin:auto}label{display:grid;text-align:left;gap:4px}input,textarea,button{padding:12px;border:1px solid #b4c6d4;border-radius:6px}'),
              "Blank page":('<main><h1>New page</h1><p>Start editing.</p></main>','')}
            body,extra=layouts[kind];css='body{margin:0;font-family:system-ui,sans-serif;color:#203044;background:#f4f7fb}header{padding:22px 5%;display:flex;justify-content:space-between;background:#152e45;color:white}main{max-width:1100px;margin:auto;padding:32px 5%}.hero{padding:65px 20px;text-align:center}.hero h1{font-size:clamp(2rem,5vw,3.8rem);margin:10px 0}.action{display:inline-block;background:#1b6f63;color:white;padding:12px 20px;border-radius:8px;text-decoration:none}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:18px}article{background:white;padding:20px;border:1px solid #dbe4ed;border-radius:10px}'+extra
            self.req("new_page",path=rel,html=body,css=css);self.refresh_project();self.open_preview("static",entry=rel)
        self.safe(run)
    def preview_static(self):
        self.safe(lambda:self.open_preview("static",entry=self.html_entry.currentText()))
    def preview_proxy(self):
        url,ok=QInputDialog.getText(self,"Local server preview","URL",text="http://127.0.0.1:5173/")
        if ok:self.safe(lambda:self.open_preview("proxy",url=url))
    def open_preview(self,kind,**kwargs):
        self.need()
        def apply(r):
            self.preview=r;self.selection=None;self.preview_nonce=None;self.web.setUrl(QUrl(r["url"]));self.show_visual()
        self.async_call(lambda:self.req("preview",kind=kind,**kwargs),apply)
    def dev_start(self):
        def apply(r):
            self.message("Dev server launched: "+r["url"]);self.log.appendPlainText("Dev server: "+r["url"]+"\nLog: "+r["log"])
            QTimer.singleShot(2500,lambda:self.open_preview("proxy",url=r["url"]))
        self.safe(lambda:self.async_call(lambda:self.req("dev_start"),apply))
    def dev_stop(self):self.safe(lambda:self.req("dev_stop"));self.message("Development server stopped")
    def reload_preview(self):
        if self.preview:self.selection=None;self.preview_nonce=None;self.web.reload();self.show_visual()
    def toggle_inspect(self,on):self.web.page().runJavaScript("if(window.__AFX_SET_INSPECT)window.__AFX_SET_INSPECT("+("true" if on else "false")+")")
    def poll_preview(self):
        if not self.preview or self.tabs.currentWidget()!=self.visual_page:return
        self.web.page().runJavaScript("JSON.stringify(window.__AFX_NATIVE_SELECTION || null)",self.preview_result)
    def preview_result(self,value):
        if not value:return
        try:
            s=json.loads(value)
            if not s or s.get("id")!=self.preview["id"] or s.get("nonce")==self.preview_nonce:return
            self.preview_nonce=s["nonce"];self.selection=s;self.candidates=[];self.show_visual()
        except Exception:pass
    def show_visual(self):
        while self.visual_form.count():
            i=self.visual_form.takeAt(0)
            if i.widget():i.widget().deleteLater()
        self.visual_form.addWidget(label("ELEMENT INSPECTOR","section"))
        if not self.selection:
            self.visual_form.addWidget(label("Select an element in the rendered page. Edits are saved to source.","muted"));self.visual_form.addStretch();return
        s=self.selection;self.visual_form.addWidget(label("<"+s["tag"]+"> "+("#"+s["idAttr"] if s.get("idAttr") else "")))
        if not s.get("ref"):
            self.visual_form.addWidget(button("Resolve source",lambda:self.async_call(lambda:self.req("visual_candidates",selection=s),self.show_candidates)))
            self.candidate_combo=QComboBox()
            for c in self.candidates:self.candidate_combo.addItem(c["path"]+":"+str(c["line"]),c)
            self.visual_form.addWidget(self.candidate_combo)
        else:self.visual_form.addWidget(label(s.get("file",""),"muted"))
        self.visual_form.addWidget(label("Text content","muted"));t=QPlainTextEdit(s.get("text",""));t.setMaximumHeight(82);self.visual_form.addWidget(t);self.visual_form.addWidget(button("Apply text",lambda:self.visual_edit("text",t.toPlainText())))
        self.visual_form.addWidget(label("Inline CSS","muted"));css=QPlainTextEdit(s.get("style",""));css.setMaximumHeight(105);mono(css);self.visual_form.addWidget(css);self.visual_form.addWidget(button("Apply CSS",lambda:self.visual_edit("style",css.toPlainText())))
        self.visual_form.addWidget(label("Attribute","muted"));key=QLineEdit("class");value=QLineEdit(s.get("className",""));self.visual_form.addWidget(key);self.visual_form.addWidget(value);self.visual_form.addWidget(button("Apply attribute",lambda:self.visual_edit("attribute",{"name":key.text(),"value":value.text()})))
        self.visual_form.addWidget(button("Duplicate element",lambda:self.visual_edit("duplicate",None)));self.visual_form.addWidget(button("Remove element",lambda:self.visual_edit("remove",None),danger=True))
        if s.get("prev") and s.get("ref"):self.visual_form.addWidget(button("Move before previous",lambda:self.visual_edit("move_before",s["prev"])))
        fragment=QPlainTextEdit("<section>New content</section>");fragment.setMaximumHeight(75);self.visual_form.addWidget(fragment);self.visual_form.addWidget(button("Insert after",lambda:self.visual_edit("insert_after",fragment.toPlainText())))
        if s.get("ref"):self.visual_form.addWidget(button("Open source",lambda:self.open_file(s["file"])))
        self.visual_form.addStretch()
    def show_candidates(self,r):
        self.candidates=r["candidates"];self.show_visual()
        if not self.candidates:self.message("No literal source match. Use the source editor or agent.")
    def visual_edit(self,operation,value):
        def run():
            if not self.selection:raise ValueError("Select an element")
            s=self.selection;b={"operation":operation,"value":value}
            if s.get("ref"):b.update(path=s["file"],ref=s["ref"],sha256=s["sha256"])
            else:
                c=self.candidate_combo.currentData()
                if not c:raise ValueError("Resolve and choose source candidate")
                b["candidate"]=c
            self.async_call(lambda:self.req("visual_edit",**b),lambda r:(self.refresh_project(),self.reload_preview(),self.message("Source updated")))
        self.safe(run)
    def do_research(self):
        q=self.query.text().strip()
        if not q:return
        self.async_call(lambda:self.req("research",query=q,provider=["github","pypi","npm","releases"][self.provider.currentIndex()]),self.render_research)
    def render_research(self,r):
        p=r["packet"];self.research_rows=p["rows"];self.research_cols=p["columns"];self.results.setColumnCount(len(p["columns"]));self.results.setHorizontalHeaderLabels(p["columns"]);self.results.setRowCount(len(p["rows"]))
        for i,row in enumerate(p["rows"]):
            for j,v in enumerate(row):self.results.setItem(i,j,QTableWidgetItem(str(v)))
    def selected_result(self):
        i=self.results.currentRow()
        if i<0:raise ValueError("Select a search result")
        return dict(zip(self.research_cols,self.research_rows[i]))
    def use_url(self):
        def run():
            r=self.selected_result();u=r.get("url","");self.dl_url.setText(u);self.dl_path.setText("resources/"+u.rsplit("/",1)[-1]);self.dl_sha.setText(r.get("sha256") or str(r.get("digest","")).replace("sha256:",""))
        self.safe(run)
    def use_package(self):
        def run():
            r=self.selected_result()
            if self.provider.currentIndex()==1:self.manager.setCurrentIndex(0);self.spec.setText(r["name"]+"=="+r["version"])
            elif self.provider.currentIndex()==2:self.manager.setCurrentIndex(1);self.spec.setText(r["name"]+"@"+r["version"])
            else:raise ValueError("Select a PyPI or npm package")
        self.safe(run)
    def prepare_editors(self):self.safe(lambda:self.start_job(self.req("prepare_tools")))
    def download(self):self.safe(lambda:self.start_job(self.req("download",url=self.dl_url.text(),path=self.dl_path.text(),sha256=self.dl_sha.text() or None)))
    def install(self):self.safe(lambda:self.start_job(self.req("install",manager="python" if self.manager.currentIndex()==0 else "npm",package=self.spec.text())))
    def start_command(self,argv):self.safe(lambda:self.start_job(self.req("command",argv=argv)))
    def custom_command(self):self.safe(lambda:self.start_command(json.loads(self.custom_cmd.text())))
    def start_verify(self,build):self.safe(lambda:self.start_job(self.req("verify",build=build)))
    def rollback(self):
        if QMessageBox.question(self,"Rollback","Restore latest tracked file edits?") == QMessageBox.StandardButton.Yes:self.safe(lambda:self.req("rollback"));self.refresh_project()
    def refresh_jobs(self):
        if not self.pid:return
        r=self.req("jobs");self.jobs_table.setRowCount(len(r["jobs"]))
        for i,j in enumerate(r["jobs"]):
            values=[time.strftime("%Y-%m-%d %H:%M:%S",time.localtime(j["time"])),j["kind"],j["status"],j["summary"][:300]]
            for k,v in enumerate(values):
                item=QTableWidgetItem(str(v));item.setData(Qt.ItemDataRole.UserRole,j["summary"]);self.jobs_table.setItem(i,k,item)
        if r.get("active") and not self.job:self.start_job({"job":r["active"]})
    def inspect_job(self,item):QMessageBox.information(self,"Job evidence",str(item.data(Qt.ItemDataRole.UserRole)))
    def start_job(self,r):
        if self.job and self.job!=r["job"]:raise ValueError("Another task is running")
        self.job=r["job"];self.offset=0;self.log.clear();self.job_label.setText("Running");self.send.setEnabled(False)
    def job_action(self,action):
        if self.job:self.safe(lambda:self.req(action,job=self.job));self.log.appendPlainText(action+" requested")
    def poll(self):
        if not self.job:return
        try:
            r=self.req("events",job=self.job,offset=self.offset);self.offset=r["next"]
            for e in r["events"]:
                kind=e.get("kind")
                if kind=="token":
                    self.chat_live+=e.get("text","");self.chat_display.setMarkdown(getattr(self,"chat_base","")+"\n\n**AethexFlow · local AI**\n\n"+self.chat_live);self.chat_display.moveCursor(QTextCursor.MoveOperation.End)
                elif kind=="state":
                    self.canvas.states[e["node"]]=e["status"];self.log.appendPlainText(e["node"]+" → "+e["status"]+" "+e.get("error",""));self.canvas.redraw()
                elif kind=="workflow":
                    self.canvas.graph=e["graph"];self.graph_name.setText(self.canvas.graph.get("name","Workflow"));self.canvas.redraw()
                elif kind=="finish":self.log.appendPlainText(pretty(e.get("result",{})))
                elif e.get("message"):self.log.appendPlainText(str(e["message"]))
            if not r["active"]:
                self.job=None;self.chat_live="";self.job_label.setText(r["status"]);self.send.setEnabled(True);self.refresh_project();self.refresh_jobs();self.load_chats()
        except Exception as e:self.log.appendPlainText(str(e))
    def runtime_status(self):
        r=self.req("runtime");self.runtime_badge.setText("GGUF · "+(r["model"]+" · Ready" if r["state"]=="ready" else r["state"].replace("_"," ")));self.runtime_badge.setToolTip(r.get("error",""))
    def first_setup(self):
        self.statusBar().showMessage("First-time setup: choose your Python, llama-server and GGUF once.")
        self.settings_dialog()
    def settings_dialog(self):
        d=QDialog(self);d.setWindowTitle("Local runtime · one-time setup");d.resize(690,560);l=layout_of(d,margins=(20,18,20,18));l.addWidget(label("Local model and runtime","heading"));l.addWidget(label("Settings persist locally. Subsequent launches start the model automatically.","muted"));form=QFormLayout();l.addLayout(form);s=self.req("init")["settings"];fields={}
        for k,name in [("python","Python executable"),("llama","llama-server executable"),("model","GGUF model"),("mmproj","Vision mmproj (optional)")]:
            w=QWidget();row=layout_of(w,False,(0,0,0,0));i=QLineEdit(s.get(k,""));row.addWidget(i,1)
            def browse(i=i,k=k):
                p,_=QFileDialog.getOpenFileName(d,"Select "+k,"","GGUF model (*.gguf)" if k in ("model","mmproj") else "Executable files (*)")
                if p:i.setText(p)
            row.addWidget(button("Browse",browse));form.addRow(name,w);fields[k]=i
        for k,name in [("context","Context tokens"),("gpu_layers","GPU layers"),("threads","CPU threads"),("max_tokens","Response tokens")]:
            x=QSpinBox();x.setRange(-1 if k=="gpu_layers" else 0,2_147_483_647);x.setValue(int(s[k]));form.addRow(name,x);fields[k]=x
        temp=QDoubleSpinBox();temp.setRange(0,2);temp.setSingleStep(.05);temp.setValue(float(s["temperature"]));form.addRow("Temperature",temp);fields["temperature"]=temp
        for k,name in [("auto_start","Start runtime automatically"),("online","Enable online research")]:
            x=QCheckBox(name);x.setChecked(s[k]);form.addRow(x);fields[k]=x
        row=QHBoxLayout();row.addWidget(button("Start runtime",lambda:self.safe(lambda:self.req("runtime_start"))));row.addWidget(button("Stop runtime",lambda:self.safe(lambda:self.req("runtime_stop"))));row.addWidget(button("Runtime log",lambda:QMessageBox.information(d,"Runtime log",self.req("runtime_log")["text"][-10000:])));l.addLayout(row)
        buttons=QDialogButtonBox();save=buttons.addButton("Save settings",QDialogButtonBox.ButtonRole.AcceptRole);buttons.addButton(QDialogButtonBox.StandardButton.Cancel);buttons.rejected.connect(d.reject)
        def store():
            try:
                for k,w in fields.items():s[k]=w.isChecked() if isinstance(w,QCheckBox) else w.value() if isinstance(w,(QSpinBox,QDoubleSpinBox)) else w.text()
                self.req("settings",settings=s)
                if s.get("auto_start"):self.req("runtime_start")
                d.accept();self.runtime_status()
            except Exception as e:self.error(e)
        save.clicked.connect(store);l.addWidget(buttons);d.exec()
    def closeEvent(self,event):
        if (self.job or self.dirty) and QMessageBox.question(self,"Exit AethexFlow","Stop active tasks and discard unsaved source changes?")!=QMessageBox.StandardButton.Yes:event.ignore();return
        self.timer.stop();self.runtime_timer.stop();self.preview_timer.stop()
        self.preview=None
        self.ui_composer.close_host()
        backend.cleanup();event.accept()
    def dispose_native(self):
        """Release the page/view before its private profile and the Qt application."""
        import shiboken6
        self.timer.stop();self.runtime_timer.stop();self.preview_timer.stop()
        self.preview=None
        self.ui_composer.dispose()
        if shiboken6.isValid(self.web):
            self.web.stop()
            shiboken6.delete(self.web)
        if shiboken6.isValid(self.web_profile):
            shiboken6.delete(self.web_profile)
def main():
    import shiboken6
    app=QApplication(sys.argv);app.setApplicationName("AethexFlow Studio");app.setStyle("Fusion");app.setStyleSheet(STYLE)
    window=StudioWindow();window.show()
    try:
        return app.exec()
    finally:
        window.dispose_native()
        shiboken6.delete(window)
        app.processEvents()
if __name__=="__main__":
    try:raise SystemExit(main())
    except (SystemExit,KeyboardInterrupt):raise
    except Exception:
        traceback.print_exc()
        try:
            import tkinter as tk
            from tkinter import messagebox
            r=tk.Tk();r.withdraw();messagebox.showerror("AethexFlow Studio","Native launch failed. Open the local native-launch.log for the exact error.",parent=r);r.destroy()
        except Exception:pass
        raise
