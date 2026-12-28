"""Actual native Qt window, DAG controls and WebEngine preview smoke test."""
import os, sys, tempfile
from pathlib import Path
def main():
    with tempfile.TemporaryDirectory(prefix="afx-native-smoke-") as tmp:
        os.environ["AFX_FORGE_HOME"]=str(Path(tmp)/"state")
        from PySide6.QtCore import QEventLoop, QTimer, QUrl, Qt
        from PySide6.QtTest import QTest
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
            expected=["Overview","AI Assistant","Workflow","Visual editor","UI Attacher","Source & packets","Research & resources","Build & audit"]
            assert [window.tabs.tabText(i) for i in range(window.tabs.count())]==expected
            window.choose_project("open",path=str(root))
            assert window.mode.currentText()=="Auto" and window.prompt.maximumHeight()==64 and not window.log.isVisible()
            # Pressing Enter executes the typed setup command without a local inference model.
            window.prompt.setPlainText("setup environment");QTest.keyClick(window.prompt,Qt.Key.Key_Return)
            assert window.job and not window.prompt.toPlainText()
            chat_loop=QEventLoop();chat_timer=QTimer()
            def check_command():
                window.poll()
                if not window.job:chat_loop.quit()
            chat_timer.timeout.connect(check_command);chat_timer.start(100)
            chat_timeout=QTimer();chat_timeout.setSingleShot(True);chat_timeout.timeout.connect(chat_loop.quit);chat_timeout.start(15000)
            chat_loop.exec();chat_timer.stop();chat_timeout.stop()
            assert not window.job and "prepared" in window.chat_display.toPlainText().lower()
            window.prompt.setPlainText("open workflow");QTest.keyClick(window.prompt,Qt.Key.Key_Return)
            assert window.tabs.currentWidget()==window.dag_page
            window.prompt.setPlainText("first line");QTest.keyClick(window.prompt,Qt.Key.Key_Return,Qt.KeyboardModifier.ShiftModifier)
            assert "\n" in window.prompt.toPlainText();window.prompt.clear()
            print("PASS: compressed composer, hidden activity log, Enter deterministic project setup, Shift+Enter, and direct UI commands")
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
            print("PASS: actual native Qt window, eight tabs, project opening, graph controls and WebEngine DOM")
            # Exercise actual UI Attacher drop, save/reuse, live WebEngine and DAG run.
            composer=window.ui_composer
            window.tabs.setCurrentWidget(composer)
            composer.drop_block({"kind":"template","name":"Heading"})
            composer.add_dag_controls()
            assert len(composer.page["blocks"])==5
            composer.outline.setCurrentRow(0)
            composer.name.setText("Reusable heading");composer.apply_block();composer.save_favorite()
            assert any(b["name"]=="Reusable heading" for b in composer.saved.list())
            composer.drop_block({"kind":"saved","id":composer.saved.list()[-1]["id"]})
            assert len(composer.page["blocks"])==6
            composer.move(-1)
            assert len(composer.store().get(composer.page["id"])["blocks"])==6
            ui_loop=QEventLoop();ui_result=[]
            def check_ui():
                composer.web.page().runJavaScript("document.querySelectorAll('.block').length",lambda n:(ui_result.append(n),ui_loop.quit()) if n==6 else None)
            checker=QTimer();checker.timeout.connect(check_ui);checker.start(200)
            timeout=QTimer();timeout.setSingleShot(True);timeout.timeout.connect(ui_loop.quit);timeout.start(20000)
            ui_loop.exec();checker.stop();timeout.stop()
            assert ui_result==[6],f"UI Attacher preview failed: {ui_result}"
            # Select an actual rendered heading, edit its text, and check saved source.
            edit_loop=QEventLoop();changed=[]
            def selected(raw):
                composer.receive_selection(raw)
                composer.visual_edit("text","Visually edited")
            composer.inspect.setChecked(True)
            composer.web.page().runJavaScript("(()=>{window.__AFX_INSPECT=true;document.querySelector('.block').shadowRoot.querySelector('h1').click();return JSON.stringify(window.__AFX_SELECTED)})()",selected)
            def verify_edit():
                if any("Visually edited" in b["html"] for b in composer.page["blocks"]):
                    changed.append(True);edit_loop.quit()
            edit_checker=QTimer();edit_checker.timeout.connect(verify_edit);edit_checker.start(150)
            edit_timeout=QTimer();edit_timeout.setSingleShot(True);edit_timeout.timeout.connect(edit_loop.quit);edit_timeout.start(10000)
            edit_loop.exec();edit_checker.stop();edit_timeout.stop()
            assert changed,"Visual text edit did not update persisted block source"
            assert any("Visually edited" in b["html"] for b in composer.store().get(composer.page["id"])["blocks"])
            composer.inspect.setChecked(False)
            # Wait for the post-edit refresh to recreate live controls.
            run_loop=QEventLoop()
            ready_loop=QEventLoop();ready=[]
            ready_timer=QTimer();ready_timer.timeout.connect(lambda:composer.web.page().runJavaScript("document.querySelectorAll('.block').length",lambda n:(ready.append(n),ready_loop.quit()) if n==6 else None));ready_timer.start(150)
            ready_timeout=QTimer();ready_timeout.setSingleShot(True);ready_timeout.timeout.connect(ready_loop.quit);ready_timeout.start(10000)
            ready_loop.exec();ready_timer.stop();ready_timeout.stop()
            assert ready==[6]
            composer.web.page().runJavaScript("(()=>{const a=[...document.querySelectorAll('.block')].map(x=>x.shadowRoot);a.find(x=>x.querySelector('[data-afx-input]')).querySelector('[data-afx-input]').value='Native UI test';a.find(x=>x.querySelector('[data-afx-run]')).querySelector('[data-afx-run]').click();return true})()",lambda _:None)
            observed=[]
            def inspect_result():
                state=composer.host.snapshot()
                if state["status"] in ("done","failed"):
                    observed.append(state);run_loop.quit()
            run_checker=QTimer();run_checker.timeout.connect(inspect_result);run_checker.start(200)
            run_timeout=QTimer();run_timeout.setSingleShot(True);run_timeout.timeout.connect(run_loop.quit);run_timeout.start(20000)
            run_loop.exec();run_checker.stop();run_timeout.stop()
            assert observed and observed[0]["status"]=="done",observed
            assert observed[0]["results"][ids[1]]["value"]=="Native UI test",observed
            window.poll()
            print("PASS: native UI Attacher rendered six reusable blocks and executed actual DAG from preview input and button")
        finally:
            import shiboken6
            window.close()
            window.dispose_native()
            shiboken6.delete(window)
            app.processEvents()
    return 0
if __name__=="__main__":
    raise SystemExit(main())
