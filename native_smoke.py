"""Actual native Qt window, DAG controls and WebEngine preview smoke test."""
import os, sys, tempfile
from pathlib import Path
def main():
    with tempfile.TemporaryDirectory(prefix="afx-native-smoke-") as tmp:
        os.environ["AFX_FORGE_HOME"]=str(Path(tmp)/"state")
        from PySide6.QtCore import QEventLoop, QTimer, QUrl
        from PySide6.QtWidgets import QApplication
        from native_app import StudioWindow, STYLE
        import studio
        class SmokeWindow(StudioWindow):
            def first_setup(self):
                # No real GGUF in this fixture; avoid interactive setup dialog.
                return None
            def error(self,error):
                raise AssertionError(str(error))
        app=QApplication(sys.argv)
        app.setStyle("Fusion")
        app.setStyleSheet(STYLE)
        app.setQuitOnLastWindowClosed(False)
        root=Path(tmp)/"project";root.mkdir()
        (root/"index.html").write_text('<html><body><h1 id="hero">Native fixture</h1></body></html>',encoding="utf-8")
        window=SmokeWindow()
        try:
            window.show();app.processEvents()
            expected=["Overview","AI Assistant","Workflow","Visual editor","Source & packets","Research & resources","Build & audit"]
            assert [window.tabs.tabText(i) for i in range(window.tabs.count())]==expected
            window.choose_project("open",path=str(root))
            window.canvas.add("input")
            window.canvas.add("output")
            ids=[n["id"] for n in window.canvas.graph["nodes"]]
            window.canvas.port(ids[0],"out","always")
            window.canvas.port(ids[1],"in","always")
            assert len(window.canvas.items)==2 and len(window.canvas.edge_items)==1
            window.req("save_graph",graph=window.canvas.graph)
            assert len(window.req("graph")["graph"]["edges"])==1
            preview=window.req("preview",kind="static",entry="index.html")
            window.tabs.setCurrentWidget(window.visual_page)
            loop=QEventLoop();result=[]
            def loaded(ok):
                if ok and window.web.url()==QUrl(preview["url"]):
                    window.web.page().runJavaScript("document.querySelector('#hero')?.textContent || ''",lambda value:(result.append(value),loop.quit()))
            window.web.loadFinished.connect(loaded)
            timer=QTimer();timer.setSingleShot(True);timer.timeout.connect(loop.quit);timer.start(20000)
            window.web.setUrl(QUrl(preview["url"]));loop.exec();timer.stop()
            assert result==["Native fixture"], f"Qt preview did not render fixture: {result}"
            print("PASS: actual native Qt window, seven tabs, project opening, graph controls and WebEngine DOM")
        finally:
            import shiboken6
            window.close()
            window.dispose_native()
            shiboken6.delete(window)
            app.processEvents()
    return 0
if __name__=="__main__":
    raise SystemExit(main())
