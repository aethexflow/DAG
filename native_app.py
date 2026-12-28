"""AethexFlow Studio: one native Qt workspace, direct Python backend."""
from __future__ import annotations
import os,sys,json,traceback,threading,re,uuid,math,time,html
from pathlib import Path
from PySide6.QtCore import Qt,QTimer,Signal,QObject,QPointF,QRectF,QUrl
from PySide6.QtGui import QAction,QBrush,QColor,QFont,QPen,QPainter,QPainterPath,QSyntaxHighlighter,QTextCharFormat,QTextCursor,QKeySequence,QShortcut
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QSplitter,QLabel,QPushButton,QToolButton,QComboBox,QLineEdit,QPlainTextEdit,QTextBrowser,QTreeWidget,QTreeWidgetItem,QListWidget,QListWidgetItem,QTabWidget,QStackedWidget,QFormLayout,QScrollArea,QFileDialog,QMessageBox,QInputDialog,QDialog,QDialogButtonBox,QTableWidget,QTableWidgetItem,QHeaderView,QCheckBox,QGraphicsView,QGraphicsScene,QGraphicsItem,QGraphicsRectItem,QGraphicsEllipseItem,QGraphicsTextItem,QGraphicsPathItem,QGroupBox,QFrame,QSpinBox,QDoubleSpinBox)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEnginePage,QWebEngineProfile
import studio as backend
from packet_codec import encode
import engine as dag
from ui_attacher import UIComposer
from workspace import intent,home_paths
from voice import Recorder,Speech

