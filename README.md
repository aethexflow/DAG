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
