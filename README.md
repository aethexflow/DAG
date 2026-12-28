# AethexFlow Studio — native DAG and AI development workspace

Local-first Python desktop utility for creating tools, bots, workflows and modifying existing projects. No cloud model account required.

## Start on Windows

1. Install Python 3.10+ with Tkinter.
2. Extract the source release or clone this repository.
3. Double-click **AethexFlow Studio.pyw**. The launcher installs missing PySide6 components into the selected Python environment, then starts the native desktop.
4. Select your existing **llama-server.exe** and **GGUF** file in Local AI settings, plus optional compatible mmproj. The saved selection starts automatically on subsequent launches.
5. Node.js/npm is optional for JSX/TSX edits. If present, the launcher installs source-mapping dependencies.

See [READ_ME_FIRST.txt](READ_ME_FIRST.txt) for workflows and troubleshooting.

## Release gate

[GitHub Actions](https://github.com/aethexflow/DAG/actions) runs the **Release gate** on pushes and pull requests. Linux and Windows validate source completeness, compilation, deterministic backend work, packet round trips, actual DAG execution and standalone build.py export, source edits, and error/rollback behavior. The POSIX runtime test checks lifecycle against a mock llama-server, not actual inference. Windows additionally installs native Qt and exercises desktop construction, graph controls and a real local HTML preview. The JSX adapter is checked against a fixture.

Only after all checks pass, the gate creates a downloadable source ZIP and SHA-256 manifest as an Actions artifact. It is not a precompiled EXE. Real GGUF inference, GPU compatibility and human visual acceptance still require testing on the owner's model/hardware.

Local checks:
```sh
python release_gate.py check
python selftest.py
python integration_test.py
python runtime_test.py
npm install --no-audit --no-fund
python release_gate.py adapter
python -m pip install -r requirements-desktop.txt
python native_smoke.py
python release_gate.py package
```

## Scope and trust

The native application uses direct Python backend calls. Embedded WebEngine serves website preview, not the application UI. Generated DAG ZIPs contain standalone build.py. Local AI can inspect, modify, run and verify project code; scripted model tests cannot guarantee repair of arbitrary projects. Commands run with local OS permissions; workspace path checks are not an OS sandbox. Use an external VM for untrusted third-party code. Settings and history remain in the user home directory (or AFX_FORGE_HOME). No local models, credentials or workspace data are included.


## Visual UI Attacher

Open **UI Attacher** in the unified native desktop. Create multiple pages for a project, drag built-in components, saved library components or existing DAG nodes into the page order or live preview. Drop an Input node for an editable field, any other node for its runtime result, or use **Create controls for entire DAG** to add bound controls, Run and status in one action. Reorder by drag/drop or arrows. Set page columns/background and block spans. Inspect a rendered element and apply text or inline CSS, or edit the block's HTML/CSS/JavaScript. Applied changes persist under the project’s `ui_pages/` directory; Undo restores the prior page edit.

The local GGUF assistant creates or revises one block at a time using its current source and available workflow nodes. It uses your existing selected llama-server; responses are validated, so malformed or invalid binding responses are reported rather than applied. Save a block in the reusable local library, export as JSON, or import an existing local HTML fragment (inline HTML/CSS/JS). External assets and framework modules are not automatically bundled. Imported JavaScript is executable; only use trusted files. Library favorites can be rebound to a different project's DAG.

**Export UI + DAG** creates an independent ZIP containing `build.py`, the UI and workflow JSON, runtime source, static index.html and project source/resources. Run `python build.py` to open the functional loopback interface; the page runs the selected workflow via a session-token and same-origin-protected local server. `index.html` alone is a static preview. **Attach to HTML** inserts the saved static component page in an existing local HTML page via a sandboxed iframe with source rollback. Use the exported live app for bound execution or the source agent to integrate into a different framework. Arbitrary React/Vue/desktop UIs are not automatically converted into editable HTML blocks; extract the component or use the existing source adapters.

The release gate checks the block library, actual input-to-DAG-to-result execution, source bundle, independent build.py, and real Windows Qt drag/drop handler, visual edit and preview workflow. AI orchestration is tested against a scripted response, not a particular real GGUF model.


## One-file installer

Download the generated **build.py** from a successful Release gate artifact (not the old workflow-export build.py). It contains the full versioned source distribution, including UI Attacher. Double-click to choose your installation folder and Python 3.10+ interpreter. It verifies and unpacks all source files, creates a private Python virtual environment, installs missing Qt/WebEngine and Babel/PostCSS, reuses installed Node/npm or downloads the official portable Windows Node.js LTS with SHA-256 verification. Select existing llama-server/GGUF/mmproj paths, or use the optional official CPU llama.cpp download for Windows. Model weights are not included or hardcoded. It writes the stable native `AethexFlow Studio.pyw` launcher in the selected folder, keeps saved model selections local, and starts Studio directly. Future runs reuse verified files; changes to installed source are preserved in the old folder when a clean copy is required.

The builder source in the checkout is also runnable with the full repository present, but the release gate generates a genuinely standalone embedded build.py. Windows x64/ARM64 portable runtime downloads are supported; on other OSes use an already-installed Node/npm and llama-server. Setup requires internet only for missing dependencies. A valid local GGUF model is needed for inference. The optional upstream llama.cpp release must publish a SHA-256 digest; the installer will not silently accept an unchecked binary.

```sh
python release_gate.py bootstrap
python dist/build.py --headless --target ./studio-install --no-launch
```

For CI the builder installs the actual desktop runtime and adapters, then verifies the source editor and native UI. The model is not downloaded by default.

## Existing installation upgrade: workspace and voice controls

Close the running Studio, then double-click the new standalone `build.py`. It detects the installed release, reuses saved Python, GGUF, llama-server, Node and Qt, installs the missing local speech addons, and opens the updated release without resetting the existing SQLite database, project IDs, conversations, DAGs or UI blocks. The current source release remains on disk.

Projects, Downloads and Exports are created automatically inside the managed workspace; the workspace folder is configurable in Settings. New and imported projects receive assets/files/modules/resources/output/workflows folders. Import and drag-and-drop extract ZIP archives into a unique project directory (or into the current empty project), flatten a normal wrapper directory, and retain an older ZIP-only project's original archive and ID while recovering the actual source. File imports choose a sensible destination and do not overwrite conflicting files. Existing external projects remain at their original path.

**Auto** is the default assistant mode: direct commands such as `setup environment`, `build project`, `run workflow`, `open visual editor`, `pause`, and `stop` operate the backend/UI. Explicit environment setup detects requirements and npm manifests, creates a project-local Python environment, installs missing dependencies, verifies actual command results, and reuses a recorded successful environment. Complex requests use the local GGUF tool-calling agent, with project context, workflow and UI-page read/write tools, preview and export tools. No model is needed for deterministic commands. No program is executed simply because a ZIP was opened. Enter sends; Shift+Enter inserts a new line.

**Mic** (Ctrl+Shift+M) records locally; click again to transcribe and route the command. The first use downloads the multilingual faster-whisper base speech model into the managed model cache (or use your own local CTranslate2 speech model in Settings). Audio stays on the device. Read reply uses the operating system's installed speech voice. Voice requires working microphone/audio hardware and the downloaded model. The execution log is collapsed until opened with Activity.