BASE=Path(__file__).resolve().parent
STYLE="""
QWidget {background:#141820;color:#e8ecf4;font-family:'Segoe UI';font-size:12px;}
QMainWindow{background:#141820}
QWidget#commandBar{background:#1e2330;border-bottom:1px solid #333a4b}
QWidget#workspacePanel{background:#1b202b;border-right:1px solid #303848}
QToolTip {background:#2d3446;color:#f3f6ff;border:1px solid #555e73;padding:6px;}
QPushButton,QToolButton {background:#2a3040;border:1px solid #3d465a;border-radius:6px;padding:6px 11px;font-weight:500;}
QPushButton:hover,QToolButton:hover{background:#39455b;border-color:#818cf8}
QPushButton:disabled{color:#737a89;background:#242a35;border-color:#2b3240}
QPushButton[primary="true"]{background:#8c9bff;border-color:#8c9bff;color:#11162a;font-weight:700}
QPushButton[primary="true"]:hover{background:#aab5ff}
QPushButton[danger="true"]{color:#fca5b5;border-color:#63404a}
QPushButton#voiceButton[recording="true"]{background:#b64062;color:white;border-color:#f18aa3}
QLineEdit,QPlainTextEdit,QTextBrowser,QComboBox,QSpinBox,QDoubleSpinBox{background:#11151d;border:1px solid #383f51;border-radius:7px;padding:6px;selection-background-color:#485684;}
QLineEdit:focus,QPlainTextEdit:focus,QComboBox:focus{border-color:#8c9bff}
QTextBrowser#chatHistory{background:#171b25;border:0;border-radius:10px;padding:12px}
QPlainTextEdit#composer{background:#1c2230;border:1px solid #454e65;border-radius:9px;padding:9px;font-size:14px}
QListWidget,QTreeWidget,QTableWidget{background:#1b202b;border:0;alternate-background-color:#252b3a;outline:none;}
QListWidget::item,QTreeWidget::item{padding:5px;border-radius:4px;}
QListWidget::item:selected,QTreeWidget::item:selected,QTableWidget::item:selected{background:#414c78;color:#f4f5ff}
QHeaderView::section{background:#242b3a;color:#aeb9d0;border:0;border-bottom:1px solid #3b4458;padding:6px}
QTabWidget::pane{border:0;background:#171b25}
QTabBar::tab{background:#1e2431;padding:11px 13px;color:#a9b2c6;margin-right:1px;border-bottom:2px solid transparent}
QTabBar::tab:selected{background:#292f43;color:#c1caff;border-bottom:2px solid #8c9bff}
QTabBar::tab:hover{background:#2a3143}
QSplitter::handle{background:#303848;width:3px;height:3px}
QScrollBar:vertical{background:#171b25;width:9px}QScrollBar::handle:vertical{background:#444e63;border-radius:4px;min-height:25px}QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0}
QGroupBox {border:1px solid #353d50;border-radius:9px;margin-top:12px;padding:12px;font-weight:600;}QGroupBox::title{subcontrol-origin:margin;left:10px;padding:0 5px;color:#b6c1e0;}
QLabel[muted="true"]{color:#a6b0c4} QLabel[heading="true"]{font-size:19px;font-weight:700} QLabel[section="true"]{font-size:11px;font-weight:700;color:#a9b5ce;letter-spacing:1px}
QLabel#runtimeBadge{color:#98e2c4;background:#20382f;border-radius:6px;padding:5px 8px;}
QStatusBar{background:#1c222e;color:#aeb9ce}
"""
class PromptEdit(QPlainTextEdit):
    submitted=Signal()
    def keyPressEvent(self,event):
        if event.key() in (Qt.Key.Key_Return,Qt.Key.Key_Enter) and not (event.modifiers()&Qt.KeyboardModifier.ShiftModifier):
            self.submitted.emit();event.accept();return
        super().keyPressEvent(event)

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
        super().__init__();self.setWindowTitle("AethexFlow Studio  •  Native Workspace");self.resize(1370,820);self.setMinimumSize(940,620);self.setAcceptDrops(True)
        self.pid=None;self.project_path=None;self.profile={};self.files=[];self.entries=[];self.file_path=None;self.file_hash=None;self.file_binary=False;self.dirty=False;self.chat=None;self.attachments=[];self.job=None;self.offset=0;self.preview=None;self.selection=None;self.preview_nonce=None;self.candidates=[];self.chat_live="";self.packet_offset=0;self.packet_next=0;self.packet_total=0;self.loading=False;self.signals=Signals();self.signals.done.connect(self.async_done);self.callbacks={};self.native_profiles=[];self.recorder=Recorder();self.speech=Speech();self.recording=False;self.transcribing=False;self.voice_origin=False;self.tts=None;self.chat_rows=[]
        self.init=backend.route("init",{});self.settings=self.init["settings"];self.paths=self.init["paths"]
        host=QWidget();self.setCentralWidget(host);outer=layout_of(host,margins=(0,0,0,0),spacing=0)
        # Native command bar, with a visible project selector and actual runtime state.
        bar=QWidget();bar.setObjectName("commandBar");bl=layout_of(bar,False,(14,8,14,8));brand=label("AethexFlow Studio", "heading");bl.addWidget(brand);bl.addSpacing(10)
        self.project_combo=QComboBox();self.project_combo.setMinimumWidth(170);self.project_combo.setMaximumWidth(245);self.project_combo.currentIndexChanged.connect(self.project_changed);bl.addWidget(self.project_combo)
        bl.addWidget(button("Open",self.open_folder));bl.addWidget(button("+ Project",self.new_project));bl.addWidget(button("Import",self.import_zip));bl.addStretch(1)
        self.runtime_badge=label("AI · checking","muted");self.runtime_badge.setObjectName("runtimeBadge");bl.addWidget(self.runtime_badge);bl.addWidget(button("Settings",self.settings_dialog));bl.addWidget(button("Export",self.export_project,True));outer.addWidget(bar)
        split=QSplitter(Qt.Orientation.Horizontal);outer.addWidget(split,1)
        side=QWidget();side.setObjectName("workspacePanel");sl=layout_of(side,margins=(10,12,8,10));sl.addWidget(label("PROJECT FILES","section"));self.search=QLineEdit();self.search.setPlaceholderText("Find a file…");self.search.textChanged.connect(self.render_tree);sl.addWidget(self.search)
        sr=QHBoxLayout();sr.addWidget(button("+ File",self.new_file));sr.addWidget(button("Import",self.import_file));sr.addWidget(button("↻",self.refresh_project));sl.addLayout(sr)
        self.tree=QTreeWidget();self.tree.setHeaderLabels(["Name","Size"]);self.tree.header().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch);self.tree.header().setSectionResizeMode(1,QHeaderView.ResizeMode.ResizeToContents);self.tree.itemDoubleClicked.connect(self.tree_open);sl.addWidget(self.tree,1);self.path_label=label("","muted");self.path_label.setWordWrap(True);sl.addWidget(self.path_label);sl.addWidget(button("Open project folder",self.reveal_project))
        self.types=label("No project","muted");self.types.setWordWrap(True);sl.addWidget(self.types);split.addWidget(side)
        self.tabs=QTabWidget();self.tabs.setDocumentMode(True);split.addWidget(self.tabs);split.setSizes([230,1140]);split.setStretchFactor(1,1)
        self.home_tab();self.chat_tab();self.dag_tab();self.visual_tab();self.ui_composer=UIComposer(self);self.tabs.addTab(self.ui_composer,"UI Attacher");self.tabs.currentChanged.connect(lambda _:self.ui_composer.activate() if self.tabs.currentWidget()==self.ui_composer else None);self.code_tab();self.research_tab();self.build_tab()
        logbox=QWidget();ll=layout_of(logbox,margins=(10,3,10,5),spacing=4);row=QHBoxLayout()
        self.log_toggle=button("Activity ▸",self.toggle_log);row.addWidget(self.log_toggle);self.job_label=label("Ready","muted");row.addWidget(self.job_label,1)
        row.addWidget(button("Pause",lambda:self.job_action("pause")));row.addWidget(button("Resume",lambda:self.job_action("resume")));row.addWidget(button("Stop",lambda:self.job_action("stop"),danger=True));ll.addLayout(row)
        self.log=QPlainTextEdit();self.log.setReadOnly(True);mono(self.log);self.log.setMaximumHeight(125);self.log.setVisible(False);ll.addWidget(self.log);outer.addWidget(logbox)
        self.statusBar().showMessage("Local workspace · no cloud model connection");self.refresh_projects()
        recent=self.init.get("recent")
        if recent:
            try:self.select_project(recent)
            except Exception as e:self.pid=None;self.message(str(e))
        if not self.pid:
            r=self.req("create",name="My workspace");self.select_project(r["project"])
        self.tabs.setCurrentWidget(self.chat_page)
        self.mic_shortcut=QShortcut(QKeySequence("Ctrl+Shift+M"),self);self.mic_shortcut.activated.connect(self.toggle_voice)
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
    def toggle_log(self):
        shown=not self.log.isVisible();self.log.setVisible(shown);self.log_toggle.setText("Activity ▾" if shown else "Activity ▸")
    def reveal_project(self):
        if self.project_path:
            from PySide6.QtGui import QDesktopServices
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.project_path))
    def home_tab(self):
        self.home=QWidget();l=layout_of(self.home,margins=(20,18,20,18),spacing=12)
        l.addWidget(label("Project dashboard","heading"))
        r=QHBoxLayout()
        for title,desc,fn in [("Open project","Open an existing source directory.",self.open_folder),("New project","Managed workspace and folders.",self.new_project),("Import archive","Extract ZIP and detect the stack.",self.import_zip)]:
            g=QGroupBox(title);gl=layout_of(g);d=label(desc,"muted");d.setWordWrap(True);gl.addWidget(d);gl.addWidget(button(title,fn,True));r.addWidget(g,1)
        l.addLayout(r)
        actions=QHBoxLayout();actions.addWidget(button("Prepare environment",self.prepare_environment,True));actions.addWidget(button("Build & verify",lambda:self.start_verify(True)));actions.addWidget(button("AI assistant",lambda:self.tabs.setCurrentWidget(self.chat_page)));actions.addStretch();l.addLayout(actions)
        self.home_summary=QTextBrowser();self.home_summary.setOpenExternalLinks(False);l.addWidget(self.home_summary,1);self.tabs.addTab(self.home,"Overview")
    def chat_tab(self):
        self.chat_page=QWidget();l=layout_of(self.chat_page,margins=(8,8,8,8));split=QSplitter(Qt.Orientation.Horizontal);l.addWidget(split,1)
        side=QWidget();side.setMaximumWidth(220);sl=layout_of(side,margins=(5,5,5,5));r=QHBoxLayout();r.addWidget(label("CONVERSATIONS","section"));r.addStretch();r.addWidget(button("+",self.new_chat));sl.addLayout(r)
        self.chats=QListWidget();self.chats.itemClicked.connect(self.load_chat_item);sl.addWidget(self.chats,1);sl.addWidget(button("Delete",self.delete_chat,danger=True));split.addWidget(side)
        main=QWidget();ml=layout_of(main,margins=(8,4,4,4),spacing=6)
        header=QHBoxLayout();header.addWidget(label("Local AI assistant","heading"));header.addStretch();header.addWidget(button("Prepare project",self.prepare_environment));header.addWidget(button("Build",lambda:self.start_verify(True)));ml.addLayout(header)
        self.chat_display=QTextBrowser();self.chat_display.setObjectName("chatHistory");self.chat_display.setOpenExternalLinks(False);ml.addWidget(self.chat_display,1)
        self.chat_progress=label("","muted");self.chat_progress.setWordWrap(True);ml.addWidget(self.chat_progress)
        self.attachment_label=label("","muted");self.attachment_label.setWordWrap(True);self.attachment_label.hide();ml.addWidget(self.attachment_label)
        self.prompt=PromptEdit();self.prompt.setObjectName("composer");self.prompt.setPlaceholderText("Ask or tell AI what to do…   Enter to send · Shift+Enter for new line");self.prompt.setFixedHeight(64);self.prompt.submitted.connect(self.send_chat);ml.addWidget(self.prompt)
        row=QHBoxLayout();row.addWidget(button("Attach",self.attach_chat));self.clear_attach=button("Clear",self.clear_attachments);self.clear_attach.hide();row.addWidget(self.clear_attach)
        self.mic=button("Mic",self.toggle_voice);self.mic.setObjectName("voiceButton");self.mic.setToolTip("Push to talk · Ctrl+Shift+M · click again to transcribe and execute");row.addWidget(self.mic);row.addWidget(button("Read reply",self.read_reply))
        self.mode=QComboBox();self.mode.addItems(["Auto","Ask only","Autonomous agent","Modify DAG"]);self.mode.setCurrentIndex(0);row.addWidget(self.mode);row.addStretch();self.send=button("Send ↵",self.send_chat,True);row.addWidget(self.send);ml.addLayout(row)
        flags=QHBoxLayout();self.commands=QCheckBox("Execute actions");self.commands.setChecked(True);self.online=QCheckBox("Online resources");self.online.setChecked(self.settings.get("online",True));flags.addWidget(self.commands);flags.addWidget(self.online);flags.addStretch();ml.addLayout(flags)
        split.addWidget(main);split.setSizes([188,950]);split.setStretchFactor(1,1);self.tabs.addTab(self.chat_page,"AI Assistant")
    def prepare_environment(self):
        self.safe(lambda:self.start_job(self.req("setup_environment",online=self.online.isChecked())))
    def toggle_voice(self):
        if self.transcribing:return
        if self.recording:
            try:data,rate=self.recorder.stop()
            except Exception as e:self.recording=False;self.mic.setText("Mic");self.error(e);return
            self.recording=False;self.mic.setProperty("recording",False);self.mic.style().unpolish(self.mic);self.mic.style().polish(self.mic)
            self.transcribing=True;self.mic.setEnabled(False);self.mic.setText("Transcribing…")
            self.chat_progress.setText("Local voice recognition · first use may download the multilingual speech model.")
            def work():
                try:return {"text":self.speech.transcribe(data,rate)}
                except Exception as e:return {"error":str(e)}
            self.async_call(work,self.voice_result)
        else:
            try:
                self.recorder.start();self.speech.warmup();self.recording=True;self.mic.setProperty("recording",True);self.mic.style().unpolish(self.mic);self.mic.style().polish(self.mic);self.mic.setText("Stop mic");self.chat_progress.setText("Recording locally… click Stop mic to send.")
            except Exception as e:self.error("Microphone: "+str(e))
    def voice_result(self,r):
        self.transcribing=False;self.mic.setEnabled(True);self.mic.setText("Mic")
        if "error" in r:self.chat_progress.setText("Voice unavailable: "+r["error"]);return
        self.voice_origin=True;self.prompt.setPlainText(r["text"]);self.chat_progress.setText("Heard: "+r["text"]);self.send_chat()
    def read_reply(self):
        try:
            from PySide6.QtTextToSpeech import QTextToSpeech
            if self.tts is None:self.tts=QTextToSpeech(self)
            if self.tts.state()==QTextToSpeech.State.Speaking:self.tts.stop();return
            reply=next((r["content"] for r in reversed(self.chat_rows) if r["role"]=="assistant"),"")
            if reply:self.tts.say(reply)
        except Exception as e:self.chat_progress.setText("Speech output: "+str(e))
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
        r=self.req(action,**data);self.select_project(r["project"],r)
    def open_folder(self):
        p=QFileDialog.getExistingDirectory(self,"Open source project",self.project_path or self.paths["projects"])
        if p:self.async_call(lambda:backend.route("open",{"path":p}),lambda r:self.select_project(r["project"],r))
    def new_project(self):
        n,ok=QInputDialog.getText(self,"New project","Project name")
        if ok and n.strip():self.safe(lambda:self.choose_project("create",name=n.strip()))
    def import_zip(self):
        p,_=QFileDialog.getOpenFileName(self,"Import project ZIP",self.paths["downloads"],"ZIP archives (*.zip)")
        if p:
            if self.job:self.error("Stop the current task before importing.");return
            self.async_call(lambda:backend.route("import_zip",{"archive":p}),lambda r:self.select_project(r["project"],r))
    def export_project(self):
        def run():
            self.need();dest,_=QFileDialog.getSaveFileName(self,"Export project",str(Path(self.paths["exports"])/(Path(self.project_path).name+".zip")),"ZIP (*.zip)")
            if dest:self.async_call(lambda:self.req("export_project",destination=dest,include_generated=False),lambda r:self.message("Exported "+r["path"]))
        self.safe(run)
    def select_project(self,pid,initial=None):
        if self.job:raise ValueError("Stop the active job before switching projects")
        if self.dirty and QMessageBox.question(self,"Unsaved file","Discard unsaved editor changes?")!=QMessageBox.StandardButton.Yes:self.refresh_projects();return
        selection=initial if isinstance(initial,dict) else backend.route("select_project",{"project":pid})
        if self.pid and self.pid!=pid:self.req("preview_close")
        self.pid=pid;self.chat=None;self.file_path=None;self.dirty=False;self.preview=None;self.selection=None;self.attachments=[];self.clear_attachments();self.web.setUrl(QUrl("about:blank"));self.edit.blockSignals(True);self.edit.clear();self.edit.blockSignals(False);self.code_title.setText("Select a file");self.packet.clear();self.refresh_projects()
        self.project_path=str(backend.get_path(pid));
        if selection.get("recovered_archive"):self.message("Recovered source from "+selection["recovered_archive"])
        if selection.get("import_warning"):self.message("ZIP recovery: "+selection["import_warning"])
        self.refresh_project(selection);self.canvas.graph=self.req("graph")["graph"];self.graph_name.setText(self.canvas.graph.get("name","Workflow"));self.canvas.states={};self.canvas.redraw();self.show_node(None);self.load_chats();self.refresh_jobs();self.ui_composer.set_project(pid);self.tabs.setCurrentWidget(self.chat_page)
    def refresh_project(self,initial=None):
        if not self.pid:return
        pid=self.pid
        def apply(r):
            if pid!=self.pid:return
            self.project_path=r["path"];self.profile=r["profile"];self.entries=r["tree"];self.files=[f for f in self.entries if f.get("type")!="dir"];self.types.setText(" · ".join(self.profile["types"]));self.path_label.setText(Path(self.project_path).name);self.path_label.setToolTip(self.project_path);self.render_tree()
            old=self.html_entry.currentText();self.html_entry.clear();self.html_entry.addItems([f["path"] for f in self.files if f["path"].lower().endswith((".html",".htm"))])
            if old:self.html_entry.setCurrentText(old)
            # Native overview is driven by real detected files and project manifests.
            p=Path(self.project_path);self.home_summary.setMarkdown("# "+p.name+"\n**"+("Environment ready" if r["environment"]["ready"] else "Environment needs preparation")+"** · "+str(len(self.files))+" files\n\n**Project folder**  "+self.project_path+"\n\n**Detected stack**  "+", ".join(self.profile["types"])+"\n\n**Python**  "+str(r["environment"]["python"])+"\n\n**Node**  "+str(r["environment"]["node"] or "Not installed")+"\n\n**Manifests**\n"+("\n".join("- "+x for x in r["environment"]["requirements"]) or "- No dependency manifests found")+"\n\n**Exports**  "+self.paths["exports"])
            while self.detected_layout.count():
                it=self.detected_layout.takeAt(0)
                if it.widget():it.widget().deleteLater()
            for c in self.profile["commands"]:self.detected_layout.addWidget(button(c["label"],lambda _,c=c:self.start_command(c["argv"])))
            self.detected_layout.addStretch()
        if isinstance(initial,dict):apply(initial)
        else:self.async_call(lambda:backend.route("refresh",{"project":pid}),apply)
    def render_tree(self):
        self.tree.clear();prefix={};q=self.search.text().casefold()
        def folder(parts):
            parent=None
            for i,part in enumerate(parts):
                k="/".join(parts[:i+1])
                if k not in prefix:
                    item=QTreeWidgetItem(["▸ "+part,""]);item.setData(0,Qt.ItemDataRole.UserRole,None);item.setToolTip(0,k)
                    if parent:parent.addChild(item)
                    else:self.tree.addTopLevelItem(item)
                    prefix[k]=item
                parent=prefix[k]
            return parent
        for f in sorted(self.entries,key=lambda x:(x.get("type")!="dir",x["path"].casefold())):
            rel=f["path"]
            if q and q not in rel.casefold():continue
            parts=rel.split("/")
            if f.get("type")=="dir":folder(parts);continue
            parent=folder(parts[:-1]);size=f["bytes"];display=str(size)+" B" if size<1024 else f"{size/1024:.1f} KB" if size<1024*1024 else f"{size/1024/1024:.1f} MB"
            item=QTreeWidgetItem([parts[-1],display]);item.setData(0,Qt.ItemDataRole.UserRole,rel);item.setToolTip(0,rel)
            if parent:parent.addChild(item)
            else:self.tree.addTopLevelItem(item)
        if q:self.tree.expandAll()
        else:
            for i in range(self.tree.topLevelItemCount()):
                item=self.tree.topLevelItem(i)
                if item.childCount():item.setExpanded(True)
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
        paths,_=QFileDialog.getOpenFileNames(self,"Add source files or ZIP projects",self.project_path or self.paths["downloads"])
        if paths:self.import_paths(paths)
    def import_paths(self,paths,attach=False):
        if self.job:self.error("Stop current task before importing.");return
        pid=self.pid
        def work():
            results=[];current=pid
            for path in paths:
                source=Path(path)
                if source.is_dir():r=backend.route("open",{"path":str(source)});current=r["project"];results.append(r);continue
                if attach:
                    root=backend.get_path(current)
                    if source.resolve().is_relative_to(root) and source.suffix.lower()!=".zip":
                        results.append({"path":source.resolve().relative_to(root).as_posix()});continue
                r=backend.route("import_file",{"project":current,"source":str(source)});current=r.get("project",current);results.append(r)
            return {"project":current,"results":results}
        def apply(result):
            if result["project"]!=self.pid:self.select_project(result["project"])
            else:self.refresh_project()
            if attach:
                for r in result["results"]:
                    if not r.get("extracted") and not r.get("project") and r.get("path") and r["path"] not in self.attachments:self.attachments.append(r["path"])
                self.show_attachments()
            self.message("Imported "+str(len(result["results"]))+" item(s)")
        self.async_call(work,apply)
    def dragEnterEvent(self,event):
        if event.mimeData().hasUrls() and all(x.isLocalFile() for x in event.mimeData().urls()):event.acceptProposedAction()
        else:event.ignore()
    def dropEvent(self,event):
        self.import_paths([x.toLocalFile() for x in event.mimeData().urls()]);event.acceptProposedAction()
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
    def render_messages(self,live=""):
        parts=['<html><body style="background:#171b25;color:#e7ebf6;font-family:Segoe UI;font-size:14px;">']
        if not self.chat_rows and not live:parts.append('<h2 style="color:#bcc6ff">What are we building?</h2><p style="color:#abb6cc">Import a project, ask for a fix, or say “setup environment”. The assistant uses the selected project automatically.</p>')
        rows=list(self.chat_rows)+([{"role":"assistant","content":live}] if live else [])
        for r in rows:
            user=r["role"]=="user";name="You" if user else "AethexFlow AI"
            # QTextDocument renders Markdown but disables raw HTML; escape it first.
            from PySide6.QtGui import QTextDocument
            d=QTextDocument();d.setMarkdown(str(r["content"]).replace("<","&lt;").replace(">","&gt;"));raw=d.toHtml()
            body=re.search(r"<body[^>]*>(.*)</body>",raw,re.S);content=body.group(1) if body else html.escape(str(r["content"])).replace("\n","<br>")
            parts.append(f'<table width="100%" cellspacing="0" cellpadding="10" bgcolor="{("#293742" if user else "#212736")}"><tr><td><b style="color:{("#a8e8d4" if user else "#b5c1ff")}">{name}</b><br>{content}</td></tr></table><p style="font-size:4px"> </p>')
        parts.append("</body></html>");self.chat_display.setHtml("".join(parts));self.chat_display.moveCursor(QTextCursor.MoveOperation.End)
    def render_chat(self):
        if not self.chat:return
        self.chat_rows=self.req("chat",chat=self.chat)["messages"];self.render_messages()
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
        paths,_=QFileDialog.getOpenFileNames(self,"Attach local files",self.project_path or self.paths["projects"])
        if paths:self.import_paths(paths,attach=True)
    def show_attachments(self):
        self.attachment_label.setText("Attached: "+", ".join(self.attachments) if self.attachments else "")
        self.attachment_label.setVisible(bool(self.attachments));self.clear_attach.setVisible(bool(self.attachments))
    def clear_attachments(self):
        self.attachments=[];self.show_attachments()
    def direct_control(self,cmd,text):
        controls={"stop":lambda:self.job_action("stop"),"pause":lambda:self.job_action("pause"),"resume":lambda:self.job_action("resume"),
                  "tab_workflow":lambda:self.tabs.setCurrentWidget(self.dag_page),"tab_visual":lambda:self.tabs.setCurrentWidget(self.visual_page),
                  "tab_attacher":lambda:self.tabs.setCurrentWidget(self.ui_composer),"settings":self.settings_dialog,"open":self.open_folder,"import":self.import_zip,
                  "preview":self.preview_static,"files":lambda:self.tree.setFocus()}
        if cmd not in controls:return False
        controls[cmd]();self.chat_progress.setText("Command: "+text);return True
    def send_chat(self):
        def run():
            self.need();text=self.prompt.toPlainText().strip()
            if not text:return
            mode=["auto","ask","agent","workflow"][self.mode.currentIndex()]
            cmd=intent(text) if mode in ("auto","agent") else None
            if cmd and self.direct_control(cmd,text):self.prompt.clear();self.voice_origin=False;return
            if self.job:raise ValueError("A task is already active")
            m=re.match(r"^(?:create|new)\s+(?:project)\s+(.+)$",text,re.I)
            if m and mode in ("auto","agent"):self.choose_project("create",name=m.group(1).strip());self.prompt.clear();return
            if not self.chat:self.chat=self.req("new_chat")["chat"]
            r=self.req("send_chat",chat=self.chat,message=text,mode=mode,attachments=self.attachments,commands=self.commands.isChecked(),online=self.online.isChecked())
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
    def start_verify(self,build):self.safe(lambda:self.start_job(self.req("verify",build=build,online=self.online.isChecked())))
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
        self.job=r["job"];self.offset=0;self.log.clear();self.job_label.setText("Running");self.chat_progress.setText("Running locally…");self.send.setEnabled(False)
    def job_action(self,action):
        if self.job:self.safe(lambda:self.req(action,job=self.job));self.log.appendPlainText(action+" requested")
    def poll(self):
        if not self.job:return
        try:
            r=self.req("events",job=self.job,offset=self.offset);self.offset=r["next"]
            for e in r["events"]:
                kind=e.get("kind")
                if kind=="token":
                    self.chat_live+=e.get("text","");self.render_messages(self.chat_live)
                elif kind=="state":
                    self.canvas.states[e["node"]]=e["status"];self.log.appendPlainText(e["node"]+" → "+e["status"]+" "+e.get("error",""));self.canvas.redraw()
                elif kind=="workflow":
                    self.canvas.graph=e["graph"];self.graph_name.setText(self.canvas.graph.get("name","Workflow"));self.canvas.redraw()
                elif kind=="preview":
                    self.preview=e["preview"];self.selection=None;self.preview_nonce=None;self.web.setUrl(QUrl(self.preview["url"]));self.show_visual()
                elif kind=="ui_updated":
                    composer=self.ui_composer;composer.refresh_pages()
                    if composer.page["id"]==e["page"]:
                        composer.page=composer.store().get(e["page"]);composer.refresh_pages();composer.render_outline();composer.refresh_preview()
                elif kind=="finish":
                    result=e.get("result",{});self.log.appendPlainText(str(result.get("message") or result.get("error") or e.get("status") or "Task completed") if isinstance(result,dict) else str(result))
                elif e.get("message"):
                    self.log.appendPlainText(str(e["message"]));self.chat_progress.setText(str(e["message"])[:230]);self.job_label.setText(str(e["message"])[:110])
            if not r["active"]:
                self.job=None;self.chat_live="";self.job_label.setText(r["status"].capitalize());self.chat_progress.setText("Task "+r["status"]);self.send.setEnabled(True);self.refresh_project();self.refresh_jobs();self.load_chats()
                if self.voice_origin:self.voice_origin=False;self.read_reply()
        except Exception as e:self.log.appendPlainText(str(e))
    def runtime_status(self):
        r=self.req("runtime");self.runtime_badge.setText("AI · "+("Ready" if r["state"]=="ready" else r["state"].replace("_"," ")));self.runtime_badge.setToolTip(r.get("model","")+"\n"+r.get("error",""))
    def first_setup(self):
        self.statusBar().showMessage("Select your GGUF and llama-server in Settings; workspace and file tools work without a model.")
    def settings_dialog(self):
        d=QDialog(self);d.setWindowTitle("Local runtime · one-time setup");d.resize(720,570);l=layout_of(d,margins=(20,18,20,18));l.addWidget(label("Local model and runtime","heading"));l.addWidget(label("Settings persist locally. Subsequent launches start the model automatically.","muted"));form=QFormLayout();l.addLayout(form);s=self.req("init")["settings"];fields={}
        for k,name in [("python","Python executable"),("llama","llama-server executable"),("model","GGUF model"),("mmproj","Vision mmproj (optional)")]:
            w=QWidget();row=layout_of(w,False,(0,0,0,0));i=QLineEdit(s.get(k,""));row.addWidget(i,1)
            def browse(i=i,k=k):
                p,_=QFileDialog.getOpenFileName(d,"Select "+k,"","GGUF model (*.gguf)" if k in ("model","mmproj") else "Executable files (*)")
                if p:i.setText(p)
            row.addWidget(button("Browse",browse));form.addRow(name,w);fields[k]=i
        for k,name in [("workspace_root","Managed workspace folder"),("speech_model","Local speech model (optional)")]:
            w=QWidget();row=layout_of(w,False,(0,0,0,0));i=QLineEdit(s.get(k,"") or (self.paths["workspace"] if k=="workspace_root" else ""));row.addWidget(i,1)
            i.setPlaceholderText("Automatic multilingual model" if k=="speech_model" else self.paths["workspace"])
            def browse_dir(i=i,k=k):
                p=QFileDialog.getExistingDirectory(d,"Select folder",i.text() or self.paths["models"])
                if p:i.setText(p)
            row.addWidget(button("Browse",browse_dir));form.addRow(name,w);fields[k]=i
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
                old_speech=self.settings.get("speech_model");self.req("settings",settings=s);self.settings=s;self.paths=home_paths()
                if old_speech!=s.get("speech_model"):self.speech=Speech()
                if s.get("auto_start"):self.req("runtime_start")
                d.accept();self.runtime_status()
            except Exception as e:self.error(e)
        save.clicked.connect(store);l.addWidget(buttons);d.exec()
    def closeEvent(self,event):
        if (self.job or self.dirty) and QMessageBox.question(self,"Exit AethexFlow","Stop active tasks and discard unsaved source changes?")!=QMessageBox.StandardButton.Yes:event.ignore();return
        self.timer.stop();self.runtime_timer.stop();self.preview_timer.stop();self.recorder.close();
        if self.tts is not None:self.tts.stop()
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
