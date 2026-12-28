"""Native reusable visual UI block composer for the unified Studio."""
from __future__ import annotations
import copy, html, json, re, threading, time, uuid
from pathlib import Path
from PySide6.QtCore import Qt,QMimeData,QUrl,Signal,QTimer
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QSplitter,QLabel,QPushButton,
    QListWidget,QListWidgetItem,QTabWidget,QPlainTextEdit,QLineEdit,QComboBox,QSpinBox,
    QFormLayout,QFileDialog,QInputDialog,QMessageBox,QAbstractItemView,QCheckBox,QScrollArea)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWebEngineCore import QWebEnginePage,QWebEngineProfile
import studio as backend
import ui_blocks as ui
import engine

MIME="application/x-aethexflow-ui-block"
ROLE=Qt.ItemDataRole.UserRole
def btn(text,action,primary=False):
    b=QPushButton(text)
    if primary:b.setProperty("primary",True)
    b.clicked.connect(action)
    return b
def heading(text):
    l=QLabel(text);l.setProperty("section",True);return l
def add_item(widget,text,value):
    item=QListWidgetItem(text);item.setData(ROLE,value);widget.addItem(item);return item
def boxlayout(w):
    l=QVBoxLayout(w);l.setContentsMargins(7,7,7,7);l.setSpacing(6);return l
def mime_payload(event):
    return json.loads(bytes(event.mimeData().data(MIME)).decode("utf-8"))

class BlockPalette(QListWidget):
    def __init__(self):
        super().__init__();self.setDragEnabled(True);self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    def startDrag(self,actions):
        item=self.currentItem()
        if not item:return
        mime=QMimeData();mime.setData(MIME,json.dumps(item.data(ROLE),ensure_ascii=False).encode())
        drag=QDrag(self);drag.setMimeData(mime);drag.exec(Qt.DropAction.CopyAction)
class BlockOutline(BlockPalette):
    def __init__(self,callback):
        super().__init__();self.callback=callback;self.setAcceptDrops(True);self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
    def dragEnterEvent(self,event):
        if event.mimeData().hasFormat(MIME):event.acceptProposedAction()
        else:super().dragEnterEvent(event)
    def dragMoveEvent(self,event):
        if event.mimeData().hasFormat(MIME):event.acceptProposedAction()
        else:super().dragMoveEvent(event)
    def dropEvent(self,event):
        if event.mimeData().hasFormat(MIME):
            idx=self.indexAt(event.position().toPoint());row=idx.row() if idx.isValid() else self.count()
            self.callback(mime_payload(event),row);event.acceptProposedAction()
        else:super().dropEvent(event)
class DropPreview(QWebEngineView):
    def __init__(self,on_drop):
        super().__init__();self.on_drop=on_drop;self.setAcceptDrops(True)
    def dragEnterEvent(self,event):
        if event.mimeData().hasFormat(MIME):event.acceptProposedAction()
        else:super().dragEnterEvent(event)
    def dragMoveEvent(self,event):
        if event.mimeData().hasFormat(MIME):event.acceptProposedAction()
        else:super().dragMoveEvent(event)
    def dropEvent(self,event):
        if event.mimeData().hasFormat(MIME):
            self.on_drop(mime_payload(event),None);event.acceptProposedAction()
        else:super().dropEvent(event)

class UIComposer(QWidget):
    ai_finished=Signal(object)
    run_started=Signal(object)
    def __init__(self,owner):
        super().__init__();self.owner=owner;self.pid=None;self.page=ui.new_page();self.host=None;self.undo_stack=[];self.loading=False;self.busy=False;self.selection=None;self.selection_nonce=None
        self.saved=ui.Store(backend.HOME/"ui-block-library")
        self.ai_finished.connect(self.on_ai);self.run_started.connect(self.on_run)
        main=boxlayout(self)
        top=QHBoxLayout();self.pages=QComboBox();self.pages.setMinimumWidth(130);self.pages.currentIndexChanged.connect(self.open_page)
        top.addWidget(QLabel("Page"));top.addWidget(self.pages,1);top.addWidget(btn("New",self.create_page));top.addWidget(btn("Save page",self.save_page,True))
        top.addWidget(btn("Undo",self.undo));top.addWidget(btn("Export UI + DAG",self.export_bundle,True));top.addWidget(btn("Attach to HTML",self.attach_html));main.addLayout(top)
        props=QHBoxLayout();self.title=QLineEdit(self.page["name"]);self.columns=QSpinBox();self.columns.setRange(1,12);self.columns.setValue(2)
        self.bg=QLineEdit("#edf2f7");self.bg.setMaximumWidth(100)
        props.addWidget(QLabel("Title"));props.addWidget(self.title,1);props.addWidget(QLabel("Columns"));props.addWidget(self.columns);props.addWidget(QLabel("Background"));props.addWidget(self.bg);props.addWidget(btn("Apply layout",self.apply_layout))
        main.addLayout(props)
        split=QSplitter(Qt.Orientation.Horizontal);main.addWidget(split,1)
        left=QWidget();ll=boxlayout(left);ll.addWidget(heading("BLOCK LIBRARY"))
        self.palettes=QTabWidget();self.stock=BlockPalette();self.favorites=BlockPalette();self.dag_nodes=BlockPalette()
        for w,name in ((self.stock,"Built-in"),(self.favorites,"Saved"),(self.dag_nodes,"DAG")):
            self.palettes.addTab(w,name);w.itemDoubleClicked.connect(lambda item:self.drop_block(item.data(ROLE),None))
        for name in ui.TEMPLATES:add_item(self.stock,name,{"kind":"template","name":name})
        ll.addWidget(self.palettes,1);ll.addWidget(btn("Add selected block",self.add_selected));ll.addWidget(btn("Create controls for entire DAG",self.add_dag_controls));ll.addWidget(btn("Import HTML / block JSON",self.import_block));ll.addWidget(btn("Remove saved block",self.delete_saved))
        ll.addWidget(heading("PAGE ORDER · DRAG TO SORT"))
        self.outline=BlockOutline(self.drop_block);self.outline.currentRowChanged.connect(self.select_block);ll.addWidget(self.outline,1)
        tools=QHBoxLayout();tools.addWidget(btn("↑",lambda:self.move(-1)));tools.addWidget(btn("↓",lambda:self.move(1)));tools.addWidget(btn("Copy",self.duplicate));tools.addWidget(btn("Remove",self.remove));ll.addLayout(tools);split.addWidget(left)
        center=QWidget();cl=boxlayout(center);bar=QHBoxLayout();bar.addWidget(heading("LIVE UI PREVIEW"));bar.addStretch();self.preview_size=QComboBox();self.preview_size.addItems(["Responsive","Mobile (390px)","Tablet (768px)"]);self.preview_size.currentIndexChanged.connect(self.resize_preview);bar.addWidget(self.preview_size);self.inspect=QCheckBox("Inspect elements");self.inspect.toggled.connect(self.toggle_inspect);bar.addWidget(self.inspect);bar.addWidget(btn("Refresh",self.refresh_preview));cl.addLayout(bar)
        self.web=DropPreview(self.drop_block);self.profile=QWebEngineProfile(self);self.web_page=QWebEnginePage(self.profile,self.web);self.web.setPage(self.web_page)
        cl.addWidget(self.web,1);self.notice=QLabel("Open a project. Drag a block or DAG node into the preview.");self.notice.setWordWrap(True);cl.addWidget(self.notice);split.addWidget(center)
        right=QWidget();rl=boxlayout(right);rl.addWidget(heading("BLOCK INSPECTOR"))
        form=QFormLayout();self.name=QLineEdit();form.addRow("Block name",self.name);self.span=QSpinBox();self.span.setRange(1,12);form.addRow("Column span",self.span)
        self.role=QComboBox();self.role.addItems(list(ui.ROLES));self.role.currentTextChanged.connect(lambda _:self.fill_binding());form.addRow("Binding",self.role)
        self.binding=QComboBox();form.addRow("DAG node",self.binding);rl.addLayout(form)
        editors=QTabWidget();self.markup=QPlainTextEdit();self.css=QPlainTextEdit();self.js=QPlainTextEdit()
        for w,name in ((self.markup,"HTML"),(self.css,"CSS"),(self.js,"JavaScript")):editors.addTab(w,name)
        editors.setMinimumHeight(160);rl.addWidget(editors,2);row=QHBoxLayout();row.addWidget(btn("Apply block",self.apply_block,True));row.addWidget(btn("Save to library",self.save_favorite));row.addWidget(btn("Export block",self.export_block));rl.addLayout(row)
        self.element_label=QLabel("Inspect an element in the live preview");self.element_label.setWordWrap(True);rl.addWidget(self.element_label)
        self.element_text=QLineEdit();self.element_text.setPlaceholderText("Selected element text");rl.addWidget(self.element_text)
        self.element_style=QLineEdit();self.element_style.setPlaceholderText("Selected element inline CSS");rl.addWidget(self.element_style)
        tools=QHBoxLayout();tools.addWidget(btn("Apply text",lambda:self.visual_edit("text",self.element_text.text())));tools.addWidget(btn("Apply CSS",lambda:self.visual_edit("style",self.element_style.text())));rl.addLayout(tools)
        rl.addWidget(heading("LOCAL AI · GENERATE / MODIFY"))
        self.ai_prompt=QPlainTextEdit();self.ai_prompt.setPlaceholderText("Add a file picker, redesign this card, create a dashboard…");self.ai_prompt.setMaximumHeight(110);rl.addWidget(self.ai_prompt)
        self.ai_mode=QComboBox();self.ai_mode.addItems(["Create new block","Modify selected block"]);rl.addWidget(self.ai_mode)
        self.ai_button=btn("Generate with local GGUF",self.generate,True);rl.addWidget(self.ai_button)
        self.ai_status=QLabel("Uses the saved local llama-server and GGUF.");self.ai_status.setWordWrap(True);rl.addWidget(self.ai_status);right_scroll=QScrollArea();right_scroll.setWidgetResizable(True);right_scroll.setWidget(right);split.addWidget(right_scroll)
        split.setSizes([260,790,350]);split.setStretchFactor(1,1);self.refresh_library();self.render_outline()
        self.inspect_timer=QTimer(self);self.inspect_timer.timeout.connect(self.poll_selection);self.inspect_timer.start(350)
        self.web.loadFinished.connect(lambda ok:self.toggle_inspect(self.inspect.isChecked()) if ok else None)
    def safe(self,f):
        try:return f()
        except Exception as exc:self.owner.error(exc)
    def graph(self):return copy.deepcopy(self.owner.canvas.graph)
    def require(self):
        if not self.pid:raise ValueError("Open a project first")
        if self.host and self.host.snapshot()["status"]=="running":raise ValueError("Stop the UI workflow before editing")
    def store(self):return ui.Store(backend.get_path(self.pid)/"ui_pages")
    def set_project(self,pid):
        # All applied edits are autosaved. Before switching, stop the old private preview.
        self.close_host();self.pid=pid;self.undo_stack=[];self.refresh_library()
        pages=self.store().list()
        self.page=ui.validate_page(pages[0]) if pages else ui.new_page()
        self.refresh_pages();self.render_outline();self.refresh_nodes()
        if self.isVisible():self.refresh_preview()
    def refresh_pages(self):
        self.loading=True;self.pages.clear()
        for p in self.store().list():
            self.pages.addItem(p.get("name","Page"),p["id"])
        i=self.pages.findData(self.page["id"])
        if i<0:
            self.pages.addItem(self.page["name"]+" (unsaved)",self.page["id"]);i=self.pages.count()-1
        self.pages.setCurrentIndex(i)
        self.title.setText(self.page["name"]);self.columns.setValue(self.page["columns"]);self.bg.setText(self.page["background"]);self.loading=False
    def open_page(self):
        if self.loading or not self.pid:return
        ident=self.pages.currentData()
        if ident and ident!=self.page["id"]:
            def run():
                self.require();self.page=ui.validate_page(self.store().get(ident));self.undo_stack=[];self.refresh_pages();self.render_outline();self.refresh_preview()
            self.safe(run)
    def create_page(self):
        def run():
            self.require();name,ok=QInputDialog.getText(self,"New interface page","Page name",text="New interface")
            if ok and name.strip():
                self.page=ui.new_page(name.strip());self.undo_stack=[];self.store().save_page(self.page);self.refresh_pages();self.render_outline();self.refresh_preview()
        self.safe(run)
    def checkpoint(self):self.undo_stack.append(copy.deepcopy(self.page))
    def commit(self,selected=None):
        self.page=self.store().save_page(self.page);self.refresh_pages();self.render_outline(selected);self.refresh_preview()
    def save_page(self):
        self.apply_layout()
    def apply_layout(self):
        def run():
            self.require();p={**self.page,"name":self.title.text(),"columns":self.columns.value(),"background":self.bg.text().strip()}
            p=ui.validate_page(p);self.checkpoint();self.page=p;self.commit(self.outline.currentRow())
        self.safe(run)
    def undo(self):
        def run():
            self.require()
            if not self.undo_stack:raise ValueError("No previous page edit")
            self.page=self.undo_stack.pop();self.commit()
        self.safe(run)
    def refresh_library(self):
        self.favorites.clear()
        for b in self.saved.list():
            add_item(self.favorites,b.get("name","Block"),{"kind":"saved","id":b["id"]})
    def refresh_nodes(self):
        self.dag_nodes.clear()
        for n in self.graph()["nodes"]:add_item(self.dag_nodes,n.get("name",n["id"])+" · "+n["type"],{"kind":"dag","id":n["id"]})
        if self.outline.currentRow()>=0:self.fill_binding()
    def add_selected(self):
        w=self.palettes.currentWidget();item=w.currentItem()
        if item:self.drop_block(item.data(ROLE),None)
    def add_dag_controls(self):
        def run():
            self.require();g=self.graph()
            if not g["nodes"]:raise ValueError("Create DAG nodes first")
            self.checkpoint();present={(b["role"],b["node"]) for b in self.page["blocks"]}
            for node in g["nodes"]:
                b=ui.dag_block(node)
                if (b["role"],b["node"]) not in present:ui.add_block(self.page,b)
            for name,role in (("Run workflow","run"),("Status / progress","status")):
                if not any(b["role"]==role for b in self.page["blocks"]):ui.add_block(self.page,ui.template(name))
            self.commit()
        self.safe(run)
    def drop_block(self,payload,index=None):
        def run():
            self.require();kind=payload["kind"];self.checkpoint()
            if kind=="move":
                old=next(i for i,b in enumerate(self.page["blocks"]) if b["id"]==payload["id"])
                b=self.page["blocks"].pop(old)
                if index is None:index2=len(self.page["blocks"])
                else:index2=max(0,index-(1 if old<index else 0))
                self.page["blocks"].insert(index2,b);self.commit(index2);return
            if kind=="template":b=ui.template(payload["name"])
            elif kind=="saved":b=self.saved.get(payload["id"])
            elif kind=="dag":b=ui.dag_block(next(n for n in self.graph()["nodes"] if n["id"]==payload["id"]))
            else:raise ValueError("Unknown block source")
            pos=len(self.page["blocks"]) if index is None else max(0,min(index,len(self.page["blocks"])))
            ui.add_block(self.page,b,pos);self.commit(pos)
        self.safe(run)
    def render_outline(self,index=None):
        idx=self.outline.currentRow() if index is None else index;self.outline.blockSignals(True);self.outline.clear()
        for b in self.page["blocks"]:add_item(self.outline,b["name"]+(" · "+b["role"] if b["role"]!="none" else ""),{"kind":"move","id":b["id"]})
        if self.page["blocks"]:self.outline.setCurrentRow(max(0,min(idx,len(self.page["blocks"])-1)))
        self.outline.blockSignals(False);self.select_block(self.outline.currentRow())
    def current(self):
        i=self.outline.currentRow()
        if i<0 or i>=len(self.page["blocks"]):raise ValueError("Select a block in the page order list")
        return self.page["blocks"][i]
    def select_block(self,i):
        self.loading=True;b=self.page["blocks"][i] if 0<=i<len(self.page["blocks"]) else None
        for w in (self.name,self.span,self.role,self.binding,self.markup,self.css,self.js):w.setEnabled(bool(b))
        if b:
            self.name.setText(b["name"]);self.span.setValue(b["span"]);self.role.setCurrentText(b["role"]);self.markup.setPlainText(b["html"]);self.css.setPlainText(b["css"]);self.js.setPlainText(b["js"]);self.fill_binding(b["node"])
        else:
            self.name.clear();self.markup.clear();self.css.clear();self.js.clear();self.binding.clear()
        self.loading=False
    def fill_binding(self,selected=None):
        if self.loading and selected is None:return
        old=selected if selected is not None else self.binding.currentData();role=self.role.currentText();self.binding.clear();self.binding.addItem("Not bound / all results","")
        if role in ("input","result","status"):
            for n in self.graph()["nodes"]:
                if role!="input" or n["type"]=="input":self.binding.addItem(n.get("name",n["id"])+" · "+n["type"],n["id"])
        idx=self.binding.findData(old)
        if idx>=0:self.binding.setCurrentIndex(idx)
    def edited(self):
        b=self.current()
        return ui.validate_block({**b,"name":self.name.text(),"span":self.span.value(),"role":self.role.currentText(),"node":self.binding.currentData() or "","html":self.markup.toPlainText(),"css":self.css.toPlainText(),"js":self.js.toPlainText()})
    def apply_block(self):
        def run():
            self.require();b=self.edited();self.checkpoint();i=self.outline.currentRow();self.page["blocks"][i]=b;self.commit(i)
        self.safe(run)
    def move(self,delta):
        def run():
            self.require();i=self.outline.currentRow();j=i+delta
            if i<0 or not 0<=j<len(self.page["blocks"]):return
            self.checkpoint();self.page["blocks"][i],self.page["blocks"][j]=self.page["blocks"][j],self.page["blocks"][i];self.commit(j)
        self.safe(run)
    def duplicate(self):
        def run():
            self.require();b=self.current();self.checkpoint();i=self.outline.currentRow()+1;ui.add_block(self.page,b,i);self.commit(i)
        self.safe(run)
    def remove(self):
        def run():
            self.require();self.current();self.checkpoint();i=self.outline.currentRow();self.page["blocks"].pop(i);self.commit(i)
        self.safe(run)
    def save_favorite(self):
        def run():
            b=self.saved.save_block(self.edited());self.refresh_library();self.notice.setText("Saved reusable block: "+b["name"])
        self.safe(run)
    def export_block(self):
        def run():
            b=self.edited();path,_=QFileDialog.getSaveFileName(self,"Export reusable UI block",b["name"]+".json","UI block JSON (*.json)")
            if path:engine.atomic_json(path,b);self.notice.setText("Exported "+path)
        self.safe(run)
    def delete_saved(self):
        def run():
            item=self.favorites.currentItem()
            if not item:return
            if QMessageBox.question(self,"Remove library block","Remove saved copy? Existing pages will keep their own blocks.")==QMessageBox.StandardButton.Yes:
                self.saved.delete(item.data(ROLE)["id"]);self.refresh_library()
        self.safe(run)
    def import_block(self):
        def run():
            self.require();path,_=QFileDialog.getOpenFileName(self,"Import UI component","","HTML or UI block (*.html *.htm *.json);;All files (*)")
            if not path:return
            p=Path(path)
            if p.suffix.lower()==".json":b=ui.validate_block(json.loads(p.read_text(encoding="utf-8")));external=[]
            else:b,external=ui.import_html(p.read_text(encoding="utf-8"),p.stem)
            if b["js"] and QMessageBox.question(self,"Imported JavaScript","This component contains executable JavaScript. Preview it only if you trust the file. Continue?")!=QMessageBox.StandardButton.Yes:return
            self.checkpoint();ui.add_block(self.page,b);self.commit(len(self.page["blocks"])-1)
            if external:self.notice.setText("Imported inline component. External dependencies are not bundled: "+", ".join(external))
        self.safe(run)
    def generate(self):
        def run():
            self.require()
            if self.busy:raise ValueError("Local AI is generating a block")
            prompt=self.ai_prompt.toPlainText().strip()
            if not prompt:raise ValueError("Describe the block or feature")
            selected=self.edited() if self.ai_mode.currentIndex()==1 else None
            original=copy.deepcopy(self.current()) if selected else None
            graph=self.graph();pid=self.pid;page_id=self.page["id"]
            self.busy=True;self.ai_button.setEnabled(False);self.ai_status.setText("Generating with local GGUF…")
            def work():
                try:
                    b=ui.model_block(lambda msg:backend.RUNTIME.chat(msg,structured=True),prompt,graph,selected)
                    result={"block":b,"selected":original,"pid":pid,"page":page_id}
                except Exception as e:result={"error":str(e)}
                try:self.ai_finished.emit(result)
                except RuntimeError:pass
            threading.Thread(target=work,daemon=True).start()
        self.safe(run)
    def on_ai(self,result):
        self.busy=False;self.ai_button.setEnabled(True)
        if "error" in result:self.ai_status.setText(result["error"]);return
        if self.pid!=result["pid"] or self.page["id"]!=result["page"]:
            self.saved.save_block(result["block"]);self.refresh_library();self.ai_status.setText("Page changed: generated block saved to library.");return
        def run():
            self.require();self.checkpoint();b=result["block"];old=result["selected"]
            if old:
                i=next((i for i,x in enumerate(self.page["blocks"]) if x["id"]==old["id"]),None)
                if i is None or self.page["blocks"][i]!=old:
                    self.saved.save_block(b);self.refresh_library();self.ai_status.setText("Block changed while AI worked; generated version saved to library.");return
                self.page["blocks"][i]=b
            else:
                ui.add_block(self.page,b);i=len(self.page["blocks"])-1
            self.commit(i);self.ai_status.setText("AI change applied. Edit manually, undo, or save to library.")
        self.safe(run)
    def callback(self,pid,graph,emit,cancel):
        def task(p,state,log):
            def both(e):emit(e);log(e)
            runner=engine.Runner(graph,p.root,{"python":backend.project_python(p.root)},both);state["runner"]=runner
            if cancel.is_set():runner.stop()
            status=runner.run();return {"status":status,"results":runner.results,"nodes":runner.status,"run_dir":str(runner.run_dir)}
        r=backend.begin(pid,"UI attached workflow",task);job=r["job"]
        self.run_started.emit({"project":pid,"job":job});stopped=False
        while True:
            state=backend.JOBS[job]
            if not state["active"]:break
            if cancel.is_set() and not stopped:
                try:backend.stop_job(job,"stop")
                except ValueError:pass
                stopped=True
            time.sleep(.15)
        data=state.get("result") or {}
        if "error" in data:raise RuntimeError(data["error"])
        return state.get("status","failed"),data.get("results",{}),data.get("nodes",{})
    def on_run(self,result):
        if self.owner.pid==result["project"] and not self.owner.job:self.owner.start_job({"job":result["job"]})
    def refresh_preview(self):
        if not self.pid:return
        def run():
            self.require();graph=self.graph()
            if self.host:self.host.set_page(self.page,graph)
            else:
                pid=self.pid
                self.host=ui.UIHost(backend.get_path(pid),self.page,graph,callback=lambda g,e,c:self.callback(pid,g,e,c))
            self.selection=None;self.selection_nonce=None;self.element_label.setText("Inspect an element in the live preview");self.web.setUrl(QUrl(self.host.url+"?v="+uuid.uuid4().hex))
            errors=ui.binding_errors(self.page,graph)
            self.notice.setText(" · ".join(errors) if errors else "Drag blocks into the preview. Saved locally. Workflow runs only from the bound UI run control.")
        self.safe(run)
    def toggle_inspect(self,on):
        self.web.page().runJavaScript("window.__AFX_INSPECT="+("true" if on else "false"))
    def poll_selection(self):
        if self.inspect.isChecked() and self.host and self.isVisible():
            self.web.page().runJavaScript("JSON.stringify(window.__AFX_SELECTED || null)",self.receive_selection)
    def receive_selection(self,raw):
        try:
            value=json.loads(raw or "null")
            if not value or value["nonce"]==self.selection_nonce:return
            self.selection_nonce=value["nonce"];self.selection=value
            index=next((i for i,b in enumerate(self.page["blocks"]) if b["id"]==value["id"]),None)
            if index is None:return
            self.outline.setCurrentRow(index);self.element_label.setText("Selected <"+value["tag"]+">")
            self.element_text.setText(value["text"]);self.element_style.setText(value["style"])
        except (ValueError,KeyError,TypeError):pass
    def visual_edit(self,operation,value):
        def run():
            self.require()
            if not self.selection:raise ValueError("Enable Inspect elements and click an element in the preview")
            page_id=self.page["id"];block_id=self.selection["id"]
            def apply(raw):
                def change():
                    if not raw or self.page["id"]!=page_id:raise ValueError("Preview selection expired")
                    data=json.loads(raw);assert data["id"]==block_id
                    i=next(i for i,b in enumerate(self.page["blocks"]) if b["id"]==block_id)
                    self.checkpoint();self.page["blocks"][i]["html"]=data["html"];self.commit(i)
                self.safe(change)
            self.web.page().runJavaScript("JSON.stringify(window.__AFX_EDIT_ELEMENT("+json.dumps(operation)+","+json.dumps(value,ensure_ascii=False)+"))",apply)
        self.safe(run)
    def resize_preview(self):
        sizes=[16777215,390,768];self.web.setMaximumWidth(sizes[self.preview_size.currentIndex()])
    def activate(self):
        if self.pid:
            self.refresh_nodes()
            if not self.host or (self.host.graph!=self.graph() and self.host.snapshot()["status"]!="running"):self.refresh_preview()
    def export_bundle(self):
        def run():
            self.require();dest,_=QFileDialog.getSaveFileName(self,"Export runnable UI + DAG",self.page["name"]+".zip","ZIP (*.zip)")
            if dest:
                ui.export_ui(self.page,self.graph(),backend.get_path(self.pid),dest);self.notice.setText("Saved runnable UI with build.py: "+dest)
        self.safe(run)
    def attach_html(self):
        def run():
            self.require();root=backend.get_path(self.pid)
            path,_=QFileDialog.getOpenFileName(self,"Attach static UI to existing project HTML",str(root),"HTML (*.html *.htm)")
            if not path:return
            target=Path(path).resolve()
            if not target.is_relative_to(root):raise ValueError("Select an HTML file inside the current project")
            companion=target.with_name("afx-ui-"+self.page["id"]+".html")
            if target==companion:raise ValueError("Choose the original host HTML")
            raw=target.read_bytes();text=raw.decode("utf-8");tag='data-afx-attachment="'+self.page["id"]+'"'
            snippet='\n<iframe '+tag+' src="'+html.escape(companion.name,quote=True)+'" title="'+html.escape(self.page["name"],quote=True)+'" style="display:block;width:100%;min-height:680px;border:0" sandbox="allow-scripts"></iframe>\n'
            if tag not in text:
                m=list(re.finditer(r"</body\s*>",text,re.I));at=m[-1].start() if m else len(text);text=text[:at]+snippet+text[at:]
            backend.assert_idle(self.pid);p=backend.project_obj(self.pid);p.new_job("Attach reusable UI")
            original=companion.read_bytes() if companion.exists() else None
            p.change(companion.relative_to(root).as_posix(),ui.render_page(self.page,self.graph(),False).encode(),backend.sha(original) if original is not None else None,create=original is None)
            if text.encode()!=raw:p.change(target.relative_to(root).as_posix(),text.encode(),backend.sha(raw))
            self.owner.refresh_project();self.notice.setText("Attached static UI with rollback. For live DAG execution use Export UI + DAG.")
        self.safe(run)
    def close_host(self):
        if self.host:
            self.web.stop();self.web.setUrl(QUrl("about:blank"));self.host.close();self.host=None
    def dispose(self):
        import shiboken6
        self.inspect_timer.stop();self.close_host()
        if shiboken6.isValid(self.web):shiboken6.delete(self.web)
        if shiboken6.isValid(self.profile):shiboken6.delete(self.profile)
